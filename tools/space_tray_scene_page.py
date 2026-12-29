#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/tray/scene 页面 — 工位场景 (桌子 + 桌上料盘 + 移动箱体 + 两个单臂)

原始需求 (2026-12-11): 「参考 http://127.0.0.1:8797/tray 这个视图, 做一个新的 8888 space
    路径下的 tray 新场景, 用 space list 里的资源: 机器人 / 移动箱体 / 桌子 / tray 盘 / 方盘;
    先引用 /space/table 的桌子, 桌子旁边增加 /space/cart 的小车, 小车上两个 /space/arm 的单臂」

几何真源 (全部取现成资源, 本页不自造尺寸):
    · 场景坐标   GET http://127.0.0.1:8797/api/place_cells → cells[]
                 cell.structure.chassis / table / floor, tray + slot
    · 桌子       tools/space_table_page.SPEC  (L1600×Dd600×T30 H750, 腿50 内缩60 无横撑)
    · 小车       tools/space_cart_page.SPEC   (L600×W800×H750, 本体680+板20, 轮φ150×4,
                                              两臂座 φ120 @ y=0/500, 顶视相机 φ140 h328)
    · 单臂外形   GET 127.0.0.1:8797/api/urdf   (7 link 点云 + 9 关节链) —— 与 /space/arm 同一份
    · 单臂姿势   zmax_data/ss_live/ar_mj_q.json (8797 场景推的 R/L 关节角, 度; 换算成 rad)
    · 两臂落位   tcp-ar.html LARM.off=[0,0.5,0] + CHS.cy=0.25 ⇒ 右臂 (0,0,0) / 左臂 (0,500,0)

自证: /space/tray/scene/scene.json 里每个对象都带 src 字段, 页面底部清单可对照。
"""

import json
import os
import random
import time
import urllib.request

AR = os.environ.get("ZMAX_AR_BASE", "http://127.0.0.1:8797")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THREE_JS = os.path.join(REPO, "tools", "three.module.js")
MJQ = os.path.join(REPO, "zmax_data", "ss_live", "ar_mj_q.json")
HOME_FILE = os.path.join(REPO, "zmax_data", "space_tray_scene_home.json")


def load_home_pose():
    """读页面保存的默认姿态 (度) -> ({'R':[6], 'L':[6]}, saved_at) 或 (None, None)"""
    try:
        with open(HOME_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
        out = {}
        for k in ("R", "L"):
            v = d.get(k)
            if not isinstance(v, list) or len(v) != 6:
                raise ValueError("bad " + k)
            out[k] = [float(x) for x in v]
        return out, d.get("saved_at")
    except Exception:                                          # noqa: BLE001
        return None, None


def save_home_pose(R, L):
    """保存默认姿态 (关节 deg ×6, R/L 各一组) -> {ok, ...}"""
    import math
    vals = {}
    for k, v in (("R", R), ("L", L)):
        if not isinstance(v, (list, tuple)) or len(v) != 6:
            return {"ok": False, "err": k + " 需要 6 个关节角 (度)"}
        try:
            vals[k] = [round(float(x), 3) for x in v]
        except Exception:                                      # noqa: BLE001
            return {"ok": False, "err": k + " 关节角不是数字"}
        if any((not math.isfinite(x)) or abs(x) > 720.0 for x in vals[k]):
            return {"ok": False, "err": k + " 关节角超范围 (±720°)"}
    d = {"R": vals["R"], "L": vals["L"], "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    os.makedirs(os.path.dirname(HOME_FILE), exist_ok=True)
    tmp = HOME_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, HOME_FILE)
    return {"ok": True, "path": HOME_FILE, "R": vals["R"], "L": vals["L"], "saved_at": d["saved_at"]}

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


# 待机位 —— 由 URDF 正运动学反查: 上臂近竖直、肘弯约 90°、小臂朝前下方 (自然站姿),
# TCP ≈ (+406, -42, 440)mm (手伸到桌沿附近, 不压方盘/料盘), 最高点 788mm。
# (真机实际姿态仍在 ar_mj_q.json 里, 这里只改本页显示的初始姿态)
HOME_Q_DEG = [-31.0, -21.3, -108.6, -130.1, 79.1, -6.4]


def arm_joints():
    """8797 场景推的关节角 (ar_mj_q.json, 度) → rad + 新鲜度; 显示用待机位 HOME_Q_DEG"""
    _err = None
    try:
        with open(MJQ, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception as e:                                     # noqa: BLE001
        d = None
        _err = "%s: %s" % (type(e).__name__, e)
    hp, hp_at = load_home_pose()
    if not isinstance(d, dict):
        # 新部署主机(如 550C)可能还没有 ar_mj_q.json；双臂几何仍应显示，退避到已存待机位/HOME_Q_DEG，不伪装成实时臂角
        out = {"ok": True, "src": "home_pose_fallback",
               "err": "读不到 %s: %s; 用待机位显示" % (MJQ, _err),
               "src_tag": "home", "t_epoch": None, "seq": None, "staleness_s": None,
               "home_saved": hp is not None, "home_saved_at": hp_at,
               "home_file": os.path.relpath(HOME_FILE, REPO), "arms": {}, "fallback": True}
        for k, base_y in (("R", 0.0), ("L", 500.0)):
            deg_show = list(hp[k]) if hp else list(HOME_Q_DEG)
            out["arms"][k] = {"base_mm": [0.0, base_y, 0.0],
                              "q_deg": [round(float(v), 3) for v in deg_show],
                              "q_rad": [round(float(v) * 3.141592653589793 / 180.0, 6) for v in deg_show],
                              "q_real_deg": [round(float(v), 3) for v in deg_show],
                              "pose": "home_saved" if hp else "home_retreat"}
        return out
    out = {"ok": True, "src": os.path.relpath(MJQ, REPO), "src_tag": d.get("src"),
           "t_epoch": d.get("t"), "seq": d.get("seq"), "staleness_s": None, "arms": {}}
    if d.get("t"):
        try:
            out["staleness_s"] = round(time.time() - float(d["t"]), 1)
        except Exception:                                      # noqa: BLE001
            pass
    hp, hp_at = load_home_pose()
    out["home_saved"] = hp is not None
    out["home_saved_at"] = hp_at
    out["home_file"] = os.path.relpath(HOME_FILE, REPO)
    for k, base_y in (("R", 0.0), ("L", 500.0)):
        deg = d.get(k)
        if not deg:
            continue
        deg_show = list(hp[k]) if hp else list(HOME_Q_DEG)      # 页面初始姿态 = 已保存默认姿态, 没有则退避待机位
        out["arms"][k] = {"base_mm": [0.0, base_y, 0.0],
                          "q_deg": [round(float(v), 3) for v in deg_show],
                          "q_rad": [round(float(v) * 3.141592653589793 / 180.0, 6) for v in deg_show],
                          "q_real_deg": [round(float(v), 3) for v in deg],
                          "pose": "home_saved" if hp else "home_retreat"}
    return out


PAN_STACK_LEVELS = 1     # 桌上料盘单层
RACK_STACKS = 2         # 架子车顶上两组
RACK_STACK_LEVELS = 8   # 每组 8 盘
TRAY_STACK_LEVELS = 1   # 桌面每侧只放 1 只 tray (6 层堆叠属于红车备料垛, 不要建在桌面上)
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


def scene_payload(single_tray=False, marvin_robot=False):
    """页面与 /space/tray/scene/scene.json 的唯一数据源
    single_tray=False: 当前双 tray 盘场景 (黄桌两只 tray)
    single_tray=True : 复制场景 — 前面黄桌只放 1 只居中 tray (两臂共享同一只, 左右半槽区)"""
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
    _tray_pair = _tray_pair_positions(struct, _TR.SPEC)
    _tray_single = [[_tray_pair[0][0],
                     round(_tray_pair[0][1] + _TR.SPEC["Ly"] / 2.0 + TRAY_GAP_MM / 2.0, 2),
                     _TR.SPEC["T"] / 2.0]]
    _tbl_struct = struct.get("cell.structure.table") or {}
    _old_table_pos = list(_tbl_struct.get("pos_mm") or [650.0, 250.0, -15.0])
    _table_pos = list(_old_table_pos)
    _table_size = list(_tbl_struct.get("size_mm") or [600.0, 1600.0, 30.0])
    if marvin_robot:
        # marvin 布局: 前黄桌 x[230,830], 后灰桌 x[-670,-70], 两桌间距 300, 机器人中心 x=80 位于中间
        _table_pos = [530.0, 250.0, -15.0]
        _dx_y = 530.0 - float(_old_table_pos[0])
        _tray_pair = [[round(q[0] + _dx_y, 2), q[1], q[2]] for q in _tray_pair]
        _tray_single = [[round(q[0] + _dx_y, 2), q[1], q[2]] for q in _tray_single]
    _tray_pos = _tray_single if single_tray else _tray_pair
    try:
        urdf = _AR.get_urdf()
    except Exception as e:                                     # noqa: BLE001
        return {"ok": False, "err": "8797 /api/urdf 取不到: %s" % e}

    pay = {
        "ok": True, "unit": "mm", "frame": "base_link",
        "robot_variant": ("marvin" if marvin_robot else "standard"),
        "robot_name": ("Marvin Pro 机器人 (M6S CCS-809 双臂 + 顶/侧/后视 · 底盘无箱体)" if marvin_robot
                       else "黑色箱体小车 + 双臂 + 顶视相机"),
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
        "table": {"spec": tb, "pos_mm": _table_pos,
                  "size_mm": _table_size,
                  "src": "space_table_page.SPEC + place_cells.cell.structure.table",
                  "designed": ["桌腿 50×50 (无横撑/横杆)"]},
        "table_gray": {"pos_mm": ([-370.0, 250.0, -15.0] if marvin_robot else [-660.0, 250.0, -15.0]),
                       "size_mm": _table_size,
                       "src": "同规格灰桌; marvin: 两桌间距300, 机器人x=80居中; 标准: 车后60缝"},
        "cart": {"spec": ct, "pos_mm": (struct.get("cell.structure.chassis") or {}).get("pos_mm"),
                 "size_mm": (struct.get("cell.structure.chassis") or {}).get("size_mm"),
                 "src": "space_cart_page.SPEC (tcp-ar.html CHS) + place_cells.cell.structure.chassis"},
        "arms": arm_joints(),
        "arm_mount_src": "tcp-ar.html LARM.off=[0,0.5,0] · CHS.cy=0.25 ⇒ 右臂(0,0) 左臂(0,+500)",
        "tray": {"spec": dict(_TR.SPEC),
                 "name": "space/tray 左盘 (MOD30) " + ("×1 (单 tray 盘场景)" if single_tray else "×2 (双 tray 盘场景)"),
                 "pos_mm": _tray_pos,
                 "gap_mm": 0.0 if single_tray else TRAY_GAP_MM,
                 "single": bool(single_tray),
                 "rot_deg": 0,
                 "src": "space_tray_page.SPEC (MOD30: 3 排 × 10 槽, 模块 149.7×22.58, 间隙 15) · "
                        "落位 = " + ("桌子中心单只居中 (单 tray 盘场景)" if single_tray
                                     else "桌子中心 cell.structure.table 顶面 z=0, 两只沿桌长 Y 并排"),
                 "note": ("单 tray 盘场景: 黄桌只 1 只 tray 居中, 左右臂共享同一只盘的低/高 y 槽区"
                          if single_tray else "双 tray 盘场景: 两只沿桌长 Y 并排; rot=0 ⇒ 长边 545 沿桌子纵深 X")},
        "module": {"L": 149.7, "W": 22.58, "H": 10.0, "n": 12,
                   "fMetal": 0.52, "fPlast": 0.72, "ring_h": 3.0, "holeL": 32.9, "holeW": 10.84,
                   "hole_thk": 0.6, "ring_align": "bottom",
                   "metal": "#cdd5dd", "plast": "#2b333d", "ring": "#2ee05f", "hole": "#0d2f16",
                   "ring_yellow": "#f2c31a", "hole_yellow": "#4a3a0a",
                   "heatsink": {"L": 64.0, "W": 18.0, "base_t": 2.0, "fin_h": 6.0, "n_fin": 7, "fin_t": 1.4,
                                "fin_gap": 1.3667, "total_h": 8.0, "x_range": [-68.0, -4.0], "z_range": [10.0, 18.0],
                                "material": "6061-T6 黑色阳极氧化"},
                   "src": "8797 MOD30 / tcp-ar drawModOne: 沿长边 52% 金属壳 / 20% 塑料尾 / 28% 绿拉环(高 3.0, 底边与模块底边平行/齐平)",
                   "fill_side": "neg"},
        "pan_stack": {"levels": PAN_STACK_LEVELS, "pitch_mm": _PN.SPEC["H"], "side": "neg",
                      "note": "上料盘(近端两只)向上堆叠 8 盘 × 2 处 = 16 盘; 节距 = 盘高 40mm 贴叠"},
        "pan": {"spec": dict(_PN.SPEC), "name": "space/pan 4#方盘",
                "pos_mm": _pan_positions(_tray_pair, _TR.SPEC, _PN.SPEC),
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

    def _mods_of(q, pid, side, lvl, variant="green"):
        mz = q[2] + H_p / 2 - mH_ / 2 - 4.0
        out = []
        for k in range(n_pm):
            mm = {"id": "%s_%s_%d" % (side.lower(), pid, k), "side": side, "ring": variant,
                  "pan": [q[0], q[1]], "pan_xyz": [q[0], q[1], q[2]], "lvl": lvl, "k": k,
                  "xyz": [round(q[0], 2), round(q[1] + (-spanX / 2 + mW / 2 + k * (mW + GAP_PAN)), 2), round(mz, 2)]}
            if variant == "yellow":
                mm["heatsink"] = True
            out.append(mm)
        return out

    # 架子车落位 (2026-12-17 老倪: 向后挪到灰桌后面, 与灰桌 X 对齐):
    # x = 灰桌中心 gray_cx = 车心 - 车半长 - 60 缝 - 桌半深 = 0-300-60-300 = -660 (架 600 长恰好覆盖灰桌 -960..-360)
    # y 仍在桌子两端外侧 (-825 / 镜像 +1325), 与改前同法 (桌端外侧 + 架子 W/2 + 50 缝)
    _tsiz = pay["table"]["size_mm"] or [600.0, 1600.0, 30.0]
    _tdx = min(_tsiz[0], _tsiz[1]) / 2.0
    _cpos = pay["cart"]["pos_mm"] or [0.0, 250.0, -375.0]
    _clx = (pay["cart"].get("size_mm") or [600.0, 800.0, 750.0])[0] / 2.0
    gray_cx_r = (-370.0 if marvin_robot else (_cpos[0] - _clx - 60.0 - _tdx))   # marvin: 灰桌中心 X = -370; 标准: -660
    rack_pos_r = [gray_cx_r,
                  (pay["table"]["pos_mm"][1] - pay["table"]["size_mm"][1] / 2) - rs["W"] / 2 - float(__import__("os").environ.get("ZMAX_RACK_GAP", "50"))]
    st_gap = float(__import__("os").environ.get("ZMAX_ST_GAP", "150"))   # 两摞之间留缝; 换盘时夹爪要从中间下去
    if marvin_robot:
        # 老倪: 4 台三层架子车全部移到后灰桌后面 (-X 方向), 一字排开整齐摆放
        # 灰桌 x[-670,-70], 架长600沿X: 架中心 x = -670 - 50缝 - 300 = -1020 (x[-1320,-720])
        # 4 台沿 Y: 中心距 450+50=500, 以灰桌中心 y=250 对称: -500 / 0 / +500 / +1000
        _tcy0 = float(pay["table"]["pos_mm"][1])
        _row_sp = float(rs["W"]) + 50.0
        _row_y = [round(_tcy0 - 1.5 * _row_sp, 2), round(_tcy0 - 0.5 * _row_sp, 2),
                  round(_tcy0 + 0.5 * _row_sp, 2), round(_tcy0 + 1.5 * _row_sp, 2)]
        _rack_x = round(gray_cx_r - _tdx - 50.0 - float(rs["L"]) / 2.0, 2)
        _rack_y_side = {"R": _row_y[0], "L": _row_y[3]}          # 绿: 两端
        _rack_y_pair = {"YR": _row_y[1], "YL": _row_y[2]}        # 红: 中间
    for side in SIDE_NAMES:
        if marvin_robot:
            rp = [_rack_x, _rack_y_side[side]]
        else:
            rp = list(rack_pos_r) if side == "R" else [rack_pos_r[0], MIR(rack_pos_r[1])]
        gx = [rp[0] - (sp["W"] / 2 + st_gap / 2), rp[0] + (sp["W"] / 2 + st_gap / 2)]
        pans = []
        for gi, x0 in enumerate(gx):
            _yel_stack = bool(marvin_robot and side == "R" and gi == 0)   # 右臂方向架子车最后面一整摞 (x=-1210, 8盘×12)
            for lv in range(RACK_STACK_LEVELS):
                xyz = [round(x0, 2), round(rp[1], 2), round(H_p / 2 + lv * H_p, 2)]
                pid = "%s_rack%dl%d" % (side, gi, lv)
                _pmeta = {"xyz": xyz, "group": gi, "lvl": lv, "on": "rack", "id": pid, "side": side}
                if _yel_stack: _pmeta["ring"] = "yellow"
                pans.append(_pmeta)
                _smeta = {"xyz": xyz, "lvl": lv, "id": pid, "side": side, "on": "rack"}
                if _yel_stack: _smeta["ring"] = "yellow"
                stack_pos.append(_smeta)
                mods.extend(_mods_of(xyz, pid, side, lv, variant=("yellow" if _yel_stack else "green")))
        racks[side] = {"side": side, "spec": rs,
                       "pos_mm": [round(rp[0], 2), round(rp[1], 2), -rs["H"]],
                       "levels_z": [round(-rs["H"] + v, 2) for v in rs["levels"]],
                       "pans": pans, "n_pans": len(pans),
                       "module_ring": ("green + yellow 96 (后摞 group0 x=-1210, 8盘×12)" if (marvin_robot and side == "R") else "green"),
                       "yellow_stack_note": ("Marvin: 右臂方向 (-Y, y=-500) 三层架子车最后面一整摞 (x=-1210, group0, 8盘×12=96) 绿色拉环光模块已替换为黄色拉环+顶面散热片光模块 (/space/modyellow)" if (marvin_robot and side == "R") else None),
                       "src": ("space_rack_page.SPEC (600×450×750, 三层 120/435/750) · 灰桌后面一字排开 (4台整齐并列, x=-1020 对齐, y=-500/0/500/1000, 50缝)"
                               if marvin_robot else
                               "space_rack_page.SPEC (600×450×750, 三层 120/435/750) · %s 端, 台面与桌面同高 · 向后挪到灰桌后面与灰桌对齐 (x=-660, 架长 600 覆灰桌 -960..-360)"
                               % ("近端" if side == "R" else "远端(镜像)"))}
    # ── 2 台红色拉环光模块三层架子车 (原在黄桌两端, 2026-12-17 晚老倪: 移到后面灰桌, 跟绿色小车对齐) ──
    #    位置: 与绿色架子车同一 x=-660 (灰桌中心线), 沿 Y 排在绿色车外侧 (50 缝):
    #          近端 y=-1325 (绿车 -825 外侧) / 远端 y=+1825 (绿车 +1325 外侧)
    #    以后从后面灰桌上料; 红拉环口径 = /space/modred: 高 3.0mm, 顶面与模块上表面平齐
    rack_pos_y = ([_rack_x, 0.0] if marvin_robot
                  else [rack_pos_r[0], rack_pos_r[1] - (rs["W"] + 50.0)])
    racks_front = {}
    for fside, fkey in (("R", "YR"), ("L", "YL")):
        if marvin_robot:
            rp = [_rack_x, _rack_y_pair[fkey]]
        else:
            rp = list(rack_pos_y) if fside == "R" else [rack_pos_y[0], MIR(rack_pos_y[1])]
        gx = [rp[0] - (sp["W"] / 2 + st_gap / 2), rp[0] + (sp["W"] / 2 + st_gap / 2)]
        pans_f = []
        for gi, x0 in enumerate(gx):
            for lv in range(RACK_STACK_LEVELS):
                xyz = [round(x0, 2), round(rp[1], 2), round(H_p / 2 + lv * H_p, 2)]
                pid = "%s_rack%dl%d" % (fkey, gi, lv)
                pans_f.append({"xyz": xyz, "group": gi, "lvl": lv, "on": "rack_y",
                               "id": pid, "side": fside, "ring": "red"})
                stack_pos.append({"xyz": xyz, "lvl": lv, "id": pid, "side": fside,
                                  "on": "rack_y", "ring": "red"})
                mods.extend(_mods_of(xyz, pid, fkey, lv, variant="red"))
        racks_front[fkey] = {"side": fside, "spec": rs,
                             "pos_mm": [round(rp[0], 2), round(rp[1], 2), -rs["H"]],
                             "levels_z": [round(-rs["H"] + v, 2) for v in rs["levels"]],
                             "pans": pans_f, "n_pans": len(pans_f), "module_ring": "red",
                             "src": ("space_rack_page.SPEC (600×450×750, 三层 120/435/750) · 灰桌后面一字排开 (4台之一, x=-1020, y=%s, 与相邻车50缝) · 16 盘方盘 × 12 个红色拉环光模块 (红拉环高 3mm 顶面平齐, 见 /space/modred)"
                                     % _rack_y_pair[fkey] if marvin_robot else
                                     "space_rack_page.SPEC (600×450×750, 三层 120/435/750) · 已移到后面灰桌与绿色光模块小车对齐 (x=-660 同线, %s, 绿车外侧 50 缝) · 16 盘方盘 × 12 个红色拉环光模块 (红拉环高 3mm 顶面平齐, 见 /space/modred)"
                                     % ("近端 y=-1325" if fside == "R" else "远端 y=+1825(镜像)"))}
        racks[fkey] = racks_front[fkey]
    pay["racks_front"] = racks_front
    # 桌面 4 只 (黄色桌子): 近端 2 只给 R, 远端 2 只给 L — 全部绿色拉环光模块, 不许红环混入绿盘
    tcy = pay["table"]["pos_mm"][1]
    YTAB_COUNTS = [3, 4, 5, 6]          # 前面黄桌 4 只方盘: 不要满盘, 件数分别 3 / 4 / 5 / 6
    for i, q in enumerate(pay["pan"]["pos_mm"]):
        side = "R" if q[1] < tcy else "L"
        pid = "%s_tab%d" % (side, i % 2)
        N = YTAB_COUNTS[i] if i < len(YTAB_COUNTS) else n_pm
        rnd = random.Random("yellowtab-partial:%s:%d" % (pid, N))
        slots = sorted(rnd.sample(range(n_pm), N))             # 12 槽里随机选 N 槽 (不满盘)
        ms = [m for m in _mods_of(q, pid, side, 0, variant="green") if m["k"] in slots]
        for m in ms:
            m["ring"] = "green"
        stack_pos.append({"xyz": [q[0], q[1], q[2]], "lvl": 0, "id": pid, "side": side, "on": "table", "ring": "green"})
        mods.extend(ms)
    # 后面的灰色桌子: 只保留中间两盘 (y=50/450, 后视 ringB 视野内); 两侧方盘已删。
    # 红/绿/黄阶段都只用这两个中间盘位; 盘中件取空后由三层架子车把同色满方盘直接换到中间
    # (graySwapPlan 同色补盘 / prepareSourcePans 换色补盘), 不再使用两侧 G_tab0/G_tab1。
    gray_cx = (-370.0 if marvin_robot else
               (pay["cart"]["pos_mm"][0] - pay["cart"]["size_mm"][0] / 2.0 - 60.0
                - pay["table"]["size_mm"][0] / 2.0))
    for ri, trq in enumerate(sorted(_tray_pair, key=lambda q: q[1])):
        rq = [round(gray_cx, 2), round(trq[1], 2), round(trq[2], 2) + 15.0]
        rid = "GR_tab%d" % ri
        stack_pos.append({"xyz": rq, "lvl": 0, "id": rid, "side": "GR", "on": "table_gray", "ring": "red"})
        mods.extend(_mods_of(rq, rid, "GR", 0, variant="red"))
    pay["racks"] = racks
    pay["rack"] = racks["R"]
    pay["pan"]["stack_pos"] = stack_pos
    pay["pan"]["mods"] = mods
    n_g = sum(1 for m in mods if m.get("ring") == "green")
    n_r = sum(1 for m in mods if m.get("ring") == "red")
    n_y = sum(1 for m in mods if m.get("ring") == "yellow")
    pay["pan"]["stack_note"] = ("四台三层架子车各 2 组 × %d 盘 + 黄桌桌面 4 盘 (不满盘, 件数分别 3/4/5/6 = 18 件, 红绿随机混排) + 灰桌桌面 2 盘 (中间 2 红, 后视 ringB 视野内; 两侧绿盘已删) = %d 只方盘, 共 %d 个模块"
                                " (绿色 %d; 红色 %d; 黄色 %d (右臂方向 R 车最后面一整摞 x=-1210 group0 8盘×12=96 黄拉环+顶面散热片); 其中架子车绿/红/黄 + 灰桌桌面中间红24 + 黄桌桌面合计15; 红绿黄都从三层架子车直接补到灰桌中间两盘)"
                                % (RACK_STACK_LEVELS, len(stack_pos), len(mods), n_g, n_r, n_y))
    # tray 栈: 双 tray 盘场景两侧各一塔; 单 tray 盘场景黄桌居中只 1 只 (逻辑上左右臂共享, 槽区各取低/高 y)
    trs = sorted(pay["tray"]["pos_mm"], key=lambda q: q[1])
    stacks = []
    if single_tray:
        b = trs[0]
        stacks.append({"side": "R", "pos": b, "levels": TRAY_STACK_LEVELS,
                       "pitch_mm": pay["tray"]["spec"]["T"],
                       "xyz": [[b[0], b[1], round(b[2] + k * pay["tray"]["spec"]["T"], 2)]
                               for k in range(TRAY_STACK_LEVELS)],
                       "ids": ["R_tray1"]})
    else:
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
    # ── 桌面填充平板 (2026-12-17): 小车四周缝装平板 (前后=小车↔黄/灰桌 · 左右=两桌之间小车两侧缺口), 螺栓固定在小车上 ──
    tb_pos = pay["table"]["pos_mm"] or [650, 250, -15]
    tsiz = pay["table"]["size_mm"] or [tb["Dd"], tb["L"], tb["T"]]
    tdx, tdy = min(tsiz[0], tsiz[1]) / 2.0, max(tsiz[0], tsiz[1]) / 2.0  # 桌 半深(X)/半长(Y)
    cpos = pay["cart"]["pos_mm"] or [0, 250, -375]
    clx, cly = ct["L"] / 2.0, ct["W"] / 2.0              # 车 X 半长 / Y 半宽
    gray_cx = (-370.0 if marvin_robot else (cpos[0] - clx - 60.0 - tdx))   # marvin: 灰桌 x=-370; 标准: 车后60缝
    _CLR, _THK, _ZTOP = 0.5, 12.0, 0.0
    xL_gray, xR_yel = gray_cx + tdx, tb_pos[0] - tdx     # 灰桌右边 / 黄桌左边 (-360 / 350)
    y0_tab, y1_tab = tb_pos[1] - tdy, tb_pos[1] + tdy    # 桌 Y 范围 (-550..1050)
    cx0, cx1 = cpos[0] - clx, cpos[0] + clx              # 车 X 范围 (-300..300)
    cy0, cy1 = cpos[1] - cly, cpos[1] + cly              # 车 Y 范围 (-150..650)
    plates = []

    def _add_plate(axis, x0, x1, y0, y1, seam, out, against, kind):
        width = round((x1 - x0) if axis == "x" else (y1 - y0), 2)
        px0, px1 = x0 + _CLR, x1 - _CLR
        py0, py1 = y0 + _CLR, y1 - _CLR
        straps, brackets = [], []
        if axis == "x":                                  # 缝沿 Y; 压板 60(跨缝 X)×36(Y); 托架贴车 X 侧面
            stations = [cpos[1] - 200.0, cpos[1], cpos[1] + 200.0]
            for sy in stations:
                straps.append({"center": [seam, sy, _ZTOP + 2.5], "size": [60.0, 36.0, 5.0],
                               "bolts": [[seam - 15.0, sy, 0.0], [seam + 15.0, sy, 0.0]]})
                hw = width - 4.0
                brackets.append({"axis": "x", "seam": seam, "dir": out, "at": sy,
                                 "leg_v": {"lo": sorted([seam, seam + out * 6.0]), "z": [-70.0, -12.0]},
                                 "leg_h": {"lo": sorted([seam, seam + out * hw]), "z": [-18.0, -12.0]},
                                 "bolts_M8": [[seam + out * 6.0, sy - 9.0, -40.0],
                                              [seam + out * 6.0, sy + 9.0, -40.0]]})
        else:                                            # 缝沿 X; 压板 36(X)×60(跨缝 Y); 托架贴车 Y 侧面
            _pcx = (x0 + x1) / 2.0
            stations = [_pcx - 110.0, _pcx, _pcx + 110.0]
            for sx in stations:
                straps.append({"center": [sx, seam, _ZTOP + 2.5], "size": [36.0, 60.0, 5.0],
                               "bolts": [[sx, seam - 15.0, 0.0], [sx, seam + 15.0, 0.0]]})
                hw = width - 4.0
                brackets.append({"axis": "y", "seam": seam, "dir": out, "at": sx,
                                 "leg_v": {"lo": sorted([seam, seam + out * 6.0]), "z": [-70.0, -12.0]},
                                 "leg_h": {"lo": sorted([seam, seam + out * hw]), "z": [-18.0, -12.0]},
                                 "bolts_M8": [[sx - 9.0, seam + out * 6.0, -40.0],
                                              [sx + 9.0, seam + out * 6.0, -40.0]]})
        plates.append({"axis": axis, "kind": kind, "against": against,
                       "gap": [round(x0, 2), round(x1, 2), round(y0, 2), round(y1, 2)],
                       "gap_w": width,
                       "x": [round(px0, 2), round(px1, 2)], "y": [round(py0, 2), round(py1, 2)],
                       "z": [_ZTOP - _THK, _ZTOP], "thk": _THK,
                       "size": [round(px1 - px0, 2), round(py1 - py0, 2), _THK],
                       "center": [round((px0 + px1) / 2.0, 2), round((py0 + py1) / 2.0, 2), _ZTOP - _THK / 2.0],
                       "seam": seam, "dir": out, "seam_x": seam,
                       "straps": straps, "brackets": brackets,
                       "n_strap": len(straps), "n_M6": 2 * len(straps), "n_M8": 2 * len(brackets)})

    if marvin_robot:
        # marvin: 中间 30cm 桌面补完整, 围绕机器人立柱开孔 (立柱占 x[5,155], y[150,350]), 其余全铺满且板边精确相接 (无缝)
        # 6 块板: ±Y 两块侧板 + 机器人四周 4 块 (西/东/南/北) → 中间带 x[-70,230]×y[-550,1050] 只留立柱孔
        _rx0 = 5.0    # 机器人立柱 x0 = ROB.x(80) - 75
        _rx1 = 155.0  # 机器人立柱 x1 = ROB.x(80) + 75
        _ry0 = 150.0  # 立柱 y0 = ROB.y(250) - 100
        _ry1 = 350.0  # 立柱 y1 = ROB.y(250) + 100
        for (_x0, _x1, _y0, _y1, lbl) in (
                (xL_gray, xR_yel, cy1, y1_tab, "中间30cm桌面 +Y (黄/灰桌之间)"),
                (xL_gray, xR_yel, y0_tab, cy0, "中间30cm桌面 −Y (黄/灰桌之间)"),
                (xL_gray, _rx0, cy0, cy1, "机器人左侧桌面 (灰桌边→立柱)"),
                (_rx1, xR_yel, cy0, cy1, "机器人右侧桌面 (立柱→黄桌边)"),
                (_rx0, _rx1, cy0, _ry0, "机器人 −Y 侧桌面 (立柱前)"),
                (_rx0, _rx1, _ry1, cy1, "机器人 +Y 侧桌面 (立柱后)")):
            plates.append({
                "axis": "x", "kind": "gap_fill", "against": lbl, "side": "",
                "gap": [round(_x0, 2), round(_x1, 2), round(_y0, 2), round(_y1, 2)],
                "gap_w": round(_x1 - _x0, 2),
                "x": [round(_x0, 2), round(_x1, 2)], "y": [round(_y0, 2), round(_y1, 2)],
                "z": [_ZTOP - _THK, _ZTOP], "thk": _THK,
                "size": [round(_x1 - _x0, 2), round(_y1 - _y0, 2), _THK],
                "center": [round((_x0 + _x1) / 2.0, 2), round((_y0 + _y1) / 2.0, 2), _ZTOP - _THK / 2.0],
                "seam": None, "dir": 0, "straps": [], "brackets": [],
                "n_strap": 0, "n_M6": 0, "n_M8": 0,
                "note": "顶面 z=0 与桌面齐平; 板边精确贴合相邻桌/板, 无缝隙; 机器人立柱孔 x[5,155] y[150,350] 由机器人身体自然占位"
            })
    else:
        _add_plate("x", cx1, xR_yel, cy0, cy1, cx1, +1.0, "黄桌 (小车 +X)", "gap_table")
        _add_plate("x", xL_gray, cx0, cy0, cy1, cx0, -1.0, "灰桌 (小车 −X)", "gap_table")
        _add_plate("y", -150.0, 150.0, cy1, y1_tab, cy1, +1.0, "工位 +Y 端缺口 (两桌之间, 前后300)", "gap_side")
        _add_plate("y", -150.0, 150.0, y0_tab, cy0, cy0, -1.0, "工位 −Y 端缺口 (两桌之间, 前后300)", "gap_side")

        # 前后连接平板: 前黄桌/后灰桌与中间300深平板相连
        x_mid0, x_mid1 = -149.5, 149.5
        for (yy0, yy1, ylab) in ((cy1, y1_tab, '+Y'), (y0_tab, cy0, '−Y')):
            py0, py1 = yy0 + _CLR, yy1 - _CLR
            for (ex0, ex1, kind, label) in (
                    (x_mid1, xR_yel, "ext_front_yellow", "连接平板 · 前黄桌 ←→ 中间30cm平板"),
                    (xL_gray, x_mid0, "ext_back_gray", "连接平板 · 后灰桌 ←→ 中间30cm平板")):
                plates.append({
                    "axis": "x", "kind": kind, "against": label, "side": ylab,
                    "gap": [round(ex0, 2), round(ex1, 2), round(yy0, 2), round(yy1, 2)],
                    "gap_w": round(ex1 - ex0, 2),
                    "x": [round(ex0, 2), round(ex1, 2)],
                    "y": [round(py0, 2), round(py1, 2)],
                    "z": [_ZTOP - _THK, _ZTOP], "thk": _THK,
                    "size": [round(ex1 - ex0, 2), round(py1 - py0, 2), _THK],
                    "center": [round((ex0 + ex1) / 2.0, 2), round((py0 + py1) / 2.0, 2), _ZTOP - _THK / 2.0],
                    "seam": None, "dir": 0, "straps": [], "brackets": [],
                    "n_strap": 0, "n_M6": 0, "n_M8": 0,
                    "note": "顶面 z=0 与桌子/中间平板齐平, 一侧贴桌边, 另一侧贴中间30cm平板边, 连成整块台面"
                })
    _gap_note = ("marvin 布局: 前黄桌 x[230,830], 后灰桌 x[-670,-70], 两桌间距 300mm, 机器人 x=80 居中; "
                 "中间 x[-70,230] 桌面补满: 6 块板覆盖 ±Y 侧板 + 机器人立柱四周, 仅在机器人立柱 x[5,155]×y[150,350] 处留孔, 板边精确相接无缝隙; "
                 "右侧: 吸盘治具 (y=-290) + 翻转电机 flipS (y=-489); 左侧: 取消吸盘治具, 保留 1 台翻转电机 flipN (x=91, y=980), 改为前后双面翻转夹爪形态 (前 +X / 后 −X 各一副长叉夹爪, 内侧电机已删除)" if marvin_robot else
                 "黑色小车四周填充平板: 前后=小车→黄桌(50) / 灰桌(60) 缝, 左右=两桌之间小车 +Y/−Y 两个缺口(300×400, 前后缩短到300)；"
                 "4 块板顶面 z=0 与桌面/车顶齐平, 厚 12 → 黄桌+灰桌+小车+4 板连成一整块 1910×1600 工作台面; "
                 "连接=每块板 3 块跨缝压板(60×36×5, 每块 2×M6: 1 入车顶板 + 1 入平板) + 3 个车侧 L 托架"
                 "(竖肢 2×M8 拧入车体, 横肢托板底), 全部螺栓固定在小车上")
    pay["gap_plates"] = {
        "note": _gap_note,
        "thk": _THK, "clearance_mm": _CLR, "bolt_std": {"strap": "M6 内六角", "bracket": "M8 六角"},
        "work_area": {"x": [round(gray_cx - tdx, 2), round(tb_pos[0] + tdx, 2)],
                      "y": [round(y0_tab, 2), round(y1_tab, 2)],
                      "size": [round((tb_pos[0] + tdx) - (gray_cx - tdx), 2), round(y1_tab - y0_tab, 2)]},
        "plates": plates,
        "total": {"plates": len(plates), "M6": sum(p["n_M6"] for p in plates),
                  "M8": sum(p["n_M8"] for p in plates)}}
    # ── 顶视相机安装环 (2026-12-17): φ200 环装在黑色机器人顶视相机上方, 前后各 1 相机, 两侧钢条夹在立柱两侧 ──
    pay["cam_ring"] = {
        "note": "黑色机器人顶视相机 (立柱 φ140×328 + 法兰 φ189×12) 上方装 φ200 环形圈: OD200/ID168/厚14, "
                "z 433..447 (立柱顶 328 / 相机顶 ~359 之上); 环 +X 前 / −X 后 各装 1 只相机 90×25×25, "
                "俯角 45°, 分别向前/向后看; 两侧细长钢条 22×4×L118 从立柱 φ140 两侧抱箍 (z=306..326) "
                "斜上到环底 (y=±74→±88), 抱箍每侧 2×M5 夹紧 + 环顶每侧 2×M5 压紧",
        "cart_pos_mm": [cpos[0], cpos[1]], "column_axis_local": [0.0, 0.0],
        "ring": {"OD": 200.0, "ID": 168.0, "band_w": 16.0, "thk": 14.0, "z": [433.0, 447.0], "center_z": 440.0},
        "strips": [{"side": "+Y", "size": [22.0, 4.0, round((((88.0-74.0)**2 + (433.0-316.0)**2) ** 0.5), 1)],
                    "bottom": [0.0, 74.0, 316.0], "top": [0.0, 88.0, 433.0]},
                   {"side": "-Y", "size": [22.0, 4.0, round((((88.0-74.0)**2 + (433.0-316.0)**2) ** 0.5), 1)],
                    "bottom": [0.0, -74.0, 316.0], "top": [0.0, -88.0, 433.0]}],
        "clamp": {"type": "抱箍", "r": 73.0, "z": [306.0, 326.0], "bolt": "M5", "per_strip": 2},
        "cameras": [{"name": "camFront", "pos": [86.0, 0.0, 453.0], "lens_dir": "+X", "tilt_deg": 45.0,
                     "body": [25.0, 90.0, 25.0]},
                    {"name": "camBack", "pos": [-86.0, 0.0, 453.0], "lens_dir": "-X", "tilt_deg": 45.0,
                     "body": [25.0, 90.0, 25.0]}],
        "src": "space/topcam SPEC (body 90×25×25 / tilt 35°)"}
    # ── 翻转电机 + 长叉夹爪 ×2 (2026-12-17): 黑色机器人两侧桌面各 1 台, 4×M8 螺栓固定, 夹光模块翻转 180° ──
    _flip_spec = {"tineL": 100.0, "tineW": 34.0, "tineT": 22.0, "beamT": 34.0,
                  "hubD": 84.0, "hubL": 26.0, "clampW": 40.0, "clampL": 68.0, "clampT": 8.0,
                  "gap_open": 90.0, "gap_clamped": 24.0, "axis_z": 200.0,
                  "theta_range": [0, 180], "theta_default": 90.0, "ctrl_axis": "X",
                  "mount": "卧式平躺: 底板贴桌面螺栓固定 + 低底块托电机, 电机/叉轴水平 (无高立柱)",
                  "module": "光模块 149.7×22.58×10 横夹在两长指间 (长轴沿 X) 随叉翻转"}
    pay["flip_motors"] = {
        "name": "翻转电机 (长叉夹爪) ×2 · 中间夹着的桌子 (黑色机器人 ±Y 两侧填充平板) · 平躺安装",
        "note": "不放在前后黄/灰桌上, 改放在中间夹着的桌子 (机器人 ±Y 两侧 300×399 中间30cm桌面, 位于前黄桌/后灰桌之间, 顶面 z=0): "
                "左右两台同一个方向 (yaw 0), 叉指都沿 +X 指向黄色桌子; 旋转轴 X 与两叉之间的中心线重合, "
                "光模块长轴沿 X、中心落在旋转轴上, θ 0..180° 绕 X 自转翻正反面; "
                "卧式平躺 (底板贴平板 4×M8 螺栓固定 + 140×86 低底块托电机, 无高立柱); "
                "叉轴沿 X, 高 200mm; 长指 100mm, 光模块横夹在两长指间 gap=24",
        "spec": _flip_spec,
        "units": [
            {"id": "flipN", "table": "中间夹着的桌子 · +Y 侧填充平板 (黑色机器人左侧)",
             "fork_axis": [91.0, 989.0, 200.0],
             "yaw_deg": 0.0, "gap": 24.0, "theta_default": 90.0, "fork_dir": "+X (朝向黄色桌子)",
             "plate": {"size": [160.0, 120.0, 12.0], "center_local": [-80.0, 0.0],
                       "center_world": [11.0, 989.0, 6.0], "bolt": "M8×4 (穿越底板+中间平板, 底侧螺母)"},
             "bolts_local": [[-140.0, -45.0], [-140.0, 45.0], [-20.0, -45.0], [-20.0, 45.0]],
             "bolts_world_xy": [[-49.0, 944.0], [-49.0, 1034.0], [71.0, 944.0], [71.0, 1034.0]],
             "clearance": {"plate_x": [-69.0, 91.0], "base_plate_x": [-69.0, 91.0],
                           "fork_tip_x": 231.0, "clamp_x": 120.0, "to_yellow_table_edge_x": -1.0},
             "mount_note": "中间平板 +Y 侧 (x∈[-69.5,229.5], y∈[650.5,1049.5], 厚12, 顶面 z=0): 靠外侧布置, 底板 160×120 落在 x∈[-69,91], y∈[929,1049], 4×M8 固定; 两长叉沿 +X 指向黄色桌子, 叉尖 x=231; 两叉中心线与旋转轴 X 重合; 模块夹持中心靠叉尖 x=211; 让出内侧 y∈[650.5,929] 给吸盘治具"},
            {"id": "flipS", "table": "中间夹着的桌子 · −Y 侧填充平板 (黑色机器人右侧)",
             "fork_axis": [91.0, -489.0, 200.0],
             "yaw_deg": 0.0, "gap": 24.0, "theta_default": 90.0, "fork_dir": "+X (朝向黄色桌子)",
             "plate": {"size": [160.0, 120.0, 12.0], "center_local": [-80.0, 0.0],
                       "center_world": [11.0, -489.0, 6.0], "bolt": "M8×4 (穿越底板+中间平板, 底侧螺母)"},
             "bolts_local": [[-140.0, -45.0], [-140.0, 45.0], [-20.0, -45.0], [-20.0, 45.0]],
             "bolts_world_xy": [[-49.0, -534.0], [-49.0, -444.0], [71.0, -534.0], [71.0, -444.0]],
             "clearance": {"plate_x": [-69.0, 91.0], "base_plate_x": [-69.0, 91.0],
                           "fork_tip_x": 231.0, "clamp_x": 120.0, "to_yellow_table_edge_x": -1.0},
             "mount_note": "中间平板 −Y 侧 (x∈[-69.5,229.5], y∈[-549.5,-150.5], 厚12, 顶面 z=0): 靠外侧布置, 底板落在 x∈[-69,91], y∈[-549,-429], 4×M8 固定; 两长叉沿 +X 指向黄色桌子, 叉尖 x=231; 两叉中心线与旋转轴 X 重合; 模块夹持中心靠叉尖 x=211; 让出内侧 y∈[-429,-150.5] 给吸盘治具"}],
        "src": "space_flipmotor SPEC (长叉夹爪 100×34×22 ×2 · 开档 · 轴毂 φ84×26 · 夹持板 40×68×8) + 设计底座/低底块 (平躺)"}
    if marvin_robot:
        # Marvin 布局: 左侧 (+Y) 取消单吸盘/4吸盘治具, 换成第 2 台翻转电机;
        # 左侧两台 (y=720 / 980) 与右侧一台 (y=-489) 同向 yaw0、同 X 轴 x=91, 左侧两台相对平板中心 y=850 对称, 底板净距 140, 两侧边距各 10
        _uN = next(u for u in pay["flip_motors"]["units"] if u.get("id") == "flipN")
        _uS = next(u for u in pay["flip_motors"]["units"] if u.get("id") == "flipS")
        def _place_unit(u, y, note):
            u["fork_axis"] = [91.0, float(y), 200.0]
            u["plate"]["center_world"] = [11.0, float(y), 6.0]
            u["bolts_world_xy"] = [[-49.0, float(y - 45)], [-49.0, float(y + 45)],
                                   [71.0, float(y - 45)], [71.0, float(y + 45)]]
            u["mount_note"] = note
        _place_unit(_uN, 980.0,
            "Marvin 左侧 +Y 平板 (x[-69.5,229.5], y∈[650.5,1049.5]): 唯一左侧翻转电机 flipN (内侧 flipN2 已删除), 底板 160×120 落 x[-69,91], y[920,1040], 4×M8 固定; 前后双面翻转夹爪: 前叉 +X 叉尖 x=231 / 夹持中心 x=211, 后叉 −X 叉尖 x=−49 / 夹持中心 x=−29 (朝灰桌侧); 叉轴高 z=200, yaw0")
        _uN["dual_fork"] = True
        _uN["dual_fork_note"] = "前后都有翻转夹子抓: 同一旋转轴 (X 轴, z=200) 上装前(+X)/后(−X)两副长叉夹爪; 电机本体下沉到轴下 z≈130 让出后叉通道; 主流程仍用前叉夹持中心 (local x=120, world x=211)"
        _uN["dual_fork_geometry"] = {"front_clamp_local_x": 120.0, "rear_clamp_local_x": -120.0,
                                     "front_tip_world_x": 231.0, "rear_tip_world_x": -49.0,
                                     "tines": "前/后各 2 指 (100×34×22), 对称 (±Y ±29), 绕同一 X 轴翻转 θ 0..180°"}
        pay["flip_motors"]["name"] = "翻转电机 (长叉夹爪) ×2 · Marvin: 左侧 1 台前后双面翻转夹爪 + 右侧 1 台 · 平躺安装"
        pay["flip_motors"]["note"] = ("Marvin 布局: 左侧 (+Y) 取消单/4吸盘治具, 只保留 1 台翻转电机 flipN (x=91, y=980), 已删除内侧 flipN2; "
                                      "左侧这台改为前后都有翻转夹子抓的形态: 同一旋转轴上装前(+X, 夹持中心 x=211)/后(−X, 夹持中心 x=−29)两副长叉夹爪, 电机本体下沉让出后叉通道; "
                                      "右侧 (−Y) 保留 1 台翻转电机 flipS (x=91, y=-489) 与右侧吸盘治具 (x=80, y=-290); 叉轴均高 200mm, yaw0, 叉指沿 X; "
                                      "左侧原单/4吸盘治具已移除; 左臂默认 4 吸盘 ee4 (同 /space/ee4, 4×VAS-15 间距35); 后续左右两侧各放一套三工位集成切换治具 (左治具替换 L_tab0, 与右侧 R_tab0 治具关于 y=250 对称)")
        pay["flip_motors"]["units"] = [_uN, _uS]
        # 删除黄色桌子上全部 4 只方盘 (外侧 R_tab0/L_tab0 + 内侧 R_tab1/L_tab1) 及其模块;
        # 外侧原位放三工位集成切换治具, 关于台面中心 y=250 左右对称:
        #   右侧中心 (415,-297.5) rot90, bays S y=-433.5 / Q -297.5 / T -161.5
        #   左侧中心 (415, 797.5) rot90+镜像, bays S y=+933.5 / Q +797.5 / T +661.5
        # 黄桌不再有方盘: 源方盘只保留灰桌中间两盘 GR_tab0(y=50)/GR_tab1(y=450), 环后相机视野内
        _DEL_XY = [(415.0, -297.5), (415.0, 797.5), (645.0, -297.5), (645.0, 797.5)]
        def _is_del_xy(x, y):
            return any(abs(float(x) - dx) < 1.0 and abs(float(y) - dy) < 1.0 for dx, dy in _DEL_XY)
        pay["pan"]["stack_pos"] = [s0 for s0 in pay["pan"]["stack_pos"]
                                   if not _is_del_xy(s0["xyz"][0], s0["xyz"][1])]
        def _mod_on_del_pan(m0):
            p0 = m0.get("pan_xyz") or m0.get("pan") or [1e9, 1e9]
            return _is_del_xy(p0[0], p0[1])
        pay["pan"]["mods"] = [m0 for m0 in pay["pan"]["mods"] if not _mod_on_del_pan(m0)]
        pay["pan"]["pos_mm"] = [q0 for q0 in pay["pan"]["pos_mm"]
                                if not _is_del_xy(q0[0], q0[1])]
        _ng = sum(1 for m0 in pay["pan"]["mods"] if m0.get("ring") == "green")
        _nr = sum(1 for m0 in pay["pan"]["mods"] if m0.get("ring") == "red")
        _ny = sum(1 for m0 in pay["pan"]["mods"] if m0.get("ring") == "yellow")
        pay["pan"]["stack_note"] = ("Marvin 布局: 已删除黄色桌子左右手臂外侧方盘 R_tab0 (415,-297.5) 与 L_tab0 (415,797.5) 及其 8 个模块; "
                                    "两处原位各放一套三工位集成切换治具 (S单吸盘/Q4吸盘/T薄片夹爪, 底板180×460 rot90): "
                                    "右治具中心 (415,-297.5), 占 x[325,505]×y[-527.5,-67.5], bays S=-433.5/Q=-297.5/T=-161.5; "
                                    "左治具中心 (415,797.5) 关于 y=250 镜像, 占 x[325,505]×y[567.5,1027.5], bays S=+933.5/Q=+797.5/T=+661.5; "
                                    "黄桌 0 盘 (原 R_tab1 / L_tab1 已删, 只剩 tray 料盘) + 灰桌中间 2 盘 (GR_tab0 / GR_tab1) + 架子车 64 盘 = %d 只方盘, 共 %d 个模块 (绿 %d / 红 %d / 黄 %d)"
                                    % (len(pay["pan"]["stack_pos"]), len(pay["pan"]["mods"]), _ng, _nr, _ny))
        pay["tool_changer"] = {
            "side": "R", "center_mm": [415.0, -297.5, 0.0], "rot_deg": 90.0,
            "size_mm": [180.0, 460.0, 12.0], "bays": {"S": [415.0, -433.5], "Q": [415.0, -297.5], "T": [415.0, -161.5]},
            "note": "三工位集成切换治具 (右侧): 底板180×460×10 + 面板160×440×2, 工位 S 单吸盘 (y=-433.5) / Q 4吸盘 (y=-297.5) / T 薄片夹爪 (y=-161.5) 沿 Y 间距136; 长边沿 Y 旋转90°, 中心 (415,-297.5), 占 x[325,505]×y[-527.5,-67.5]; 替换原 R_tab0 方盘"
        }
        pay["tool_changer_L"] = {
            "side": "L", "center_mm": [415.0, 797.5, 0.0], "rot_deg": 90.0, "mirror": True,
            "size_mm": [180.0, 460.0, 12.0], "bays": {"S": [415.0, 933.5], "Q": [415.0, 797.5], "T": [415.0, 661.5]},
            "note": "三工位集成切换治具 (左侧, 与右侧关于 y=250 对称): 底板180×460×10 + 面板160×440×2, 工位 S 单吸盘 (y=933.5) / Q 4吸盘 (y=797.5) / T 薄片夹爪 (y=661.5) 沿 Y 间距136; 长边沿 Y 旋转90°并 Y 向镜像, 中心 (415,797.5), 占 x[325,505]×y[567.5,1027.5], 锁止气缸移至 -Y 端 (y=587.5); 替换原 L_tab0 方盘"
        }
    return pay


# 节拍参数 —— 单一真源 (页面播放 / plan.json / Excel 导出 全部读这里)
#   场景动作步长常量（仅用于仿真动作时长；UPH 口径以 scene_marvin_900 教师实跑数据为准）
#   mod : 移动 350mm/s (395mm 平均平移), 每步固定 5.54s = 夹爪开合 + 视觉对位 + 安全确认
#   pan : 换盘 800mm/s 大行程, 固定 1.44s (方盘为示教位, 免视觉)
#   tray: 加/拆托盘 500mm/s, 固定 1.5s
GAP_PAN = 2.0      # 方盘里模块之间的缝 (mm): 视觉上 12 个绿拉环分开, 不糊成一条
SPD_MM_S = {"mod": 350.0, "pan": 800.0, "tray": 500.0}
FIX_S = {"mod": 5.54, "pan": 1.44, "tray": 1.5}
# 换盘/托盘按「标准动作时间」计 (与几何无关, 保证上料/下料严格等长):
#   换盘 2.72s × 30 次/段, 加拆托盘 2.07s × 6 次/段
MOD_T_S = 7.6595   # 仿真单件动作步长（不是对外 UPH 口径；UPH 以 900 实跑为准）
PAN_T_S = 2.72
TRAY_T_S = 2.07
# 三段标准时间（仿真动作参数；不用于对外 UPH 计算）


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
    # 注意: 上料源只允许桌面方盘 (table / table_gray)。历史上这里会追加三层架顶的满盘补足 30 件，
    # 导致 plan.json 引用架顶模块；页面加载时 plan 预览把它们从方盘上摘下来，后续一换盘就像
    # "光模块从两侧架子车飞出来"。架子车只用于 ③ 换盘，不作为上料源 (灰桌才是上料源)。
    pans = [{"pos": [q[0], q[1], q[2]], "src": "table", "idx": i, "id": "%s_tab%d" % (side, i)}
            for i, q in enumerate(up_pos)]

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
        # 件坐在料盘盘面之上: 盘心 + 盘厚/2 + 半模块高。
        # 旧式 (T-mH)/2 = 0 把 10mm 高的件整个埋进 10mm 厚底板里 ⇒ 摆完在画面上一件都看不见
        return [round(txyz[0] - spanX_t / 2 + ts["mX"] / 2 + i * (ts["mX"] + ts["gap"]), 2),
                round(txyz[1] - spanY_t / 2 + ts["mY"] / 2 + j * (ts["mY"] + ts["gap"]), 2),
                round(txyz[2] + T / 2.0 - mH / 2.0, 2)]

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
        # 过顶: 抬到 max(两端)+260 再平移, 下落段垂直 —— 旧版水平段放在 to+50 上, 高度差大时斜穿旁边的盘
        ztr = max(frm[2], to[2]) + 260.0
        return [{"n": "approach", "xyz": [frm[0], frm[1], frm[2] + PAN_UP], "grip": 0},
                {"n": "pick",     "xyz": list(frm),                          "grip": 0},
                {"n": "lift",     "xyz": [frm[0], frm[1], frm[2] + PAN_UP],  "grip": 1},
                {"n": "up",       "xyz": [frm[0], frm[1], ztr],              "grip": 1},
                {"n": "over",     "xyz": [to[0], to[1], ztr],                "grip": 1},
                {"n": "down",     "xyz": [to[0], to[1], to[2] + PAN_UP],     "grip": 1},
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
        tv = trays[k]
        # 拆/加 tray 都是「先到层位 → 提到层位上方 150」: 加是 hi→lo, 拆是 lo→hi
        # (2026-12-12: 拆盘原写 off=-150 ⇒ hi 落在台面以下 145mm, 整条臂要钻到桌子底下, 是症状真因)
        hi = [tv[0], tv[1], tv[2] + 150.0]; lo = [tv[0], tv[1], tv[2]]
        if add:                                    # 从上方降到层位, 再抬回高处
            return [{"n": "approach", "xyz": hi, "grip": 0},
                    {"n": "place", "xyz": lo, "grip": 1},
                    {"n": "retreat", "xyz": hi, "grip": 0}], hi, lo
        # 拆: 也必须"从上方下去抓"—— 旧版 approach 直接写在层位 lo, 前臂贴着台面(净空负)才算违规
        return [{"n": "approach", "xyz": hi, "grip": 0},
                {"n": "pick", "xyz": lo, "grip": 1},
                {"n": "lift", "xyz": hi, "grip": 1}], lo, hi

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


def _corridor_solve(wps, C, Hh, ids, env_mm=20.0, step_mm=2.0):
    """场景页安全通道求解 → 统一走 /space/manifold 流形服务实现 (space_manifold_service.solve_corridor)。"""
    import space_manifold_service as _MF
    return _MF.solve_corridor(wps, C, Hh, ids, env_mm=env_mm, step_mm=step_mm)

def corridor_payload(side="R", i=0, env_mm=20.0, step_mm=2.0):
    """安全通道 (只跑模块转运步): 全场一套维度, 432 模块=斥力盒, 目标=吸引子。"""
    import numpy as np
    d = scene_payload()
    if not d.get("ok"):
        return {"ok": False, "err": d.get("err")}
    plan = _side_plan(d, side if side in ("R", "L") else "R")
    if not plan.get("ok"):
        return {"ok": False, "err": "plan 失败"}
    tr = [x for x in plan["steps"] if x.get("kind") == "mod"]
    if not tr:
        return {"ok": False, "err": "该侧没有模块转运步骤"}
    st = tr[int(i) % len(tr)]
    md, allm = d["module"], d["pan"]["mods"]
    h = np.array([md["L"] / 2.0, md["W"] / 2.0, md["H"] / 2.0], float)
    obs = [m for m in allm if m.get("id") != st.get("mod_id")]
    C = np.asarray([m["xyz"] for m in obs], float)
    Hh = np.tile(h, (len(C), 1))
    r = _corridor_solve(st["wps"], C, Hh, [m["id"] for m in obs], env_mm, step_mm)
    # 货物轨迹 (模块自己走的 pick→place 段, 障碍按模块半尺寸膨胀)
    rc = _corridor_solve(st["wps"][1:5], C, Hh + h[None, :], [m["id"] for m in obs], env_mm, step_mm)
    cargo = {"path": rc["path"], "metrics": rc["metrics"],
             "pick": st["wps"][1]["xyz"], "place": st["wps"][4]["xyz"],
             "module": st.get("mod_id"), "slot": (st.get("slot") or {}).get("id"),
             "size": [md["L"], md["W"], md["H"]]}
    return {"ok": True, "unit": "mm", "mode": "mod", "side": side,
            "engine": "space_manifold_service.solve_corridor",
            "engine_service": "/space/manifold",
            "idx": int(i), "step_index": st.get("i"), "n_transfers": len(tr),
            "transfer": {"mod_id": st.get("mod_id"), "slot": (st.get("slot") or {})},
            "step": {"kind": "mod", "what": "模块 %s → 槽 %s" % (st.get("mod_id"),
                     (st.get("slot") or {}).get("id")), "t_s": st.get("t_s")},
            "field": {"attractors": len(allm), "obstacles_used": len(r["view"]), "env_mm": env_mm,
                      "rate_cap_mm_per_tick": step_mm,
                      "formula": "U(p)=k_g·|p−goal|² + Σ k_r·((env−d)⁺/env)² ; 每拍 |Δp| ≤ %.1fmm" % step_mm,
                      "note": "全场只有一套维度; 换目标=换吸引子, 模块数只增加斥力盒, 不增加维数"},
            "path": r["path"], "path_d": r.get("path_d"), "path_s": r.get("path_s"),
            "path_k": r.get("path_k"), "path_n": r["path_n"], "metrics": r["metrics"],
            "near_obstacles": r["near"], "view_obstacles": r["view"], "wps": st["wps"],
            "cargo": cargo}


def corridor_points_payload(side="R", frm=None, to=None, env_mm=20.0, step_mm=2.0, skip_id=None):
    """按"起点→终点"两个坐标出一条搬运轨迹 (动作清单里点哪一行就用哪一行的坐标)。

    先在该侧计划里找 pick 点匹配 (<=5mm) 的 mod 步 —— 命中就直接复用那一步,
    障碍集合/包络解算口径完全一致; 找不到 (例如清单来自另一版计划) 才走兜底:
    全部模块做斥力盒, 排除离起点最近的那一个 (=被搬的件)。
    """
    d = scene_payload()
    pl = _side_plan(d, side)
    if not frm or not to:
        return {"ok": False, "err": "缺少 from/to"}
    f = [float(v) for v in frm]
    t = [float(v) for v in to]
    if pl.get("ok"):
        for k, st in enumerate(pl["steps"]):
            if st.get("kind") != "mod":
                continue
            wl = st.get("wps") or [{}, {}]
            p1 = (wl[1] if len(wl) > 1 else {}).get("xyz") or []
            p4 = (wl[4] if len(wl) > 4 else {}).get("xyz") or []
            d_pick = (sum((p1[j] - f[j]) ** 2 for j in range(3)) ** 0.5) if len(p1) == 3 else 1e9
            d_place = (sum((p4[j] - t[j]) ** 2 for j in range(3)) ** 0.5) if len(p4) == 3 else 1e9
            # 起终点都要对上才算同一步: 只对上 pick 会把轨迹画到另一条槽位去
            if d_pick <= 5.0 and d_place <= 8.0:
                out = corridor_step_payload(side, k, env_mm, step_mm)
                out["matched"] = {"by": "plan_pick_xyz", "step": k}
                return out
    # 兜底: 现搭 6 个航点 + 全模块斥力盒
    import numpy as _np
    up = float(pl.get("up_mm") or 50.0) if pl.get("ok") else 50.0
    wps = [{"n": "approach", "xyz": [f[0], f[1], f[2] + up], "grip": 0},
           {"n": "pick", "xyz": f, "grip": 0},
           {"n": "lift", "xyz": [f[0], f[1], f[2] + up], "grip": 1},
           {"n": "over", "xyz": [t[0], t[1], t[2] + up], "grip": 1},
           {"n": "place", "xyz": t, "grip": 1},
           {"n": "retreat", "xyz": [t[0], t[1], t[2] + up], "grip": 0}]
    md = d["module"]
    hmod = _np.array([md["L"] / 2.0, md["W"] / 2.0, md["H"] / 2.0], float)
    mods = (d.get("pan") or {}).get("mods") or []
    if skip_id:
        mods = [m for m in mods if m.get("id") != skip_id]
    C, Hh, ids = [], [], []
    if mods:
        best = min(mods, key=lambda m: sum((m["xyz"][j] - f[j]) ** 2 for j in range(3)))
        for m in mods:
            if m is best:
                continue
            C.append(m["xyz"]); Hh.append(hmod); ids.append(m["id"])
    C = _np.asarray(C, float) if C else _np.zeros((0, 3))
    Hh = _np.asarray(Hh, float) if len(Hh) else _np.zeros((0, 3))
    r = _corridor_solve(wps, C, Hh, ids, env_mm, step_mm)
    rc = _corridor_solve(wps[1:5], C, Hh + hmod[None, :], ids, env_mm, step_mm)
    return {"ok": True, "unit": "mm", "side": side, "matched": {"by": "fallback_points"},
            "engine": "space_manifold_service.solve_corridor",
            "engine_service": "/space/manifold",
            "step": {"kind": "mod", "what": "点选: %.0f,%.0f,%.0f → %.0f,%.0f,%.0f" % tuple(f + t),
                     "moving": ""},
            "field": {"attractors": len(mods), "obstacles_used": int(len(C))},
            "path": r["path"], "path_d": r.get("path_d"), "path_s": r.get("path_s"),
            "path_k": r.get("path_k"), "path_n": len(r["path"]), "metrics": r["metrics"],
            "near_obstacles": r["near"], "view_obstacles": r["view"], "wps": wps,
            "cargo": {"path": rc["path"], "path_d": rc.get("path_d"), "path_s": rc.get("path_s"),
                      "path_k": rc.get("path_k"), "metrics": rc["metrics"], "pick": f, "place": t,
                      "size": [md["L"], md["W"], md["H"]]}}


def corridor_step_payload(side="R", k=0, env_mm=20.0, step_mm=2.0):
    """安全通道 (按规划步序, 步类型不限): mod / pan / tray 都算, 障碍物按搬运对象换。

    · mod  : 搬 1 个模块 —— 障碍 = 其余 431 个模块
    · pan  : 搬 1 只方盘 —— 障碍 = 其余方盘 + 料盘 (盘里的模块是货, 不算障碍)
    · tray : 搬 1 只料盘 —— 障碍 = 其余料盘 + 方盘
    """
    import numpy as np
    d = scene_payload()
    if not d.get("ok"):
        return {"ok": False, "err": d.get("err")}
    side = side if side in ("R", "L") else "R"
    plan = _side_plan(d, side)
    if not plan.get("ok"):
        return {"ok": False, "err": "plan 失败"}
    steps = plan["steps"]
    k = int(k) % len(steps)
    st = steps[k]
    kind = st.get("kind")
    md, ps, ts = d["module"], d["pan"]["spec"], d["tray"]["spec"]
    hmod = np.array([md["L"] / 2.0, md["W"] / 2.0, md["H"] / 2.0], float)
    hpan = np.array([ps["L"] / 2.0, ps["W"] / 2.0, ps["H"] / 2.0], float)
    htray = np.array([ts["Lx"] / 2.0, ts["Ly"] / 2.0, ts["T"] / 2.0], float)

    mv = (st.get("pan") or {})
    mv_id = mv.get("id")
    mv_from, mv_to = mv.get("from"), mv.get("to")

    C, Hh, ids = [], [], []

    def _add(xyz, half, oid):
        C.append([float(x) for x in xyz]); Hh.append(half.tolist()); ids.append(oid)

    if kind == "mod":
        for m in d["pan"]["mods"]:
            if m.get("id") == st.get("mod_id"):
                continue
            _add(m["xyz"], hmod, m["id"])
    else:
        # 方盘位置 (桌面 + 架子车), 料盘位置 (桌面栈 + 两侧车)
        pans = [{"xyz": q, "id": "tab%d" % i} for i, q in enumerate(d["pan"]["pos_mm"])]
        for sd in ("R", "L"):
            for rp in (d.get("racks", {}).get(sd, {}) or {}).get("pans", []):
                pans.append({"xyz": rp["xyz"], "id": rp["id"]})
        trays = []
        for tx in d["tray"]["pos_mm"]:
            trays.append({"xyz": tx, "id": "tray@%.0f,%.0f" % (tx[0], tx[1])})
        for sk in (d["tray"].get("stacks") or []):
            for i, q in enumerate(sk.get("xyz") or []):
                trays.append({"xyz": q, "id": (sk.get("ids") or [None] * 99)[i] or "stack%d_%d" % (i, i)})
        def _is_moving(xyz, oid):
            """搬的那只自己不算障碍: 按 id 或按位置 (from/to 1mm 内) 双判 —— 合成 id 对不上时靠位置兜住。"""
            if mv_id and oid == mv_id:
                return True
            for ref in (mv_from, mv_to):
                if ref and abs(float(xyz[0]) - float(ref[0])) <= 1.0 and \
                        abs(float(xyz[1]) - float(ref[1])) <= 1.0 and \
                        abs(float(xyz[2]) - float(ref[2])) <= 1.0:
                    return True
            return False
        if kind == "pan":
            for q in pans:
                if _is_moving(q["xyz"], q["id"]):
                    continue
                _add(q["xyz"], hpan, q["id"])
            for q in trays:
                if _is_moving(q["xyz"], q["id"]):
                    continue
                _add(q["xyz"], htray, q["id"])
        else:                                     # tray
            for q in trays:
                if _is_moving(q["xyz"], q["id"]):
                    continue
                _add(q["xyz"], htray, q["id"])
            for q in pans:
                if _is_moving(q["xyz"], q["id"]):
                    continue
                _add(q["xyz"], hpan, q["id"])
        # 盘里的模块: 跟着盘走, 不算障碍 (只排除与搬运盘 from/to 同位的那些)
        for m in d["pan"]["mods"]:
            same = False
            for ref in (mv_from, mv_to):
                if not ref:
                    continue
                if abs(m["xyz"][0] - ref[0]) <= 160 and abs(m["xyz"][1] - ref[1]) <= 120:
                    same = True
                    break
            if same:
                continue
            _add(m["xyz"], hmod, m["id"])

    if kind == "mod" and not st.get("what"):
        st = dict(st)
        st["what"] = "模块 %s → 槽 %s" % (st.get("mod_id"), (st.get("slot") or {}).get("id"))
    C = np.asarray(C, float) if C else np.zeros((0, 3))
    Hh = np.asarray(Hh, float) if len(Hh) else np.zeros((0, 3))
    r = _corridor_solve(st["wps"], C, Hh, ids, env_mm, step_mm)

    # 🟠 货物轨迹: 模块**自己**走的那一段 (取件→抬起→过顶→放入), 不含空爪 approach/retreat。
    cargo = None
    if kind == "mod":
        cargo_wps = st["wps"][1:5]
        # 货物是有体积的: 障碍盒按"模块半尺寸"做 Minkowski 膨胀, 算出来的距离才是
        # 模块外皮 ↔ 邻件外皮 的真实间隙 (否则中心点到盒面会少算半个件宽)
        rc = _corridor_solve(cargo_wps, C, Hh + hmod[None, :], ids, env_mm, step_mm)
        cargo = {"path": rc["path"], "metrics": rc["metrics"],
                 "pick": st["wps"][1]["xyz"], "place": st["wps"][4]["xyz"],
                 "module": st.get("mod_id"), "slot": (st.get("slot") or {}).get("id"),
                 "size": [md["L"], md["W"], md["H"]]}
    return {"ok": True, "unit": "mm", "mode": kind, "side": side,
            "engine": "space_manifold_service.solve_corridor",
            "engine_service": "/space/manifold",
            "idx": k, "step_index": k + 1, "n_steps": len(steps),
            "step": {"kind": kind, "phase": st.get("phase"), "what": st.get("what"),
                     "moving": mv_id, "t_s": st.get("t_s")},
            "field": {"attractors": len(d["pan"]["mods"]), "obstacles_used": len(r["view"]),
                      "env_mm": env_mm, "rate_cap_mm_per_tick": step_mm,
                      "formula": "U(p)=k_g·|p−goal|² + Σ k_r·((env−d)⁺/env)² ; 每拍 |Δp| ≤ %.1fmm" % step_mm,
                      "note": "同一个场: 换目标=换吸引子; 障碍集合按这一步搬的对象换 (模块/方盘/料盘)"},
            "path": r["path"], "path_d": r.get("path_d"), "path_s": r.get("path_s"),
            "path_k": r.get("path_k"), "path_n": r["path_n"], "metrics": r["metrics"],
            "near_obstacles": r["near"], "view_obstacles": r["view"], "wps": st["wps"],
            "cargo": cargo}


def corridor_feed_payload(side="R", ring="red", env_mm=20.0, step_mm=2.0,
                          src=None, dst=None, skip_id=None):
    """前后运动安全通道 (当前上料/上料翻面源): 后灰桌方盘 → 前黄桌 tray 空槽。

    · 红环: 后灰桌红环方盘 → 前 tray 空槽 (直入不翻转)
    · 绿环: 后灰桌绿环方盘 → 中间翻转电机叉位 (θ0→180°) → 前 tray 空槽
    · src/dst 可由前端传入当前件真实取放点 (一次完整通道/件, 不在运动中反复重算)
    几何全部从 scene_payload() 真源取; 求解仍走 space_manifold_service.solve_corridor()。
    """
    import numpy as np
    from math import cos, sin, radians
    d = scene_payload(single_tray=True, marvin_robot=True)
    if not d.get("ok"):
        return {"ok": False, "err": d.get("err")}
    side = side if side in ("R", "L") else "R"
    ring = "green" if str(ring or "").lower().startswith("g") else "red"
    md = d["module"]
    mH = float(md["H"])
    mods = d["pan"]["mods"]
    # 源盘: 从当前场景真源取后灰桌(table_gray)的源盘位; R 用低 y 盘, L 用高 y 盘
    gray_pans = [x for x in (d["pan"].get("stack_pos") or [])
                 if x.get("on") == "table_gray" and x.get("ring") == ring and x.get("xyz")]
    _has_src = src is not None and len(src) == 3
    if not gray_pans and not _has_src:
        return {"ok": False, "err": "后灰桌没有 %s 拉环源盘" % ("绿" if ring == "green" else "红")}
    if gray_pans:
        gray_pans.sort(key=lambda x: float(x["xyz"][1]))
        src_pan = gray_pans[0] if side == "R" else gray_pans[-1]
        pan_xyz = [float(v) for v in src_pan["xyz"]]
        cand = [m for m in mods if m.get("ring") == ring and m.get("pan_xyz")
                and abs(float(m["pan_xyz"][0]) - pan_xyz[0]) < 1.5
                and abs(float(m["pan_xyz"][1]) - pan_xyz[1]) < 1.5]
    else:
        src_pan = None; pan_xyz = None; cand = []
    srcm = None
    if src is not None and len(src) == 3:
        src = [round(float(v), 2) for v in src]
        if skip_id:
            srcm = {"id": skip_id, "xyz": src}
        else:
            srcm = max(cand, key=lambda m: 0) if cand else {"id": "", "xyz": src}
            srcm = {"id": srcm.get("id"), "xyz": src}
    else:
        if not cand:
            return {"ok": False, "err": "后灰桌 %s 拉环方盘没有可取的件" % ("绿" if ring == "green" else "红")}
        cand.sort(key=lambda m: m.get("k", 0))
        srcm = cand[0]
        src = [round(float(v), 2) for v in srcm["xyz"]]
    # 前黄桌 tray 空槽 (与场景页 _redSrcSlots/_flipSrcSlots 同一排序: R 低 y, L 高 y; x≤700)
    ts = d["tray"]["spec"]
    stks = d["tray"].get("stacks") or []
    stk = next((x for x in stks if x.get("side") == side), None) or (stks[0] if stks else None)
    if not stk:
        return {"ok": False, "err": "前 tray 没有可用料盘"}
    txyz = stk["xyz"][0]
    tray_id = (stk.get("ids") or ["?"])[0]
    spanX = ts["nX"] * ts["mX"] + (ts["nX"] - 1) * ts["gap"]
    spanY = ts["nY"] * ts["mY"] + (ts["nY"] - 1) * ts["gap"]
    if dst is not None and len(dst) == 3:
        target = [round(float(v), 2) for v in dst]
        slot = {"rc": None, "xyz": target}
    else:
        slots = []
        for i in range(ts["nX"]):
            for j in range(ts["nY"]):
                x = txyz[0] - spanX / 2 + ts["mX"] / 2 + i * (ts["mX"] + ts["gap"])
                y = txyz[1] - spanY / 2 + ts["mY"] / 2 + j * (ts["mY"] + ts["gap"])
                z = txyz[2] + ts["T"] / 2.0 - mH / 2.0
                if x > 700.0:
                    continue
                slots.append({"rc": [i, j], "xyz": [round(x, 2), round(y, 2), round(z, 2)]})
        if not slots:
            return {"ok": False, "err": "前 tray 没有可用空槽"}
        slots.sort(key=(lambda s: (s["xyz"][1], s["xyz"][0])) if side == "R"
                   else (lambda s: (-s["xyz"][1], -s["xyz"][0])))
        slot = slots[0]
        target = slot["xyz"]
    UP = 50.0
    h = np.array([md["L"] / 2.0, md["W"] / 2.0, md["H"] / 2.0], float)
    obs = [m for m in mods if m.get("id") != srcm.get("id")]
    C = np.asarray([m["xyz"] for m in obs], float)
    Hh = np.tile(h, (len(C), 1))
    ids = [m["id"] for m in obs]

    def wp(n, p):
        return {"n": n, "xyz": [round(float(v), 2) for v in p]}

    unit = None
    if ring == "green":
        uid = "flipS" if side == "R" else "flipN"
        unit = next((u for u in d["flip_motors"]["units"] if u.get("id") == uid), None)
    if ring == "green" and unit:
        ax = unit["fork_axis"]
        cxm = float((unit.get("clearance") or {}).get("clamp_x", 120.0))
        yaw = radians(float(unit.get("yaw_deg", 0.0)))
        clamp = [ax[0] + cxm * cos(yaw), ax[1] + cxm * sin(yaw), ax[2]]
        wps = [
            wp("approach", [src[0], src[1], src[2] + UP]),
            wp("pick", src),
            wp("lift", [src[0], src[1], src[2] + UP]),
            wp("over_flip", clamp),
            wp("flip", clamp),
            wp("over_tray", [target[0], target[1], target[2] + UP]),
            wp("place", target),
            wp("retreat", [target[0], target[1], target[2] + UP]),
        ]
        cargo_wps = [wps[1], wps[2], wps[3], wps[4], wps[5], wps[6]]
        what = "后灰桌 绿色拉环方盘 → 翻转电机(%s θ0→180°) → 前 tray 空槽" % unit.get("id", "")
        mode = "feed_green"
        flip = {"unit": unit.get("id"), "clamp_center": [round(float(v), 2) for v in clamp],
                "theta": [0, 180]}
    else:
        wps = [
            wp("approach", [src[0], src[1], src[2] + UP]),
            wp("pick", src),
            wp("lift", [src[0], src[1], src[2] + UP]),
            wp("over", [target[0], target[1], target[2] + UP]),
            wp("place", target),
            wp("retreat", [target[0], target[1], target[2] + UP]),
        ]
        cargo_wps = wps[1:5]
        what = "后灰桌 红色拉环方盘 → 前 tray 空槽 (直入不翻转)"
        mode = "feed_red"
        flip = None
    r = _corridor_solve(wps, C, Hh, ids, env_mm, step_mm)
    rc = _corridor_solve(cargo_wps, C, Hh + h[None, :], ids, env_mm, step_mm)
    cargo = {"path": rc["path"], "metrics": rc["metrics"],
             "pick": src, "place": target, "module": srcm.get("id"), "slot": tray_id,
             "size": [md["L"], md["W"], md["H"]]}
    return {"ok": True, "unit": "mm", "mode": mode, "side": side, "ring": ring,
            "engine": "space_manifold_service.solve_corridor",
            "engine_service": "/space/manifold",
            "idx": 0, "step_index": None, "n_transfers": len(cand),
            "transfer": {"mod_id": srcm.get("id"), "slot": {"id": tray_id, "rc": slot["rc"],
                                                              "xyz": target}},
            "source": src, "target": target, "goal": target, "flip": flip,
            "step": {"kind": "mod", "phase": "load", "what": what,
                     "moving": srcm.get("id"), "ring": ring,
                     "t_s": round(r["metrics"]["length_mm"] / 350.0 + 1.5, 2)},
            "field": {"attractors": len(mods), "obstacles_used": len(r["view"]),
                      "env_mm": env_mm, "rate_cap_mm_per_tick": step_mm,
                      "formula": "U(p)=k_g·|p−goal|² + Σ k_r·((env−d)⁺/env)² ; 每拍 |Δp| ≤ %.1fmm" % step_mm,
                      "note": "前后运动: 后灰桌=源, 前 tray 空槽=吸引子/引力坑; 障碍=全场模块斥力盒"},
            "path": r["path"], "path_d": r.get("path_d"), "path_s": r.get("path_s"),
            "path_k": r.get("path_k"), "path_n": r["path_n"], "metrics": r["metrics"],
            "near_obstacles": r["near"], "view_obstacles": r["view"], "wps": wps,
            "cargo": cargo}


SCENE_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>space/tray/scene · 工位场景 (双箱体对向 · 单 tray / 双 tray 按路由自动切换)</title>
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
 #leftDock{position:absolute;left:8px;top:8px;bottom:38px;z-index:8;width:192px;display:flex;flex-direction:column;gap:6px;overflow-y:auto;overflow-x:hidden;padding-right:2px}
 #leftDock::-webkit-scrollbar{width:5px}
 #leftDock::-webkit-scrollbar-thumb{background:#cbd5e1;border-radius:3px}
 #tgBtns{margin-left:auto;display:flex;gap:5px;align-items:center}
 .tgt{font:11px system-ui;padding:3px 8px;border:1px solid var(--ln);border-radius:5px;background:#fff;color:#334155;cursor:pointer;white-space:nowrap}
 .tgt:hover{background:#eef6f8;border-color:#b9d8de}
 .tgt.hid{background:#e0f2fe;border-color:#7dd3fc;color:#0369a1}
 html.hideLeft #leftDock{display:none!important}
 html.hideLeft #stat{left:8px!important}
 html.hideLeft #seq{left:8px!important}
 html.hideLeft #jog{left:8px!important}
 html.hideLeft #flip{left:286px!important}
 html.hideRight #taktHud,html.hideRight #wpp,html.hideRight #lossPanel,html.hideRight #card{display:none!important}
/* state 页: 只保留最左(#leftDock)和最右(#taktHud/#wpp)边侧栏 + 3D 画布, 其余 UI 全部收起 */
html.statePage #top,html.statePage #cnt,html.statePage #hint,html.statePage #stat,
html.statePage #fusionPanel,html.statePage #sceneRoleBadge,html.statePage #scenePassiveWarn{display:none!important}
html.statePage #stage{height:100vh!important}
html.statePage #taktHud{display:block!important}
html.statePage #leftDock{bottom:8px}
 .b{font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:rgba(255,255,255,.92);
    border-radius:6px;cursor:pointer;color:var(--tx)}
 #btns{display:flex;flex-direction:column;gap:3px;width:100%;flex:0 0 auto}
 #btns .b{display:block;width:100%;text-align:left;font:11px system-ui;padding:2px 7px;line-height:1.35;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 .b:hover{background:#eef6f8;border-color:#b9d8de}
 .b.on{background:#0b7f8b;color:#fff;border-color:#0b7f8b}
 #stat{position:absolute;left:208px;top:8px;z-index:6;font:12px ui-monospace,monospace;color:#0f172a;
       background:rgba(255,255,255,.92);border:1px solid var(--ln);border-radius:6px;padding:3px 9px;
       max-width:min(560px,calc(100vw - 600px));white-space:normal;overflow-wrap:anywhere;line-height:1.45}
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
 /* ── 学生学习 loss 曲线 (右上角) ── */
 #lossPanel{display:none;position:absolute;right:12px;top:12px;z-index:50;width:340px;
       background:rgba(255,255,255,.96);border:1px solid var(--ln);border-radius:8px;
       padding:8px 10px 6px;box-shadow:0 2px 12px rgba(16,24,40,.14);font:11px system-ui}
 #lossPanel.on{display:block}
 /* ── 生产节拍 HUD (右上角) ── */
 #taktHud{position:absolute;right:12px;top:12px;z-index:60;width:360px;
       background:rgba(255,255,255,.97);border:1px solid var(--ln);border-radius:9px;
       padding:7px 10px 8px;box-shadow:0 4px 16px rgba(15,23,42,.14);font:11px system-ui}
 #taktHud .th{display:flex;align-items:center;gap:6px;margin-bottom:3px}
 #taktHud .th b{font-size:12.5px;color:#0f172a}
 #taktHud #taktStage{flex:1;text-align:right;font:10.5px ui-monospace,monospace;color:#0b7f8b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 #taktHud #taktReset,#taktHud #taktPause{font:10px system-ui;padding:1px 6px;border:1px solid var(--ln);border-radius:4px;background:#fff;color:#475569;cursor:pointer}
 #taktHud #taktReset:hover,#taktHud #taktPause:hover{background:#eef6f8}
 #taktHud #taktPause.on{background:#0f766e;border-color:#0f766e;color:#fff}
 #taktHud .trow{display:flex;align-items:baseline;justify-content:space-between;gap:8px;margin:2px 0;color:#334155}
 #taktHud .tval{font:bold 14px ui-monospace,monospace;color:#0b7f8b;font-variant-numeric:tabular-nums}
 #taktHud .tsub{font:10px ui-monospace,monospace;color:#64748b}
 #taktHud .tnote{font:10px system-ui;color:#64748b;margin-top:4px;border-top:1px dotted #e2e8ee;padding-top:4px;line-height:1.35}
 #taktHud .tg-h{display:flex;align-items:center;justify-content:space-between;margin-top:5px;font:10px system-ui;color:#475569}
 #taktHud #taktGantt{display:block;width:100%;height:138px;margin-top:2px;background:#f8fafc;border:1px solid #e2e8ee;border-radius:5px}
 #taktHud #uphChart{display:block;width:100%;height:90px;margin-top:2px;background:#f8fafc;border:1px solid #e2e8ee;border-radius:5px}
 #taktHud .tmods{font:10px ui-monospace,monospace;color:#475569;margin-top:3px;line-height:1.4;max-height:30px;overflow:hidden;word-break:break-word}
 body.hasTakt #lossPanel{top:402px}
 body.hasTakt #card{top:402px}
 body.hasTakt #wpp{height:230px;max-height:calc(100% - 440px)}
 #lossPanel .lh{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:1px}
 #lossPanel .lh b{font-size:12px;color:#0f172a}
 #lossPanel #lossRound{font:11px ui-monospace,monospace;color:#0b7f8b}
 #lossPanel #lossMeta{font:10.5px ui-monospace,monospace;color:#46525f;line-height:1.35;margin-top:1px;
       white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 #lossCanvas{display:block;width:100%;height:200px}
 #err{position:absolute;inset:0;display:none;align-items:center;justify-content:center;padding:40px;
      color:var(--warn);font:13px/1.7 ui-monospace,monospace;white-space:pre-wrap;background:#fff}
 /* 动作序列面板 (左侧): 顶视扫描 + 每件 pickup→place 的逐条动作 */
 /* 动作序列三步 (上料/换盘/补盘): 屏幕左侧竖排, 按作业顺序 */
 #seqbtns{display:flex;flex-direction:column;gap:4px;width:100%;flex:0 0 auto}
 .sb{font:11.5px system-ui;padding:4px 8px;border:1px solid var(--ln);border-radius:7px;cursor:pointer;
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
 #seq{position:absolute;left:208px;top:52px;z-index:6;width:352px;max-height:calc(100% - 100px);overflow:auto;
      background:rgba(255,255,255,.96);border:1px solid var(--ln);border-radius:8px;padding:8px 10px;
      font-size:11.5px;box-shadow:0 2px 10px rgba(16,24,40,.10);display:none!important}
 #seq h4{margin:0 0 6px;font-size:12px;font-weight:600;color:#0f172a}
 #seq ol{margin:0;padding-left:0;list-style:none}
 #seq li{margin:1px 0;color:#46525f;line-height:1.45}
 #seq li.cur{background:#e6f6f8;color:#0b7f8b;font-weight:600;border-radius:4px;box-shadow:0 0 0 2px #e6f6f8}
 #seq li.done{color:#93a0ad}
 #seq .ph{color:#b4530a;font-weight:600}
 /* 关节 J1–J6 点动面板 */
 #jog{position:absolute;left:208px;bottom:42px;z-index:8;width:262px;display:none;
      background:rgba(255,255,255,.96);border:1px solid var(--ln);border-radius:8px;padding:8px 10px;
      font:12px ui-monospace,monospace;box-shadow:0 2px 10px rgba(16,24,40,.14)}
 #jog.on{display:block}
 #jog .jh{display:flex;align-items:center;justify-content:space-between;margin-bottom:4px}
 #jog .jh b{font:12px system-ui;color:#0f172a}
 #jog .jh span{font:11px system-ui;color:#b4530a;font-weight:600}
 #jog .jrow{display:flex;align-items:center;gap:6px;margin:3px 0}
 #jog .jb{font:11px system-ui;padding:3px 7px;border:1px solid var(--ln);border-radius:5px;
          background:#fff;cursor:pointer;color:var(--tx);min-width:24px;text-align:center;user-select:none}
 #jog .jb:hover{background:#eef6f8;border-color:#b9d8de}
 #jog .jb.on{background:#b4530a;border-color:#b4530a;color:#fff}
 #jog .jn{width:24px;color:var(--dim);font:11px ui-monospace,monospace}
 #jog .jv{flex:1;text-align:right;font:11.5px ui-monospace,monospace;font-variant-numeric:tabular-nums;color:#0f172a}
 #jog .jstep .jb{flex:1}
 #jog .jfoot{margin-top:5px;border-top:1px dotted #e2e8ee;padding-top:5px}
 #jog .jtcp{flex:1;font:11px ui-monospace,monospace;color:#46525f;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 #jog .jnote{font:10.5px system-ui;color:var(--dim);margin-top:4px}
 /* 翻转电机 (长叉夹爪) 演示面板 */
 #flip{position:absolute;left:482px;bottom:42px;z-index:8;width:250px;display:none;
       background:rgba(255,255,255,.96);border:1px solid var(--ln);border-radius:8px;padding:8px 10px;
       font:12px ui-monospace,monospace;box-shadow:0 2px 10px rgba(16,24,40,.14)}
 #flip.on{display:block}
 #flip .jh{display:flex;align-items:center;justify-content:space-between;margin-bottom:4px}
 #flip .jh b{font:12px system-ui;color:#0f172a}
 #flip .jh span{font:11px system-ui;color:#6d28d9;font-weight:600}
 #flip .jrow{display:flex;align-items:center;gap:6px;margin:3px 0}
 #flip .jb{font:11px system-ui;padding:3px 7px;border:1px solid var(--ln);border-radius:5px;
           background:#fff;cursor:pointer;color:var(--tx);min-width:24px;text-align:center}
 #flip .jb:hover{background:#f3f0ff;border-color:#c4b5fd}
 #flip .jb:disabled{opacity:.5;cursor:default}
 #flip .jnote{font:10.5px system-ui;color:var(--dim);margin-top:4px;line-height:1.45}
 /* ── 轨迹航点面板 (3D 航点渲染) ── */
 #wpp{display:none;position:absolute;right:12px;bottom:26px;z-index:9;width:420px;height:430px;max-height:calc(100% - 96px);overflow:auto;box-sizing:border-box;
      background:rgba(255,255,255,.97);border:1px solid var(--ln);border-radius:10px;padding:7px 9px;
      box-shadow:0 8px 24px rgba(15,23,42,.12);font:12px system-ui}
 #wpp.on{display:block}
 #wpp .wh{display:flex;align-items:center;gap:6px;margin-bottom:5px}
 #wpp .wh b{font:12.5px system-ui;color:#0f172a}
 #wpp #wpStepTag{flex:1;text-align:right;font:11px ui-monospace,monospace;color:#0b7f8b}
 #wpp .wb{font:11px system-ui;padding:3px 7px;border:1px solid var(--ln);border-radius:5px;background:#fff;cursor:pointer;color:var(--tx);white-space:nowrap}
 #wpp .wb:hover{background:#eef6f8;border-color:#b9d8de}
 #wpp .wb.on{background:#0b7f8b;border-color:#0b7f8b;color:#fff}
 #wpp .wrow{display:flex;align-items:center;gap:5px;margin:4px 0}
 #wpp select{flex:1;min-width:0;font:11px system-ui;padding:4px 5px;border:1px solid var(--ln);border-radius:5px;background:#fff;color:var(--tx)}
 #wpp .wtitle{font:11px system-ui;color:#334155;margin:2px 0 3px;line-height:1.35}
 #wpp .wnow{font:10.5px ui-monospace,monospace;color:#0b7f8b;background:#e6f6f8;border:1px solid #b7dfe4;
            border-radius:6px;padding:2px 6px;margin:2px 0 3px;line-height:1.4;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 #wpp .witem{display:flex;align-items:flex-start;gap:6px;padding:2px 6px;border:1px solid #e7edf2;border-radius:6px;margin:1.5px 0;cursor:pointer}
 #wpp .witem:hover{background:#f1f8fa;border-color:#b9d8de}
 #wpp .witem.on{background:#e6f6f8;border-color:#7fc4cd;box-shadow:0 0 0 1px #a5d8df inset}
 #wpp .witem.active{background:#dff5f2;border-color:#0b7f8b;box-shadow:0 0 0 1px #0b7f8b inset}
 #wpp .witem.active .wn{color:#0b7f8b}
 #wpp .witem.active .wn::before{content:'▶ ';font-size:9px;color:#0b7f8b}
 #wpp .wd{width:9px;height:9px;border-radius:50%;margin-top:3px;flex:0 0 9px}
 #wpp .wn{font:bold 11px system-ui;color:#0f172a;min-width:72px;white-space:nowrap}
 #wpp .wmeta{flex:1;min-width:0;font:9.8px ui-monospace,monospace;color:#46525f;line-height:1.35;word-break:break-all}
 #wpp .wmeta .wxyz{color:#0f172a}
 #wpp .wmeta .wrpy{color:#0b7f8b}
 #wpp .wg{font:10px ui-monospace,monospace;padding:1px 4px;border-radius:4px;background:#eef2f6;color:#5b6673;white-space:nowrap}
 #wpp .wg.on{background:#dcfce7;color:#15803d}
 #wpp .wfoot{display:flex;align-items:center;gap:6px;margin-top:4px;padding-top:4px;border-top:1px dotted #e2e8ee;flex-wrap:nowrap}
 #wpp .wfoot label{font:10px system-ui;color:#5b6673;display:flex;align-items:center;gap:2px;cursor:pointer;white-space:nowrap}
 #wpp .wfoot .hint{font:9.5px system-ui;color:#94a3b8;flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 #bWps.on{background:#0b7f8b!important;border-color:#0b7f8b!important;color:#fff!important}
 /* ?hmi=1: 只留画布, 供 HMI 内嵌 (工具栏/清单/状态条全部收起) */
 body.embed #top,body.embed #leftDock,body.embed #btns,body.embed #stat,body.embed #card,body.embed #hint,
 body.embed #seqbtns,body.embed #seqList,body.embed #seqhdr,body.embed #jog,body.embed #flip,body.embed #wpp,
 body.embed #lossPanel,body.embed #taktHud{display:none!important}
 body.embed #stage{position:fixed;inset:0;height:auto!important;width:auto!important}
 body.embed{background:#070b10}
/* 场景录制回放浮层 */
#recOverlay{display:none;position:fixed;inset:0;z-index:9999;background:rgba(2,6,23,.82);
  align-items:center;justify-content:center;padding:20px;box-sizing:border-box}
#recBox{background:#0f172a;border:1px solid #334155;border-radius:10px;max-width:min(1180px,94vw);
  max-height:92vh;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 18px 60px rgba(0,0,0,.6)}
#recHdr,#recFt{display:flex;align-items:center;gap:10px;padding:8px 12px;background:#111c2e;color:#dbeafe;font:13px system-ui}
#recHdr b{font-size:13px}#recInfo{flex:1;color:#93c5fd;font:12px ui-monospace,monospace}
#recBox video{display:block;width:100%;max-height:calc(92vh - 110px);background:#000}
#recFt{justify-content:space-between}#recFt span{color:#94a3b8;font:11.5px system-ui}
.tcpPip{display:none;position:fixed;right:12px;z-index:80;width:330px;background:#08111f;
  border:1px solid #0ea5e9;border-radius:10px;overflow:hidden;box-shadow:0 8px 28px rgba(0,0,0,.45);font:12px/1.3 ui-monospace,monospace}
.tcpPip .ph{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:5px 8px;
  background:#0c4a6e;color:#e0f2fe;white-space:nowrap;overflow:hidden}
.tcpPip .ph span{overflow:hidden;text-overflow:ellipsis;flex:1}
.tcpPip .ph button{background:transparent;border:0;color:#bae6fd;font:bold 13px/1 ui-monospace,monospace;cursor:pointer;padding:2px 4px}
.tcpPip .pb{display:block;line-height:0;background:#05080c}
.tcpPip canvas{display:block;width:330px;height:198px}
</style>
<script>
/* 左右侧栏隐藏: 在 head 里同步读 localStorage 并挂到 html 上, 首帧前就收起, 不闪、不占位 */
(function(){
  var h=document.documentElement;
  try{
    if(localStorage.getItem('zmax_scene_hide_left')==='1') h.classList.add('hideLeft');
    if(localStorage.getItem('zmax_scene_hide_right')==='1') h.classList.add('hideRight');
    if(/_state\/?$/.test(location.pathname)){ h.classList.add('statePage'); h.classList.remove('hideLeft','hideRight'); }
  }catch(e){}
  window.__tgSync=function(){
    var hl=h.classList.contains('hideLeft'), hr=h.classList.contains('hideRight');
    var L=document.getElementById('tgLeft'), R=document.getElementById('tgRight');
    if(L){ L.textContent=hl?'▶ 显示左栏':'◀ 隐藏左栏'; L.classList.toggle('hid',hl); }
    if(R){ R.textContent=hr?'显示右栏 ◀':'隐藏右栏 ▶'; R.classList.toggle('hid',hr); }
  };
  window.__tgToggle=function(side){
    var cls=side==='left'?'hideLeft':'hideRight';
    h.classList.toggle(cls);
    try{ localStorage.setItem(side==='left'?'zmax_scene_hide_left':'zmax_scene_hide_right', h.classList.contains(cls)?'1':'0'); }catch(e){}
    window.__tgSync();
    try{ window.dispatchEvent(new Event('resize')); }catch(e){}
  };
  document.addEventListener('DOMContentLoaded', window.__tgSync);
})();
</script></head><body>
<div id="top">
  <h1>space/tray/scene · 工位场景 (双箱体对向)</h1>
  <span id="bld">v85 · 换盘按实时垛层(架顶矮一层·中层高一层) · 七步</span>
  <span id="stale">—</span>
  <span id="meta">加载中…</span>
  <span id="tgBtns">
    <button class="tgt" id="tgLeft" onclick="__tgToggle('left')" title="隐藏/显示左侧按钮栏 (自动记住)">◀ 隐藏左栏</button>
    <button class="tgt" id="tgRight" onclick="__tgToggle('right')" title="隐藏/显示右侧生产节拍/轨迹航点栏 (自动记住)">隐藏右栏 ▶</button>
  </span>
</div>
<div id="stage">
  <div id="leftDock">
  <div id="seqbtns">
    <button class="sb vs" id="bVis" title="视觉引导: 顶视相机扫描桌面, 定位方盘/料盘/光模块位姿并编号 (只读, 不动臂)"><b>1</b>视觉引导</button>
    <button class="sb" id="bTask" title="上料: 右手单吸盘逐件 + 左手 ee4 4吸盘一次4件 (后灰桌红色拉环方盘 → 前 tray 4连空槽, 自动调吸盘间距); 轨迹经物理检查"><b>2</b>上料</button>
    <button class="sb ho" id="bHo" title="换盘: 后灰桌空方盘(红/绿)飞出叠到对应三层架子车中层; 架子车顶层同色满盘飞入灰桌原盘位; 只飞入飞出, 不用机械臂/不考虑碰撞"><b>3</b>换盘</button>
  </div>
  <div id="btns">
    <button class="b" data-v="iso">轴测</button>
    <button class="b" data-v="front">主视 +X</button>
    <button class="b" data-v="side">左视 +Y</button>
    <button class="b" data-v="top">俯视 +Z</button>
    <button class="b" id="bPng">导出 PNG</button>
    <button class="b" id="bCopy">复制图片</button>
    <button class="b" id="bRec" title="一键录制（场景 + 右侧 UPH/生产节拍侧栏）; 录制中再点 ● 录制中 即停止并自动导出 MP4" style="border-color:#dc2626;color:#dc2626">● 录制</button>
    <button class="b" id="bRecPlay" title="播放刚刚录制的视频" disabled>▶ 播放</button>
    <button class="b" id="bRecStop" title="停止录制 / 关闭回放" disabled>■ 停止</button>
    <button class="b" id="bRecDl" title="导出刚刚录制的视频文件" disabled>⬇ 导出视频</button>
    <button class="b" id="bShot" title="把当前画面(含件数看板)上传到服务端 zmax_data/screenshots/, 便于远端逐像素排查" style="border-color:#8a2be2;color:#8a2be2">📤 上报画面</button>
    <button class="b" id="bXls" title="导出节拍/UPH Excel (含甘特图)" style="border-color:#2e7d32;color:#2e7d32">⬇ 导出 Excel</button>
    <button class="b" id="bState" title="7盘摆盘: 一键完整执行红4→绿2→黄1 共7盘(210件): 复位场景 → 教师工艺自动上料 → 自动换盘/换黄盘/补黄盘 → 第7盘黄盘装满停止; 不用 INTACT/SmolVLA; 运行中再点一次停止" style="border-color:#0369a1;color:#0369a1;font-weight:600">7盘摆盘</button>
    <button class="b" id="bPercep" title="打开/关闭 感知结果渲染 (YOLO 3D 检测框 + 槽位标记 + HUD); 默认关闭, 减少画面干扰" style="border-color:#64748b;color:#64748b">👁 感知渲染: 关</button>
    <button class="b" id="bTeacher" title="教师: 无限循环 ①视觉引导 → ②上料 → 刷新 → ①视觉引导 → ⑦上料翻面 → 刷新（刷新会重载场景并自动续跑）" style="border-color:#0f766e;color:#0f766e;font-weight:600">教师</button>
    <button class="b" id="bSmolvla" title="SmolVLA 学习: 页面顶视渲染 224×224 真帧(与场景轨迹同口径) → 同进程 SmolVLA (VLM 原权重 + 场景轨迹 fine-tune 的 action head/state_encoder) → action [dx,dy,dz,grip] → 朝锁存 goal_tcp 的 TCP 增量(±45mm/步) → IK → Three.js 右臂; 点击开始连续循环, 运行中再点一次停止" style="border-color:#7c3aed;color:#7c3aed">🤖 SmolVLA 学习</button>
    <button class="b" id="bIntact" title="Bishop 6Δ 影子渲染: 只读 intact_frenet 预测 (Δs·T + ΔdN·N + ΔdB·B), 绿色箭头渲染到画面; 不驱动机械臂, 不影响 7 盘摆盘; 点击开关" style="border-color:#059669;color:#34d399">🛩 Bishop 渲染: 开</button>
    <button class="b" id="bCorr" title="安全通道: 显示/不显示场景中的安全通道 (紫色=臂通道)" style="border-color:#7c3aed;color:#7c3aed">🛡 安全通道</button>
    <button class="b" id="bTcpView" title="右TCP双小窗视角: 右下角两个画中画小窗 ①后→前(大地固定: 相机在TCP世界后方斜上45°俯视TCP点, 不随通道转弯变角度) ②前→后(大地固定: 相机在TCP世界前方斜上45°俯视TCP点); 不覆盖/不改动主界面; 再点或点小窗 ✕ 关闭" style="border-color:#0ea5e9;color:#0ea5e9">🎥 右TCP视角</button>
    <button class="b" id="bWps" title="轨迹航点: 显示/不显示场景中的轨迹 (航点轨迹 + 实际运动轨迹)" style="border-color:#0b7f8b;color:#0b7f8b">🎯 轨迹航点</button>
    <button class="b" id="bPit" title="引力坑: 用 /space/manifold 流形引擎的当前目标/吸引子 (势场引力坑), 在场景中显示红色引力坑标记; 再点一次收起" style="border-color:#dc2626;color:#dc2626">◎ 引力坑</button>
    <button class="b" id="bJog" title="关节 J1–J6 点动: 选左/右臂, 每个关节独立 − / + 转动 (支持按住连点); 场景内 URDF 运动学驱动, 不是真机" style="border-color:#b4530a;color:#b4530a">🎮 关节 J1–J6</button>
    <button class="b" id="bFlip" title="翻转电机: Marvin 左侧 1 台 (y=980, 前后都有翻转夹子抓的双面夹爪) + 右侧 1 台 (y=-489); 标准场景两侧各 1 台。长叉夹爪夹住光模块绕叉轴翻转 0..180° 正反面; 桌面 4×M8 螺栓固定" style="border-color:#6d28d9;color:#6d28d9">🔄 翻转电机 0°</button>
    <button class="b" id="bToolCh" title="机器人自动更换吸盘末端执行器" style="border-color:#0f766e;color:#0f766e">🔄 更换吸盘</button>
  </div>
  </div>
  <div id="stat">—</div>
  <div id="taktHud">
    <div class="th"><b>⏱ 生产节拍</b><span id="taktStage">空闲</span><button id="taktPause" title="暂停/继续窗口刷新">暂停</button><button id="taktReset" title="清零实测统计">清零</button></div>
    <div class="trow"><span>实测节拍</span><span><span class="tval" id="taktAvg">—</span> <span class="tsub">s/件 · <span id="taktUph">—</span> 件/h</span></span></div>
    <div class="trow"><span>完成 / 有效用时</span><span><span class="tval" style="font-size:12px"><span id="taktCount">0</span> 件 · <span id="taktActive">0.0</span> s</span></span></div>
    <div class="tnote" id="taktNote">优化配置: 红1208 / 绿886 / 黄604 件/h（底线 红900 / 绿660 / 黄450）· 整线 3.71 s/件 · 969 件/h</div>
    <div class="tg-h"><span>步骤甘特（时间 →）</span><span id="taktGanttMeta" class="tsub">等待动作…</span></div>
    <canvas id="taktGantt" width="720" height="276"></canvas>
    <div class="tg-h"><span>实时 UPH 曲线（件/h）</span><span id="uphMeta" class="tsub">目标 969 件/h · 等待采样…</span></div>
    <canvas id="uphChart" width="720" height="180"></canvas>
    <div class="tmods" id="taktMods">模块节拍: —</div>
  </div>
  <div id="lossPanel">
    <div class="lh"><b>📉 学生学习 Loss 曲线</b><span id="lossRound">—</span></div>
    <canvas id="lossCanvas" width="640" height="380"></canvas>
    <div id="lossMeta">等待训练数据…</div>
  </div>
  <div id="cnt" style="font:12px ui-monospace,monospace;color:#8fb3c9;padding:2px 10px 6px">件数看板 …</div>
  <div id="alarm" style="display:none;font:bold 12px ui-monospace,monospace;color:#fecaca;background:#7f1d1d;border:1px solid #ef4444;border-radius:4px;margin:0 10px 6px;padding:3px 8px"></div>
  <div id="seq"><h4>动作序列 <span id="seqSub" style="color:#5b6673;font-weight:400"></span></h4><ol id="seqList"></ol></div>
  <div id="jog">
    <div class="jh"><b>关节 J1–J6 点动</b><span id="jogArm">右臂 R</span></div>
    <div class="jrow"><button class="jb on" data-arm="R">右臂 R</button><button class="jb" data-arm="L">左臂 L</button><span style="flex:1"></span><button class="jb" id="jHome" title="该臂回到待机位">↺ 回待机</button></div>
    <div class="jrow jstep"><button class="jb" data-step="0.0174533">1°</button><button class="jb on" data-step="0.0872665">5°</button><button class="jb" data-step="0.174533">10°</button><button class="jb" data-step="0.523599">30°</button></div>
    <div class="jrow"><span class="jn">J1</span><button class="jb" data-i="0" data-s="-1">−</button><span class="jv" id="jv0">—</span><button class="jb" data-i="0" data-s="1">+</button></div>
    <div class="jrow"><span class="jn">J2</span><button class="jb" data-i="1" data-s="-1">−</button><span class="jv" id="jv1">—</span><button class="jb" data-i="1" data-s="1">+</button></div>
    <div class="jrow"><span class="jn">J3</span><button class="jb" data-i="2" data-s="-1">−</button><span class="jv" id="jv2">—</span><button class="jb" data-i="2" data-s="1">+</button></div>
    <div class="jrow"><span class="jn">J4</span><button class="jb" data-i="3" data-s="-1">−</button><span class="jv" id="jv3">—</span><button class="jb" data-i="3" data-s="1">+</button></div>
    <div class="jrow"><span class="jn">J5</span><button class="jb" data-i="4" data-s="-1">−</button><span class="jv" id="jv4">—</span><button class="jb" data-i="4" data-s="1">+</button></div>
    <div class="jrow"><span class="jn">J6</span><button class="jb" data-i="5" data-s="-1">−</button><span class="jv" id="jv5">—</span><button class="jb" data-i="5" data-s="1">+</button></div>
    <div class="jrow jfoot"><span class="jtcp" id="jtcp">TCP —</span><button class="jb" id="jSave" title="把左右臂当前姿态保存为默认姿态 (写入服务端文件; 刷新页面与 ↺ 回待机 都用它)">💾 保存默认</button></div>
    <div class="jnote">场景内运动学 (URDF FK 正解) · 非真机电机驱动 · 按住按钮可连续转</div>
  </div>
  <div id="flip">
    <div class="jh"><b>翻转电机 · 长叉夹爪</b><span id="flipVal">θ 0°</span></div>
    <div class="jrow"><input type="range" id="flipRng" min="0" max="180" step="1" value="0" style="flex:1"></div>
    <div class="jrow"><button class="jb" data-th="0">0°</button><button class="jb" data-th="90">90°</button><button class="jb" data-th="180">180°</button><button class="jb" id="flipPlay" style="flex:1">▶ 演示 0→180°</button></div>
    <div class="jnote">Marvin 共 2 台: 左侧 flipN (y=980, 前后都有翻转夹子抓: +X/−X 双面长叉夹爪, 电机本体下沉) + 右侧 flipS (y=-489); 标准场景 2 台 (±Y 各 1)。均卧式平躺 · 在中间夹着的桌子 (±Y 两侧填充平板): 同向 (yaw 0); 翻转轴 X 与两叉之间的中心线重合, 光模块中心也在旋转轴上 · 底板 160×120 贴平板 4×M8 螺栓固定 + 140×86 低底块 (无高立柱) · 叉轴高 200 · 指长 100mm · 默认 θ=90° 叉子水平平躺 · θ 0..180° 绕 X 轴自转翻光模块正反面</div>
  </div>
  <div id="wpp">
    <div class="wh"><b>🎯 轨迹航点 · 6D 目标位姿</b><span id="wpStepTag">—</span><button class="wb" id="wpBack" style="display:none" title="返回规划航点">↩ 规划</button><button class="wb" id="wpClose" title="收起">✕</button></div>
    <div class="wrow"><button class="wb" id="wpPrev" title="上一步">‹</button><select id="wpSel"><option value="">加载中…</option></select><button class="wb" id="wpNext" title="下一步">›</button></div>
    <div class="wtitle" id="wpTitle">—</div>
    <div id="wpNow" class="wnow">当前目标 —</div>
    <div id="wpList"></div>
    <div class="wfoot">
      <label><input type="checkbox" id="wpAll"> 显示全部步 (淡)</label>
      <span class="hint" id="wpHint" title="彩色球点=航点位置 · 白色+青色圆环=当前目标">圆环=当前目标</span>
      <button class="wb" id="wpPause" title="开启后: 每到一个目标节点就暂停, 点此继续">⏸ 到点暂停</button>
      <button class="wb" id="wpCopy" title="复制当前步 6 个航点的 xyz + rpy + quat + grip">复制当前步</button>
    </div>
  </div>
  <div id="hint">拖动=旋转 · 滚轮=缩放 · 🎮 关节 J1–J6 可点动 (± 步进) · 🔄 翻转电机 θ 0..180° · 播放时点动会自动停播</div>
  <div id="err"></div>
</div>
<div id="recOverlay">
  <div id="recBox">
    <div id="recHdr"><b>场景录制回放</b><span id="recInfo">—</span><button class="b" id="bRecClose">✕ 关闭</button></div>
    <video id="recVideo" controls playsinline></video>
    <div id="recFt"><button class="b" id="bRecDl2">⬇ 导出视频</button><span>录制文件保存在浏览器内, 点导出下载到本地</span></div>
  </div>
</div>
<script type="module">
import * as THREE from '/space/tray/scene/three.module.js';
import { GLTFLoader } from '/space/tray/scene/GLTFLoader.js';
import { STLLoader } from '/space/tray/scene/STLLoader.js';

const host = document.getElementById('stage');
const QS = new URLSearchParams(location.search);
if(QS.get('hmi')==='1' || QS.get('embed')==='1') document.body.classList.add('embed');
const WRIST_SIDE = (QS.get('cam')==='wristL') ? 'L' : (QS.get('cam')==='wristR') ? 'R' : null;
let WRIST_CAM_SIDE = null;
const staleEl = document.getElementById('stale'), metaEl = document.getElementById('meta');
const errEl = document.getElementById('err'), listEl = document.getElementById('list');
const FAIL = m => { errEl.style.display='flex'; errEl.textContent = m; };

/* ---------- 数据 ---------- */
const IS_STATE_PAGE = /\/space\/tray\/scene_marvin_900_state(?:\/|\.html)?$/.test(location.pathname);
/* 后台/最小化持续运行: 状态空间页用 Web Worker 驱动 rAF/setTimeout/setInterval, 不受 Chrome 隐藏节流影响 */
if (IS_STATE_PAGE) {
  try {
    const _wcode = "let t=setInterval(()=>postMessage(0),16); onmessage=e=>{ if(e.data==='stop') clearInterval(t); };";
    const _wURL = URL.createObjectURL(new Blob([_wcode], {type:'text/javascript'}));
    const _wk = new Worker(_wURL);
    const _sched = {id: 1000000, timers: new Map(), rafs: new Map()};
    window.__BG_TICKS = 0;
    window.__BG_WORKER = _wk;
    _wk.onmessage = () => {
      window.__BG_TICKS++;
      const now = performance.now();
      for (const [id, tm] of Array.from(_sched.timers)) {
        if (tm.due <= now) {
          if (tm.interval > 0) tm.due = now + tm.interval; else _sched.timers.delete(id);
          try { tm.fn.apply(window, tm.args || []); } catch(e) { try { window.__ERR && window.__ERR.push('timer: ' + (e && e.message || e)); } catch(_) {} }
        }
      }
      if (_sched.rafs.size) {
        const cbs = Array.from(_sched.rafs.entries());
        for (const [id, cb] of cbs) {
          if (!_sched.rafs.has(id)) continue;
          _sched.rafs.delete(id);
          try { cb(now); } catch(e) { try { window.__ERR && window.__ERR.push('raf: ' + (e && e.message || e)); } catch(_) {} }
        }
      }
      if (window.__BG_CMD_TICK && (window.__BG_TICKS % 5 === 0)) { try { window.__BG_CMD_TICK(); } catch(e) {} }
    };
    const _mkfn = (fn) => (typeof fn === 'function') ? fn : new Function(String(fn));
    window.setTimeout = function(fn, delay, ...args) {
      const id = ++_sched.id;
      _sched.timers.set(id, {fn: _mkfn(fn), args, due: performance.now() + Math.max(0, Number(delay) || 0), interval: 0});
      return id;
    };
    window.setInterval = function(fn, delay, ...args) {
      const id = ++_sched.id;
      const iv = Math.max(16, Number(delay) || 0);
      _sched.timers.set(id, {fn: _mkfn(fn), args, due: performance.now() + iv, interval: iv});
      return id;
    };
    window.clearTimeout = window.clearInterval = function(id) { _sched.timers.delete(id); };
    window.requestAnimationFrame = function(cb) {
      const id = ++_sched.id;
      _sched.rafs.set(id, cb);
      return id;
    };
    window.cancelAnimationFrame = function(id) { _sched.rafs.delete(id); };
  } catch(e) { console.warn('bg scheduler init failed', e); }
}
const PAGE_VARIANT = IS_STATE_PAGE ? 'marvin900_state'
                   : /\/space\/tray\/scene_marvin_900(?:\/|\.html)?$/.test(location.pathname) ? 'marvin900'
                   : /\/space\/tray\/scene_marvin(?:\/|\.html)?$/.test(location.pathname) ? 'marvin'
                   : (/\/space\/tray\/scene_single(?:\/|\.html)?$/.test(location.pathname) ? 'single' : 'double');
const IS_MARVIN_VARIANT = (PAGE_VARIANT==='marvin' || PAGE_VARIANT==='marvin900' || PAGE_VARIANT==='marvin900_state');
const IS_M900 = (PAGE_VARIANT==='marvin900' || PAGE_VARIANT==='marvin900_state');
const TEACHER_PLAN = IS_M900 ? ['red','red','red','red','green','green','yellow']
                             : ['green','green','green','green','red','red','yellow'];
const FIRST_KIND = TEACHER_PLAN[0];
const MAX_SPEED_MM_S = IS_M900 ? 1700 : 1500;   /* marvin_900: 平移上限 1.7 m/s；原页面保持 1.5 m/s */
const SCENE_DATA_BASE = (PAGE_VARIANT==='single') ? '/space/tray/scene_single'
                      : IS_MARVIN_VARIANT ? '/space/tray/scene_marvin' : '/space/tray/scene';
let D=null, MARVIN_GEOM=null;
try{
  const r = await fetch(SCENE_DATA_BASE+'/scene.json?v='+Date.now(), {cache:'no-store'});
  if(!r.ok) throw new Error('scene.json HTTP '+r.status);
  D = await r.json();
  if(!D.ok) throw new Error(D.err || 'scene.json ok=false');
  if(D.robot_variant==='marvin' || IS_MARVIN_VARIANT){
    try{
      const rr = await fetch(SCENE_DATA_BASE+'/robot.json?v='+Date.now(), {cache:'no-store'});
      if(rr.ok) MARVIN_GEOM = await rr.json();
    }catch(e){ console.warn('marvin robot.json 取不到:', e); }
    if(IS_STATE_PAGE){
      document.title = 'space/tray/scene_marvin_900_state · 状态空间 · 7盘摆盘（默认 YOLO+规划算法）';
      const _h=document.querySelector('#top h1'); if(_h) _h.textContent='space/tray/scene_marvin_900_state · 状态空间 · 7盘摆盘（默认 YOLO视觉+规划算法，不调用 SmolVLA/INTACT）';
    } else if(IS_M900){
      document.title = 'space/tray/scene_marvin_900 · Marvin Pro 机器人 · 红4→绿2→黄1 · 1.7m/s';
      const _h=document.querySelector('#top h1'); if(_h) _h.textContent='space/tray/scene_marvin_900 · Marvin Pro 机器人 · 红4 → 绿2 → 黄1 · 最大速度 1.7 m/s';
    } else {
      document.title = 'space/tray/scene_marvin · 单 tray 盘场景 · Marvin Pro 机器人';
      const _h=document.querySelector('#top h1'); if(_h) _h.textContent='space/tray/scene_marvin · 单 tray 盘场景 · Marvin Pro 机器人 (M6S CCS-809 双臂)';
    }
  } else if(D.tray && D.tray.single){
    document.title = 'space/tray/scene_single · 单 tray 盘场景 · 工位场景 (双箱体对向)';
    const _h=document.querySelector('#top h1'); if(_h) _h.textContent='space/tray/scene_single · 单 tray 盘场景 (双箱体对向)';
  } else {
    document.title = 'space/tray/scene · 双 tray 盘场景 · 工位场景 (双箱体对向)';
    const _h=document.querySelector('#top h1'); if(_h) _h.textContent='space/tray/scene · 双 tray 盘场景 (双箱体对向)';
  }
}catch(e){ FAIL('场景数据取不到:\n'+e.message+'\n\n生成命令: curl -s http://127.0.0.1:8888/space/tray/scene/scene.json'); throw e; }

/* ---------- 渲染器 ---------- */
/* 固定原生分辨率 (DPR=1 的屏幕按 1 倍渲染): 原 2 倍+MSAA 在无硬件 GPU 的软件光栅上每帧 4x 像素×4x 采样,
   实测把页面主线程拖到 ~1fps; 2.8rad/s 只靠 0.12rad/帧硬限幅爬行 → 每帧跳 7° + 一拍等 68s.
   改为原生 DPR (高 DPI 屏仍保留 2x) + 关 MSAA, 运行中不切分辨率 ⇒ 不闪烁不糊, 帧率恢复后按墙钟连续走. */
const renderer = new THREE.WebGLRenderer({antialias:false, alpha:false, preserveDrawingBuffer:true});
window.__TSC=window.__TSC||{}; window.__TSC.renderer=renderer;
renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
const EMBED = document.body.classList.contains('embed');
renderer.setClearColor(EMBED?0x0b0f14:0xffffff, 1);
renderer.domElement.style.position='absolute';
renderer.domElement.style.inset='0';
host.appendChild(renderer.domElement);
const scene = new THREE.Scene();
window.__TSC=window.__TSC||{}; window.__TSC.THREE=THREE; window.__TSC.scene=scene;   // 只读调试句柄 (自测用, 不影响渲染)
const cam = new THREE.PerspectiveCamera(38, 1, 20, 30000);
window.__TSC=window.__TSC||{}; window.__TSC.cam=cam;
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

/* ---------- 世界坐标系: 原点 (0,0,0) + X(红)/Y(绿)/Z(蓝) 三轴 ---------- */
const WORLD_AXES=(function(){
  const grp=new THREE.Group(); grp.name='worldAxes'; grp.userData={noFit:true};
  const O=new THREE.Vector3(0,0,0);
  function textSprite(text, color, fontPx, cw, ch, sw, sh){
    const c=document.createElement('canvas'); c.width=cw; c.height=ch;
    const g=c.getContext('2d'); g.clearRect(0,0,cw,ch);
    g.font='bold '+fontPx+'px system-ui,"Noto Sans CJK SC",sans-serif';
    g.textAlign='center'; g.textBaseline='middle';
    g.lineWidth=Math.max(5,fontPx*0.16); g.strokeStyle='rgba(255,255,255,.94)';
    g.strokeText(text,cw/2,ch/2+2);
    g.fillStyle=color; g.fillText(text,cw/2,ch/2+2);
    const tex=new THREE.CanvasTexture(c); tex.anisotropy=4;
    const sp=new THREE.Sprite(new THREE.SpriteMaterial({map:tex,transparent:true,depthTest:false,depthWrite:false,sizeAttenuation:false}));
    sp.scale.set(sw,sh,1); sp.renderOrder=1106; sp.userData={noFit:true};
    return sp;
  }
  function axis(dir, length, colorHex, label, labelScale){
    const dirV=new THREE.Vector3(dir[0],dir[1],dir[2]).normalize();
    const mat=new THREE.MeshBasicMaterial({color:colorHex,depthTest:false,depthWrite:false,transparent:false});
    const shaft=new THREE.Mesh(new THREE.CylinderGeometry(0.8,0.8,length,8), mat);
    shaft.position.copy(dirV).multiplyScalar(length/2);
    shaft.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0), dirV);
    shaft.renderOrder=1100; shaft.userData={noFit:true}; grp.add(shaft);
    const tip=new THREE.Mesh(new THREE.ConeGeometry(2.6,6.5,10), mat);
    tip.position.copy(dirV).multiplyScalar(length+3.2);
    tip.quaternion.copy(shaft.quaternion);
    tip.renderOrder=1101; tip.userData={noFit:true}; grp.add(tip);
    const css='#'+Number(colorHex).toString(16).padStart(6,'0');
    const sp=textSprite(label, css, 86, 128, 128, labelScale||0.020, labelScale||0.020);
    sp.position.copy(dirV).multiplyScalar(length+11);
    grp.add(sp);
  }
  /* 原点: 黑色实心点 + 白色外圈, 白字标注 O(0,0,0) */
  const halo=new THREE.Mesh(new THREE.SphereGeometry(2.7,12,8),
    new THREE.MeshBasicMaterial({color:0xffffff,transparent:true,opacity:.55,depthTest:false,depthWrite:false}));
  halo.position.copy(O); halo.renderOrder=1102; halo.userData={noFit:true}; grp.add(halo);
  const dot=new THREE.Mesh(new THREE.SphereGeometry(1.5,12,8),
    new THREE.MeshBasicMaterial({color:0x111827,depthTest:false,depthWrite:false}));
  dot.position.copy(O); dot.renderOrder=1103; dot.userData={noFit:true}; grp.add(dot);
  axis([1,0,0], 50, 0xe11d1d, 'X', 0.020);
  axis([0,1,0], 60, 0x16a34a, 'Y', 0.020);
  axis([0,0,1], 50, 0x2563eb, 'Z', 0.020);
  const oLab=textSprite('O (0,0,0)', '#111827', 46, 320, 96, 0.066, 0.0200);
  oLab.position.set(0,-12,6);
  grp.add(oLab);
  scene.add(grp);
  return grp;
})();
window.__TSC=window.__TSC||{}; window.__TSC.worldAxes=WORLD_AXES;

/* ---------- 桌子 (space/table SPEC + place_cells 落位) ---------- */
let TABLE=null, TABLE_GRAY=null;
function buildTableAt(pos, matSet){
  const s=D.table.spec, siz=D.table.size_mm||[s.Dd,s.L,s.T];
  const L=Math.max(siz[0],siz[1]), Dd=Math.min(siz[0],siz[1]), T=siz[2]; // 长边在 Y
  const topZ = pos[2]+T/2;                    // 台面顶 z=0
  const H=s.H;                                 // 台高 750
  const g0 = new THREE.Group(); g0.position.set(pos[0],pos[1],0); scene.add(g0);
  const top=box(Dd, L, T, matSet.top); top.position.set(0,0,topZ-T/2); g0.add(top);
  const legS=s.leg, ins=s.inset, legH=H-T;
  [[-1,-1],[1,-1],[-1,1],[1,1]].forEach(([sx,sy])=>{
    const lg=box(legS,legS,legH,matSet.leg);
    lg.position.set(sx*(Dd/2-ins-legS/2), sy*(L/2-ins-legS/2), topZ-T-legH/2); g0.add(lg);
  });
  if(s.brace>0){
    [-1,1].forEach(sx=>{ const br=box(s.brace, L-2*ins, s.brace, matSet.brace);
      br.position.set(sx*(Dd/2-ins-s.brace/2), 0, fz+120); g0.add(br); });
  }
  return {group:g0, topZ, pos:pos.slice()};
}
{
  const pos=D.table.pos_mm||[650,250,-15], siz=D.table.size_mm||[s.Dd,s.L,s.T];
  TABLE=buildTableAt(pos, {top:M.top, leg:M.leg, brace:M.brace});
  /* 黑色机器人 (小车) 后面的灰色桌子: 与前端桌子同规格同尺寸 (space/table SPEC), 仅换灰色材质;
     落位 = 小车后方留 60mm 缝: x = 车心 − 车X半宽 − 60 − 桌X半宽 (与前端桌 y 相同) */
  const GM={
    top  : new THREE.MeshStandardMaterial({color:0x9aa3ad, roughness:.85}),
    leg  : new THREE.MeshStandardMaterial({color:0x5f6b78, roughness:.8}),
    brace: new THREE.MeshStandardMaterial({color:0x74808d, roughness:.85})
  };
  const cpos=D.cart.pos_mm||[0,250];
  const dlo=Math.min(siz[0],siz[1]);
  const backX=(D.table_gray&&D.table_gray.pos_mm)?D.table_gray.pos_mm[0]
              :(cpos[0]-Math.min(D.cart.spec.L,D.cart.spec.W)/2-60-dlo/2);
  const grayY=(D.table_gray&&D.table_gray.pos_mm)?D.table_gray.pos_mm[1]:pos[1];
  const grayZ=(D.table_gray&&D.table_gray.pos_mm)?D.table_gray.pos_mm[2]:pos[2];
  TABLE_GRAY=buildTableAt([backX, grayY, grayZ], GM);
}

/* ---------- 桌面填充平板 (D.gap_plates): 黑色小车两侧平板, 顶面 z=0 齐平, 螺栓固定在小车上 ---------- */
let GAP_PLATES=null;
if(D.gap_plates&&Array.isArray(D.gap_plates.plates)&&QS.get('plates')!=='0'){
  const mPlate=new THREE.MeshStandardMaterial({color:0xb9c6d2,roughness:.35,metalness:.55});
  const mExtYel=new THREE.MeshStandardMaterial({color:0xd8ccb4,roughness:.85});
  const mExtGry=new THREE.MeshStandardMaterial({color:0x9aa3ad,roughness:.85});
  const mStrap=new THREE.MeshStandardMaterial({color:0x3c4a58,roughness:.5,metalness:.4});
  const mBrk  =new THREE.MeshStandardMaterial({color:0x4a5866,roughness:.55,metalness:.35});
  const mBolt =new THREE.MeshStandardMaterial({color:0xd5dde5,roughness:.3,metalness:.75});
  const mEg   =new THREE.LineBasicMaterial({color:0x5b6b7a});
  const grp=new THREE.Group(); grp.name='gap_plates';
  D.gap_plates.plates.forEach(p=>{
    const _mt = p.kind==='ext_front_yellow' ? mExtYel : (p.kind==='ext_back_gray' ? mExtGry : mPlate);
    const m=box(p.size[0],p.size[1],p.size[2],_mt);
    m.position.set(p.center[0],p.center[1],p.center[2]);
    m.userData.gapPlate=p.side; grp.add(m);
    if(p.kind!=='gap_fill'){
      const eg=new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry),mEg);
      eg.position.copy(m.position); grp.add(eg);
    }
    (p.straps||[]).forEach(s=>{
      const sm=box(s.size[0],s.size[1],s.size[2],mStrap);
      sm.position.set(s.center[0],s.center[1],s.center[2]); grp.add(sm);
      (s.bolts||[]).forEach(b=>{
        const sc=new THREE.Mesh(new THREE.CylinderGeometry(4.6,4.6,3.6,14),mBolt);
        sc.rotation.x=Math.PI/2; sc.position.set(b[0],b[1],5+1.8); grp.add(sc);
      });
    });
    (p.brackets||[]).forEach(bk=>{
      const out=(bk.dir>0)?1:(bk.dir<0)?-1:((bk.dir==='+X'||bk.seam_x>0)?1:-1);
      const vh=42.0, vz0=bk.leg_v.z[0], vz1=bk.leg_v.z[1];
      if(bk.axis==='y'){
        const v=box(vh,6.0,vz1-vz0,mBrk);
        v.position.set(bk.at,bk.seam+out*3.0,(vz0+vz1)/2); grp.add(v);
        const hw=Math.abs(bk.leg_h.lo[1]-bk.leg_h.lo[0]);
        const h=box(vh,hw,6.0,mBrk);
        h.position.set(bk.at,(bk.leg_h.lo[0]+bk.leg_h.lo[1])/2,-15.0); grp.add(h);
        (bk.bolts_M8||[]).forEach(b=>{
          const hd=new THREE.Mesh(new THREE.CylinderGeometry(6.5,6.5,8,6),mBolt);
          hd.rotation.x=Math.PI/2; hd.position.set(b[0],bk.seam+out*10.0,b[2]); grp.add(hd);
        });
      } else {
        const sx=(bk.seam_x!==undefined)?bk.seam_x:bk.seam;
        const sy=(bk.y!==undefined)?bk.y:bk.at;
        const v=box(6.0,vh,vz1-vz0,mBrk);
        v.position.set(sx+out*3.0,sy,(vz0+vz1)/2); grp.add(v);
        const hw=Math.abs(bk.leg_h.lo[1]-bk.leg_h.lo[0]);
        const h=box(hw,vh,6.0,mBrk);
        h.position.set((bk.leg_h.lo[0]+bk.leg_h.lo[1])/2,sy,-15.0); grp.add(h);
        (bk.bolts_M8||[]).forEach(b=>{
          const hd=new THREE.Mesh(new THREE.CylinderGeometry(6.5,6.5,8,6),mBolt);
          hd.rotation.z=Math.PI/2; hd.position.set(sx+out*10.0,b[1],b[2]); grp.add(hd);
        });
      }
    });
  });
  scene.add(grp); GAP_PLATES=grp; window.__TSC.gapPlates=grp;
}

/* ---------- 移动箱体 (space/cart SPEC + place_cells 落位) —— 可多台 ----------
   本侧 = place_cells [0,250]; 桌子对面 = 同规格箱体绕 Z 转 180°, 与本体对向。
   两个坑: ① armY 是世界 y(0/500), 组内要先 −pos[1] (=∓250);
           ② 场景是 z-up, CylinderGeometry 默认轴沿 Y, 必须 rotation.x=π/2 才立得起来。 */
let CART=null, CART2=null, CART3=null, PARK=null;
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
    const T={colD:140,colH:328,flangeD:189,flangeH:12,bodyW:90,bodyH:25,bodyD:25,gap:6,tilt:35,
             camX:57.5,mountW:18,mountL:36};   // 同 /space/topcam: 相机装在立柱 +X 边缘 (中心 R−D/2=57.5, 镜头面 x≈74.9 越出柱边)
    // 相机立柱装在**车自己顶面正中** (组内局部 0): 车上两只 tray 在 y=∓300, 立柱正好夹在中间;
    // 旧式 (s.camY-pos[1]) 会把立柱推到车外 1150mm (s.camY=1400 是"第三视角"世界坐标口径)
    const CL = (OV.cl!==undefined) ? OV.cl : 0;
    const q=new THREE.Group(); q.name='topcam';
    const fl=new THREE.Mesh(new THREE.CylinderGeometry(T.flangeD/2,T.flangeD/2,T.flangeH,36),
      new THREE.MeshStandardMaterial({color:0x202a35,roughness:.6}));
    fl.rotation.x=Math.PI/2;
    fl.position.set(0,CL,T.flangeH/2); q.add(fl);
    const colM=new THREE.Mesh(new THREE.CylinderGeometry(T.colD/2,T.colD/2,T.colH-T.flangeH,32),
      new THREE.MeshStandardMaterial({color:0x2a333f,roughness:.5,metalness:.25}));
    colM.rotation.x=Math.PI/2;
    colM.position.set(0,CL,(T.colH+T.flangeH)/2); q.add(colM);
    /* 中座 (18×36, 坐在立柱顶 z 318..334), 相机骑在立柱 +X 边缘 (同 /space/topcam) */
    const sad=new THREE.Mesh(new THREE.BoxGeometry(T.mountW,T.mountL,T.gap+10),
      new THREE.MeshStandardMaterial({color:0x202a35,roughness:.6}));
    sad.position.set(T.camX,CL,T.colH-10+(T.gap+10)/2); q.add(sad);
    const cg=new THREE.Group();                       // 相机: 局部 +X = 镜头方向, 局部 z=0 = 机身底面
    cg.position.set(T.camX,CL,T.colH+T.gap);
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
    if(OV.rearCam){
      /* 后视摄像头: 装在立柱另一侧 (机器人后方), 镜头朝局部 −X, 同样下俯 35° (与前顶视相机同规格外形) */
      // 后相机 (死分支, 保留兼容): 与 /space/topcam 一致 — 俯 tilt 后绕 Z 转 180° (Rz(π)∘Ry(tilt)), 装在 −X 柱边
      const cg2=new THREE.Group(); cg2.name='rearcam';
      cg2.position.set(-T.camX, CL, T.colH+T.gap);
      cg2.rotation.z=Math.PI;
      const cp2=new THREE.Group(); cp2.rotation.y=T.tilt*Math.PI/180; cg2.add(cp2);
      const bd2=new THREE.Mesh(new THREE.BoxGeometry(T.bodyD,T.bodyW,T.bodyH),
        new THREE.MeshStandardMaterial({color:0x46586e,roughness:.55,metalness:.2}));
      bd2.position.set(0,0,T.bodyH/2); cp2.add(bd2);
      const pf2=new THREE.Mesh(new THREE.BoxGeometry(1.6,T.bodyW-6,T.bodyH-6),
        new THREE.MeshStandardMaterial({color:0x111a24,roughness:.9}));
      pf2.position.set(T.bodyD/2+0.4,0,T.bodyH/2); cp2.add(pf2);
      [[-T.bodyW/2+14,0x0b0f14],[0,0x1d4ed8],[T.bodyW/2-14,0x0b0f14]].forEach(([yy,cc])=>{
        const l=new THREE.Mesh(new THREE.CylinderGeometry(6,6,3,14),
          new THREE.MeshStandardMaterial({color:cc,roughness:.4}));
        l.rotation.z=Math.PI/2; l.position.set(T.bodyD/2+1.2,yy,T.bodyH/2); cp2.add(l);
      });
      q.add(cg2);
      g.add(q); cam=q; q.userData.spec=T; q.userData.rearcam=cg2;
    } else {
      g.add(q); cam=q; q.userData.spec=T;
    }
  }
  // 顶视相机安装环 (2026-12-17): φ200 环形圈装在顶视相机上方; 前后各 1 只相机 (局部 +X 前 / −X 后, 俯 35°);
  // 两侧细长钢条夹在立柱 φ140 两侧抱箍上, 螺栓固定。
  let ring=null;
  if(OV.ringCam && withCam){
    const TS={bodyW:90,bodyH:25,bodyD:25,tilt:45};
    const RCL=(OV.cl!==undefined)?OV.cl:0, RZ=440, RO=100, RI=84, RT=14;
    const rp=new THREE.Group(); rp.name='camRing';
    const mRing=new THREE.MeshStandardMaterial({color:0x8b98a6,roughness:.35,metalness:.55});
    const mSteel=new THREE.MeshStandardMaterial({color:0x9aa8b6,roughness:.3,metalness:.7});
    const mDark=new THREE.MeshStandardMaterial({color:0x2a333f,roughness:.5,metalness:.4});
    const mCam=new THREE.MeshStandardMaterial({color:0x46586e,roughness:.55,metalness:.2});
    const mFace=new THREE.MeshStandardMaterial({color:0x111a24,roughness:.9});
    /* 环形圈 (扁平环 OD200/ID168/厚14, z=433..447) */
    const shape=new THREE.Shape(); shape.absarc(0,0,RO,0,Math.PI*2,false);
    const hole=new THREE.Path(); hole.absarc(0,0,RI,0,Math.PI*2,true); shape.holes.push(hole);
    const ringM=new THREE.Mesh(new THREE.ExtrudeGeometry(shape,{depth:RT,bevelEnabled:false,curveSegments:56}),mRing);
    ringM.position.set(0,RCL,RZ-RT/2); rp.add(ringM);
    /* 抱箍 (套立柱外侧, z=306..326) + 两侧细长钢条 (22宽×4厚, 从抱箍斜上到环底) */
    const col=new THREE.Mesh(new THREE.CylinderGeometry(73,73,20,40),mDark);
    col.rotation.x=Math.PI/2; col.position.set(0,RCL,316); rp.add(col);
    [-1,1].forEach(sy=>{
      const y0=sy*74, z0=316, y1=sy*88, z1=RZ-RT/2;
      const dy=y1-y0, dz=z1-z0, L=Math.hypot(dy,dz);
      const st=box(22,4,L,mSteel);
      st.position.set(0,RCL+(y0+y1)/2,(z0+z1)/2);
      st.rotation.x=-Math.atan2(dy,dz);
      st.name=sy>0?'stripP':'stripN'; rp.add(st);
      const yAt=z=>y0+dy*(z-z0)/dz;
      [z0+7, z0+19].forEach(zb=>{                      // 抱箍处 2×M5 夹紧螺栓 (钢条外侧面)
        const hd=new THREE.Mesh(new THREE.CylinderGeometry(4.2,4.2,5,6),mSteel);
        hd.rotation.x=Math.PI/2; hd.position.set(0,RCL+yAt(zb)+sy*3.4,zb); rp.add(hd);
      });
      [-6,6].forEach(xb=>{                             // 环顶 2×M5 固定螺钉 (压在钢条上)
        const sd=new THREE.Mesh(new THREE.CylinderGeometry(4.5,4.5,4,14),mSteel);
        sd.rotation.x=Math.PI/2; sd.position.set(xb,RCL+sy*90,RZ+RT/2+2); rp.add(sd);
      });
    });
    /* 环前后各 1 只相机: 前 (+X) 朝前 / 后 (−X) 朝后, 俯角 45° (同 space/topcam 相机 90×25×25; 45° 保证 tray 盘/方盘完整入画) */
    [1,-1].forEach(dx=>{
      const cx=dx*86;
      const base=box(34,44,10,mDark); base.position.set(cx,RCL,RZ+RT/2+5); rp.add(base);
      const cg3=new THREE.Group(); cg3.name=dx>0?'camFront':'camBack';
      cg3.position.set(cx,RCL,RZ+RT/2+10);
      // 前后相机安装对称: 俯角都绕 Y 转 tilt; 后相机再绕 Z 转 180° 朝 −X (顶部仍朝上, 不向下插入环)
      const cPitch=new THREE.Group(); cPitch.rotation.y=TS.tilt*Math.PI/180;
      if(dx>0){ cg3.add(cPitch); }
      else { const wr=new THREE.Group(); wr.rotation.z=Math.PI; wr.add(cPitch); cg3.add(wr); }
      const bd3=new THREE.Mesh(new THREE.BoxGeometry(TS.bodyD,TS.bodyW,TS.bodyH),mCam);
      bd3.position.set(0,0,TS.bodyH/2); cPitch.add(bd3);
      const pf3=new THREE.Mesh(new THREE.BoxGeometry(1.6,TS.bodyW-6,TS.bodyH-6),mFace);
      pf3.position.set(TS.bodyD/2+0.4,0,TS.bodyH/2); cPitch.add(pf3);
      [[-TS.bodyW/2+14,0x0b0f14],[0,0x1d4ed8],[TS.bodyW/2-14,0x0b0f14]].forEach(([yy,cc])=>{
        const l=new THREE.Mesh(new THREE.CylinderGeometry(6,6,3,14),
          new THREE.MeshStandardMaterial({color:cc,roughness:.4}));
        l.rotation.z=Math.PI/2; l.position.set(TS.bodyD/2+1.2,yy,TS.bodyH/2); cPitch.add(l);
      });
      const ir3=new THREE.Mesh(new THREE.SphereGeometry(3.2,12,8),
        new THREE.MeshStandardMaterial({color:0xef476f,roughness:.5}));
      ir3.position.set(TS.bodyD/2+1.2,TS.bodyW/2-5,TS.bodyH*0.2); cPitch.add(ir3);
      rp.add(cg3);
      if(dx>0) rp.userData.camFront=cg3; else rp.userData.camBack=cg3;
    });
    g.add(rp); ring=rp;
    rp.userData.spec={ringOD:RO*2,ringID:RI*2,thk:RT,zTop:RZ+RT/2,tilt:TS.tilt,
      strips:2,cams:2,camY:[-86,86],lensDir:['+X','-X']};
  }
  // 前脸 HMI (+X 面)
  const hmi=box(4,190,110,new THREE.MeshStandardMaterial({color:0x38bdf8,roughness:.4}));
  hmi.position.set(L/2+1,-70,-HB*0.52); g.add(hmi);
  const estop=new THREE.Mesh(new THREE.CylinderGeometry(26,26,10,20),
    new THREE.MeshStandardMaterial({color:0xef4444,roughness:.5}));
  estop.rotation.z=Math.PI/2; estop.position.set(L/2+4,190,-HB*0.52); g.add(estop);
  return {group:g, cam, ring};
}
{
  const s=D.cart.spec;
  const p1=D.cart.pos_mm||[0,250,-375];
  const a=buildCart(p1,0,true,undefined,{ringCam:true});
  CART={group:a.group, topZ:0, pos:[p1[0],p1[1]], ring:a.ring}; TOPCAM=a.cam;
  if(a.ring) window.__TSC.camRing=a.ring;
  // 桌子对面: 同规格箱体 + 顶视相机, 绕 Z 180° 与本体对向; x = 桌子另一侧边 + 50 缝 + 半个箱体长
  const tb=D.table.pos_mm||[650,250,-15], ts=D.table.size_mm||[600,1600,30];
  const x2=tb[0]+Math.min(ts[0],ts[1])/2+50+s.L/2, y2=tb[1];
  const BLUE={
    body : new THREE.MeshStandardMaterial({color:0x2563eb,roughness:.5,metalness:.25}),  // 箱体 蓝 (#2563eb)
    plate: new THREE.MeshStandardMaterial({color:0x1e40af,roughness:.45,metalness:.3}),   // 顶板 深蓝
    edge : new THREE.MeshStandardMaterial({color:0x93c5fd,roughness:.4,metalness:.2})     // 边框/法兰 浅蓝
  };
  // 对向车不装臂, 法兰位置正好被料盘占用(盘 z0..10 与法兰 z0..10 实打实干涉) ⇒ 不画法兰
  // 红车先移到蓝车原位(站台); 蓝车沿 +X 让出空位 (红车长 s.L=600 + 150 安全缝)
  const RED_X=+x2, BLUE_X=+(x2 + s.L + 150);
  const b=buildCart([BLUE_X,y2],180,true,BLUE,{W:1000,noPad:true});   // 800 装不下: 两盘 380×2 + 柱法兰 189 = 949
  CART2={group:b.group, topZ:0, pos:[BLUE_X,y2]}; TOPCAM2=b.cam;
  if(D.robot_variant==='marvin' || IS_MARVIN_VARIANT){
    b.group.visible=false; CART2.hidden=true; TOPCAM2=null;   // marvin 场景: 删除蓝色小车
  }
  /* 红车: 与蓝车同一套几何 (箱体+顶板+中央顶视相机+两侧空 tray), 只换车漆 */
  const RED={body : new THREE.MeshStandardMaterial({color:0xc22a1e,roughness:.5,metalness:.25}),
             plate: new THREE.MeshStandardMaterial({color:0x8c1c12,roughness:.45,metalness:.3}),
             edge : new THREE.MeshStandardMaterial({color:0xfcb4ab,roughness:.4,metalness:.2})};
  const r3g=buildCart([RED_X,y2],180,true,RED,{W:1000,noPad:true});
  CART3={group:r3g.group, topZ:0, pos:[RED_X,y2], cam:r3g.cam};
  PARK={st:[RED_X,y2], fwd:[BLUE_X,y2], aft:[RED_X,y2+1400]};
}

/* ---------- 料盘 (space/tray 资产: 545×380×10 · 3 排 × 10 槽 = 30 · 桌上两只并排) ---------- */
const TRAYS=[], TRAY_IDX={}, TRAYBY_ID={};
let ORIG_TRAY={R:null,L:null};   // 桌面两只料盘的原始对象 (复位用)
const TROT=(+QS.get('rot')||0)*Math.PI/180;
{
  const t=D.tray, sp=t.spec, Lx=sp.Lx, Ly=sp.Ly, T=sp.T;
  const nx=sp.nX, ny=sp.nY, mx=sp.mX, my=sp.mY, gap=sp.gap;
  const spanX=nx*mx+(nx-1)*gap, spanY=ny*my+(ny-1)*gap;
  const seg=[];
  for(let i=0;i<nx;i++) for(let j=0;j<ny;j++){
    const cx=-spanX/2+mx/2+i*(mx+gap), cy=-spanY/2+my/2+j*(my+gap);
    const a=mx/2, b=my/2, zt=T/2+1;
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
/* 复位用: 记住桌面两只料盘的原始对象 (换车后 TRAYBY_ID 会被重定向到车上的盘) */
ORIG_TRAY={R:TRAYBY_ID['R_tray1']||(TRAYS[0]&&TRAYS[0].group),
           L:TRAYBY_ID['L_tray1']||(TRAYS[1]&&TRAYS[1].group)||(D.tray&&D.tray.single&&TRAYS[0]?TRAYS[0].group:null)};
    TRAY_IDX[pos.map(v=>Math.round(v*10)/10).join('|')]=g;
    TRAYBY_ID[it.id]=g;
    /* 单 tray 盘场景: 黄桌只有 1 只居中 tray, 左右臂逻辑上都指向它 (R 低 y 槽 / L 高 y 槽, 按各自 mask 挑空槽) */
    if(D.tray && D.tray.single && it.id==='R_tray1') TRAYBY_ID['L_tray1']=g;
  });
}


/* 排号标注: 桌面两只料盘外侧各写 r1/r2/r3 (r1 = x 最大那排 = 最靠观察者), 计划里 r1c7 一眼对得上画面 */
{
  const mkLabel=(txt,color)=>{
    const c=document.createElement('canvas'); c.width=128; c.height=64;
    const g=c.getContext('2d'); g.fillStyle='rgba(14,20,28,0.85)'; g.fillRect(0,0,128,64);
    g.strokeStyle=color; g.lineWidth=5; g.strokeRect(3,3,122,58);
    g.fillStyle=color; g.font='bold 40px system-ui, sans-serif'; g.textAlign='center'; g.textBaseline='middle';
    g.fillText(txt,64,34);
    const tx=new THREE.CanvasTexture(c); tx.anisotropy=4;
    const sp2=new THREE.Sprite(new THREE.SpriteMaterial({map:tx, transparent:true, depthWrite:false, depthTest:false}));
    sp2.scale.set(120,60,1); sp2.userData.role='rowLabel'; sp2.renderOrder=5;
    return sp2;
  };
  /* 2026-12-13 老倪: 盘上的 r1 r2 r3 行号标签去掉, 不在画面上显示 */
}
/* ---------- 蓝车顶面: 顶视相机左右各一只 tray (同一份 space/tray 资产, clone 不另造) ----------
   左右 = 沿车宽 Y; 盘 380 + 柱法兰 189 + 盘 380 = 949 ⇒ 蓝车箱体 Y 由 800 加宽到 1000 (各留 15.5 缝) */
{
  if(TRAYS.length){
    const src=TRAYS[0].group;
    const TT=TRAYS[0].size[2];                        // 盘厚 10
    /* 蓝车: 两侧各 1 只 (接满盘用)
       红车(备车): 仅保留 R 侧 (世界 y=-50, 画面左) 6 层空 tray 堆叠; 右侧 L 侧 (世界 y=+550, 画面右) 6 层已按要求删除 */
    const addTray=(ct,yy,zc,tag,skirt)=>{
      const c=src.clone(true);
      c.position.set(0,yy,zc);
      c.rotation.z=0; c.visible=true;
      c.userData.role='cartTray'; c.userData.cy=yy; c.userData.cart=ct; c.userData.stack=tag;
      c.traverse(o=>{ if(o.isMesh) o.userData.role='cartTray'; });
      if(skirt){   // 堆叠层: 盘底加一圈浅色裙边 (550×385×1.6), 否则 6 层贴死看不出层数
        const sk=new THREE.Mesh(new THREE.BoxGeometry(550,385,1.6),
          new THREE.MeshStandardMaterial({color:0xb9c4cf, roughness:.55, metalness:.25}));
        sk.position.set(0,0,-5+0.8); sk.userData.role='cartTray'; c.add(sk);
      }
      ct.group.add(c);
      return c;
    };
    if(CART2 && !CART2.hidden){
      CART2.trays={};
      CART2.trays.R=addTray(CART2,-300,TT/2,'R');
      CART2.trays.L=addTray(CART2, 300,TT/2,'L');
    }
    if(CART3){
      CART3.trays={}; CART3.stack=[]; CART3.stacks={R:[],L:[]};
      /* 红车仅保留 R 侧 (世界 y=-50) 6 层空 tray 备料垛 (底→顶 z = 5,15,25,35,45,55);
         右侧 L 侧 (世界 y=+550, 画面右) 6 层 tray 已按要求删除.
         红车绕 Z 转了 180° ⇒ 局部 y=+300 才是世界 y=-50 (R 侧); 写死 -300 会把 R/L 搞反 */
      [[300,'R'],[-300,'L']].forEach(function(pair){
        const yy=pair[0], sd=pair[1];
        if(sd==='L'){ CART3.trays[sd]=null; return; }   // 右侧 tray 盘先全部删除
        for(let i=0;i<6;i++){
          const c=addTray(CART3,yy,TT/2+i*TT,'stack'+sd+i,true);
          CART3.stacks[sd].push(c);
        }
        CART3.trays[sd]=CART3.stacks[sd][CART3.stacks[sd].length-1];   // 最上层 = 当前可用盘
      });
      CART3.stack=CART3.stacks.R.slice();
    }
  }
}

/* ---------- 方盘 (space/pan 315×230×40) + 光模块 (8797 MOD30 同款, 绿拉环) ---------- */
const BUILD='__BUILD__';
try{ if(localStorage.getItem('zmax_fast_test')==='1') window.__FAST_MOTION=true; }catch(e){}   // 页面构建戳: 旧页面没有这行/时间不对 ⇒ 浏览器缓存了旧版, 必须 Ctrl+Shift+R
const PANS=[], MODS=[], PAN_IDX={}, PANBY_ID={};
{
  const pn=D.pan, md=D.module;
  if(pn && pn.spec){
    const sp=pn.spec, L=sp.L, W=sp.W, H=sp.H, wall=sp.wall, base=sp.floor;
    const tcy=(D.table.pos_mm||[650,250,0])[1];
    const FILL=(QS.get('fill')||(md&&md.fill_side)||'neg');   // neg=近端(画面左) / pos=远端 / both
    const cMat=new THREE.MeshStandardMaterial({color:0x232a33, roughness:.8});
    /* 盘壁半透: 模块是坐进盘腔里(顶面比盘口低 4mm), 不透的话任何斜视角都"看不见件", 只有空盘的样子 */
    const wMat=new THREE.MeshStandardMaterial({color:0x46525e, roughness:.72, transparent:true,
      opacity:0.34, depthWrite:false, side:THREE.DoubleSide});
const matMetal=new THREE.MeshStandardMaterial({color:0xcdd5dd, roughness:.35, metalness:.55});
    const matPlast=new THREE.MeshStandardMaterial({color:0x2b333d, roughness:.7});
    const matRing =new THREE.MeshStandardMaterial({color:0x3ff07a, roughness:.45, emissive:0x1fbf4a, emissiveIntensity:1.0});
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
      addM(L,wall,H,wMat, 0,(W-wall)/2,0);                     // ±Y 长边壁
      addM(L,wall,H,wMat, 0,-(W-wall)/2,0);
      addM(wall,W-2*wall,H,wMat, (L-wall)/2,0,0);              // ±X 短边壁
      addM(wall,W-2*wall,H,wMat, -(L-wall)/2,0,0);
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
  arm.pts=pts;                                     // 腕部相机取姿用 (tool0/tool1)
  arm.tcpMesh.position.copy(tcp);
  const dir=new THREE.Vector3().subVectors(tcp, pts[pts.length-2]).normalize();
  arm.tcp=[tcp.x,tcp.y,tcp.z];
  if(arm.mod){          // 末端吸盘+模块: 只跟 TCP 位置, 姿态固定世界系(吸嘴竖直⊥模块, 模块平放∥绿色模块)
    arm.mod.position.copy(tcp);
  }
  if(window.__MARVIN_FOLLOW) window.__MARVIN_FOLLOW(arm);   // marvin 变体: M6S 臂跟随旧臂 TCP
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
  // ---- 末端执行器 ----
  //   右手 (R): Festo OVEH-10 + 1×VAS-15 单吸盘 (真值同 /space/ee)
  //   左手 (L): /space/ee4 4 吸盘并列模组: 法兰⌀63 + OVEH-10-H 107.3×50×49.6 +
  //            歧管条 150(Y)×30(X)×14 + 4×(20Y×24X×18) 滑块 + 4×VAS-15;
  //            4 杯沿 Y 等距 (±p/2, ±3p/2), 场景内间距可调 (标称 26–40, 实物方盘 24.58 时下限放到 24.0)
  const FL=12, FLD=63;                         // 法兰 ⌀63×12
  const matSteel=new THREE.MeshStandardMaterial({color:0x9aa6b2,metalness:.5,roughness:.4});
  const matBody =new THREE.MeshStandardMaterial({color:0x2a333f,roughness:.6,metalness:.15});
  const matRub  =new THREE.MeshStandardMaterial({color:0x1b2229,roughness:.85});
  if(name==='L'){
    const OVL=107.3, OVW=50, OVH=49.6;
    const BARL=150, BARW=30, BARH=14, BLKW=20, BLKD=24, BLKH=18, BBL=8;
    const CUPD=15, CUPL=20;
    const Z_FL=-FL, Z_BOT=Z_FL-OVH, Z_BAR=Z_BOT-BARH, Z_BLK=Z_BAR-BBL, Z_CUP=Z_BAR-CUPL;
    const MOUTH=-Z_CUP;                        // 法兰→吸盘唇口 = 95.6
    const mf=new THREE.Group(); scene.add(mf);
    const fl=new THREE.Mesh(new THREE.CylinderGeometry(FLD/2,FLD/2,FL,32),matSteel);
    fl.rotation.x=Math.PI/2; fl.position.set(0,0,-FL/2); mf.add(fl);
    const ov=new THREE.Mesh(new THREE.BoxGeometry(OVL,OVW,OVH),matBody);
    ov.position.set(0,0,Z_FL-OVH/2); mf.add(ov);
    const disp=new THREE.Mesh(new THREE.BoxGeometry(1.4,26,18),
      new THREE.MeshStandardMaterial({color:0x0f151b,roughness:.9}));
    disp.position.set(OVL/2+0.7,0,Z_FL-OVH/2+3); mf.add(disp);
    const bar=new THREE.Mesh(new THREE.BoxGeometry(BARW,BARL,BARH),matSteel);
    bar.position.set(0,0,(Z_BOT+Z_BAR)/2); mf.add(bar);
    const cups=[], ks=[-1.5,-0.5,0.5,1.5];
    for(let i=0;i<4;i++){
      const g=new THREE.Group(); mf.add(g); cups.push(g);
      const sl=new THREE.Mesh(new THREE.BoxGeometry(BLKD,BLKW,BLKH),matSteel);
      sl.position.set(0,0,(Z_BLK+Z_BAR+10)/2); g.add(sl);
      const th=new THREE.Mesh(new THREE.CylinderGeometry(4.8,4.8,5,14),matSteel);
      th.rotation.x=Math.PI/2; th.position.set(0,0,Z_BLK+2.5); g.add(th);
      const CUPH=Z_BLK-Z_CUP;                // 12mm 露出杯高
      const cup=new THREE.Mesh(new THREE.CylinderGeometry(CUPD/2*0.55,CUPD/2,CUPH,24),matRub);
      cup.rotation.x=Math.PI/2; cup.position.set(0,0,(Z_BLK+Z_CUP)/2); g.add(cup);
    }
    arm.mod=mf; arm.mouth=-MOUTH; arm.ee4=true; arm.pitch=35;
    arm._ee4={cups:cups, ks:ks};
    arm.setPitch=function(p){
      p=Number(p); if(!isFinite(p)) p=35;
      p=Math.max(24.0,Math.min(40.0,p));
      arm.pitch=p;
      cups.forEach((g,i)=>{ g.position.y=ks[i]*p; });
      return p;
    };
    arm.setPitch(35);
  } else {
  const OVL=107.3, OVW=50, OVH=49.6;           // OVEH
  const CUPT=8, CUPL=20, CUPD=15;              // VAS-15: 螺纹 8 / 总长 20 / 杯 ⌀15
  const MOUTH=FL+OVH+CUPL;                     // 盘口(吸嘴端面)离 TCP = 81.6
  const mf=new THREE.Group(); scene.add(mf);   // 世界对齐(吸嘴永远竖直)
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
  }
  ARM_PTS.push(arm); updateArm(arm);
  return arm;
}
const ARMS = {};
window.__TSC=window.__TSC||{};
window.__TSC.setArmHome=(qdeg)=>{                       // 自测: 现场改待机位看效果
  const q=qdeg.map(v=>v*Math.PI/180);
  ['R','L'].forEach(k=>{ const a=ARMS[k]; if(a){ a.q=q.slice(); a.q0=q.slice(); updateArm(a); } });
  if(typeof draw==='function') draw();
  return 'ok';
};
if(D.arms && D.arms.ok && D.arms.arms){
  for(const k of ['R','L']){
    const a=D.arms.arms[k]; if(!a) continue;
    ARMS[k]=buildArm(k, a.q_rad, a.base_mm);
  }
}
/* ════════ Marvin Pro 机器人替换 (单 tray 盘场景副本 scene_marvin) ═════════════
   参考 /space/marvinpro 三视图同一套几何口径: 底盘 600×800 无箱体 (去 680 箱体) +
   中央基座/立柱/颈/头 + 前/后视 Gemini 335 + 侧视 Gemini 305 ×2 (下俯35°) +
   Marvin M6S CCS-809 双臂 (URDF/STL 真实网格, 7-DOF×2, 自然前伸下探姿态, 肩关节内嵌立柱).
   世界落位: 机器人中心 [0,250] (原黑色小车同位置), 地面 z=-750 (总高 1500 → 头顶 z=750). */
/* ════════ Marvin Pro / M6S CCS-809 3D 双臂: 实时 FK + IK 跟随旧臂 TCP (marvin 变体可摆盘) ════════ */
const MV_S4=new THREE.Matrix4().makeScale(1000,1000,1000);   // STL 米 → 场景 mm
const MV_QDOWN=new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(
  new THREE.Vector3(1,0,0), new THREE.Vector3(0,-1,0), new THREE.Vector3(0,0,-1)));
const MV_LIM=[[-3.1067,3.1067],[-2.0944,2.0944],[-3.1067,3.1067],[-2.5307,1.0472],[-3.1067,3.1067],[-1.0472,1.0472],[-1.5708,1.5708]];
const MV_ROT_W=25;
function mvM4(a){ return new THREE.Matrix4().fromArray(a); }
function mvRotZ(q){ return new THREE.Matrix4().makeRotationZ(q); }
function mvCompute(rig,q){
  const ch=rig.chain;
  let M=mvM4(ch.base).multiply(mvRotZ(q[0]));
  const fs=[M.clone()];
  for(let i=1;i<7;i++){
    M=M.clone().multiply(mvM4(ch.origins[i-1])).multiply(mvRotZ(q[i]));
    fs.push(M.clone());
  }
  const f7=fs[6];
  const m8=f7.clone().multiply(mvM4(ch.tail.part8));
  const m9=f7.clone().multiply(mvM4(ch.tail.part9));
  const m10=f7.clone().multiply(mvM4(ch.tail.part10));
  const tcp={M:m8,pos:new THREE.Vector3().setFromMatrixPosition(m8),
             quat:new THREE.Quaternion().setFromRotationMatrix(m8)};
  return {fs, parts:fs.concat([m8,m9,m10]), tcp};
}
function mvApply(rig){
  const r=mvCompute(rig,rig.q);
  rig.parts.forEach((mesh,i)=>{
    if(!mesh||!r.parts[i]) return;
    mesh.matrix.multiplyMatrices(MV_S4, r.parts[i]);
    mesh.matrixWorldNeedsUpdate=true;
  });
  mvPlaceTool(rig);
  return r;
}
/* ── 7轴 Marvin 臂 vs 翻转电机 实体碰撞检查 + 零空间避障 (2026-12-28 右臂碰翻转电机) ──
   障碍物 = 翻转电机各网格真实 AABB (排除 clampedModule); 臂 = 各部件 STL 采样点 (≤48 点/件);
   每帧求最小间隙 mvClearQ; <6mm 时沿 TCP 位置雅可比的零空间用间隙梯度推开 (只动肘/腕冗余, 不改变 TCP 目标)。*/
const MV_OBS=[]; const MV_OBS_T={t:0};
function mvRefreshObstacles(force){
  const now=performance.now();
  if(!force && MV_OBS.length && now-MV_OBS_T.t<400) return;
  MV_OBS_T.t=now; MV_OBS.length=0;
  try{
    if(typeof FLIP_UNITS==='undefined') return;
    /* 只把翻转电机的实体(低座 + 轴毂)当障碍, 与 6 轴规划器 RIGID 的 '翻转电机·低座/轴毂' 同口径;
       长叉/夹爪网格的 AABB 会把夹持位(模块中心)整个包住, 让 4 吸盘/单吸盘在 flip 夹持点永远"穿入",
       避障在那儿乱推; 而且大 AABB 会掩盖真正的电机碰撞. */
    FLIP_UNITS.forEach(u=>{
      if(!u || !u.axis) return;
      const ax=u.axis[0], ay=u.axis[1], az=u.axis[2];
      MV_OBS.push({m:u.id, n:'低座',
        lo:new THREE.Vector3(ax-181, ay-60, 0), hi:new THREE.Vector3(ax+16, ay+60, 151)});
      MV_OBS.push({m:u.id, n:'轴毂',
        lo:new THREE.Vector3(ax-13, ay-42, az-42), hi:new THREE.Vector3(ax+13, ay+42, az+42)});
    });
    /* 机器人自身躯干/头/基座 (局部 AABB, 转世界): 7轴零空间避障也避开身体, 防止右臂姿势别扭时手臂穿身体 */
    const ROB=(window.__TSC&&window.__TSC.marvinRobot)||null;
    if(ROB && ROB.position){
      const p=ROB.position;
      const addBox=(nm,x0,x1,y0,y1,z0,z1)=>{
        MV_OBS.push({m:'body', n:nm, body:true,
          lo:new THREE.Vector3(p.x+x0,p.y+y0,p.z+z0),
          hi:new THREE.Vector3(p.x+x1,p.y+y1,p.z+z1)});
      };
      /* 与 RIGID 的 '机器人·中央立柱/颈/头部' 同口径 (局部坐标): 立柱 z 300..1290 到肩, 颈/头在上 */
      addBox('base',  -100,100,-150,150, 100, 300);
      addBox('column', -75, 75,-100,100, 300,1290);
      addBox('neck',   -45, 45, -45, 45,1290,1370);
      addBox('head',   -90, 90,-150,150,1370,1570);
    }
  }catch(e){}
}
function mvSampleParts(rig){
  if(rig.samples) return rig.samples;
  const out=[];
  (rig.parts||[]).forEach((mesh,i)=>{
    if(!mesh || !mesh.visible || !mesh.geometry || !mesh.geometry.attributes || !mesh.geometry.attributes.position){ out[i]=null; return; }
    const pos=mesh.geometry.attributes.position; const n=pos.count; if(!n){ out[i]=null; return; }
    const step=Math.max(1, Math.floor(n/48)); const pts=[];
    for(let k=0;k<n;k+=step){ pts.push(pos.getX(k), pos.getY(k), pos.getZ(k)); }
    out[i]=new Float32Array(pts);
  });
  rig.samples=out; return out;
}
const _MV_ARM_R=[55,55,50,45,38,32,25,18];
const _MV_OTHER={R:'L',L:'R',right:'left',left:'right'};
function mvOtherArmSegs(rig){
  const rigs=window.__MARVIN||{}; const os=_MV_OTHER[rig.side]; const or=rigs[os];
  if(!or || !or.q) return null;
  const oc=mvCompute(or,or.q); const ow=[]; const rp=or.rob.position;
  for(let i=0;i<oc.parts.length;i++){
    const p=new THREE.Vector3().setFromMatrixPosition(oc.parts[i]);
    ow.push([p.x*1000+rp.x, p.y*1000+rp.y, p.z*1000+rp.z]);
  }
  return {pts:ow, side:os};
}
function mvPtsToSeg(px,py,pz, A, B){
  const ax=A[0],ay=A[1],az=A[2], bx=B[0],by=B[1],bz=B[2];
  const dx=bx-ax, dy=by-ay, dz=bz-az;
  const L2=dx*dx+dy*dy+dz*dz;
  let t=L2>1e-9 ? ((px-ax)*dx+(py-ay)*dy+(pz-az)*dz)/L2 : 0;
  t=Math.max(0,Math.min(1,t));
  return Math.hypot(px-(ax+dx*t), py-(ay+dy*t), pz-(az+dz*t));
}
function mvClearQ(rig,q){
  for(let j=0;j<7;j++) if(!isFinite(q[j])) return -1e6;
  mvRefreshObstacles();
  if(!MV_OBS.length) return 1e9;
  const r=mvCompute(rig,q); const smp=mvSampleParts(rig); const rp=rig.rob.position;
  let mn=1e9, mvWorst=null; const v=new THREE.Vector3();
  let armClr=1e9;
  const other=mvOtherArmSegs(rig);
  for(let i=0;i<smp.length;i++){
    const pts=smp[i]; if(!pts) continue;
    const M=r.parts[i]; if(!M) continue;
    for(let k=0;k<pts.length;k+=3){
      v.set(pts[k],pts[k+1],pts[k+2]).applyMatrix4(M).multiplyScalar(1000);
      const x=v.x+rp.x, y=v.y+rp.y, z=v.z+rp.z;
      for(let oi=0; oi<MV_OBS.length; oi++){
        const o=MV_OBS[oi];
        if(o.body && i<2) continue;   /* 基座/肩关节装在立柱上, 不对身体盒判"穿入" */
        let d;
        if(x>=o.lo.x&&x<=o.hi.x&&y>=o.lo.y&&y<=o.hi.y&&z>=o.lo.z&&z<=o.hi.z){
          d=-Math.min(x-o.lo.x,o.hi.x-x,y-o.lo.y,o.hi.y-y,z-o.lo.z,o.hi.z-z);   // 穿入深度 (负)
        } else {
          const qx=Math.min(Math.max(x,o.lo.x),o.hi.x), qy=Math.min(Math.max(y,o.lo.y),o.hi.y), qz=Math.min(Math.max(z,o.lo.z),o.hi.z);
          const dx=x-qx, dy=y-qy, dz=z-qz;
          d=Math.sqrt(dx*dx+dy*dy+dz*dz);
        }
        if(d<mn){ mn=d; mvWorst={part:i+1, box:(o.m||'')+':'+(o.n||''), d:+d.toFixed(1)}; }
      }
      if(other && other.pts && other.pts.length>=2){
        const ow=other.pts;
        for(let sgi=0; sgi+1<ow.length && sgi<7; sgi++){
          const A=ow[sgi], B=ow[sgi+1];
          /* 粗筛: 本点与两端点距离 */
          if(Math.abs(x-A[0])>400 && Math.abs(x-B[0])>400) continue;
          if(Math.abs(y-A[1])>400 && Math.abs(y-B[1])>400) continue;
          if(Math.abs(z-A[2])>400 && Math.abs(z-B[2])>400) continue;
          const d2=mvPtsToSeg(x,y,z,A,B)-_MV_ARM_R[sgi];
          if(d2<mn){ mn=d2; mvWorst={part:i+1, box:'arm:'+other.side, d:+d2.toFixed(1)}; }
          if(d2<armClr) armClr=d2;
        }
      }
    }
  }
  window.__MVWORST=mvWorst;
  rig._armClr=armClr;
  return mn;
}
function mvJ6(rig,q){
  const r0=mvCompute(rig,q); const eps=1e-3;
  const J=Array.from({length:6},()=>new Array(7).fill(0));
  for(let j=0;j<7;j++){
    const qp=q.slice(); qp[j]+=eps;
    const r1=mvCompute(rig,qp);
    const dp=r1.tcp.pos.clone().sub(r0.tcp.pos).multiplyScalar(1000/eps);
    const dq=r1.tcp.quat.clone().multiply(r0.tcp.quat.clone().invert());
    let w=dq.w,x=dq.x,y=dq.y,z=dq.z; if(w<0){w=-w;x=-x;y=-y;z=-z;}
    const ang=2*Math.acos(Math.min(1,Math.max(-1,w))); const sn=Math.sqrt(Math.max(0,1-w*w));
    let rv; if(sn<1e-7) rv=[2*x,2*y,2*z]; else { const kk=ang/sn; rv=[x*kk,y*kk,z*kk]; }
    J[0][j]=dp.x; J[1][j]=dp.y; J[2][j]=dp.z;
    J[3][j]=rv[0]*MV_ROT_W/eps; J[4][j]=rv[1]*MV_ROT_W/eps; J[5][j]=rv[2]*MV_ROT_W/eps;
  }
  return J;
}
/* 6x7 J 的 1 维零空间(第7轴冗余)单位向量 */
function mvNullVec(J){
  const A=Array.from({length:6},()=>new Array(6).fill(0));
  for(let a=0;a<6;a++) for(let b=0;b<6;b++){
    let acc=0; for(let j=0;j<7;j++) acc+=J[a][j]*J[b][j];
    A[a][b]=acc+(a===b?1e-6*1e3:0);
  }
  const rhs=new Array(6); for(let a=0;a<6;a++) rhs[a]=J[a][6];
  const y=mvSolveLin(A,rhs,6);
  for(let a=0;a<6;a++) if(!isFinite(y[a])) return null;
  const n=new Array(7);
  for(let j=0;j<7;j++){
    let acc=0; for(let a=0;a<6;a++) acc+=J[a][j]*y[a];
    n[j]=(j===6?1:0)-acc;
    if(!isFinite(n[j])) return null;
  }
  let nn=0; for(let j=0;j<7;j++) nn+=n[j]*n[j]; nn=Math.sqrt(nn);
  if(!isFinite(nn) || nn<1e-9) return null;
  return n.map(v=>v/nn);
}
function mvAvoidQ(rig,q,tgt){
  const st=window.__MVST;
  let clr=1e9;
  try{ clr=mvClearQ(rig,q); }catch(e){ return q; }
  if(st) st.clr=+clr.toFixed(1);
  if(clr>=20.0) return q;
  const now=performance.now();
  let bestQ=q.slice(), bestC=clr;
  /* ① 零空间(1维冗余)线搜索: 保持 TCP 不动, 沿第7轴冗余方向把撞点推出去
     反复用 IK 投影回目标姿态, 逐步增大间隙 (间隙函数是 min(AABB 距离), 梯度不光滑, 线搜索更稳) */
  try{
    for(let round=0; round<3; round++){
      if(bestC>=18.0) break;
      const J=mvJ6(rig,bestQ); const n=mvNullVec(J); if(!n) break;
      let improved=false;
      for(const sgn of [1,-1]){
        let cur=bestQ.slice(), curC=bestC;
        for(const step of [0.12,0.25,0.4,0.6,0.85]){
          let trial=cur.map((v,j)=>Math.max(MV_LIM[j][0],Math.min(MV_LIM[j][1], v+sgn*n[j]*step)));
          trial=mvSolveIK(rig,tgt.slice(),trial,18);
          const er=mvErrFor(rig,trial,tgt);
          if(er.perr>1.2 || er.rerr>0.05) continue;
          const cc=mvClearQ(rig,trial);
          if(!isFinite(cc) || cc>1e8) continue;
          if(cc>curC+0.3){ cur=trial; curC=cc; improved=true; }
        }
        if(curC>bestC){ bestQ=cur; bestC=curC; }
      }
      if(!improved) break;
    }
  }catch(e){}
  if(bestC>=18.0){ if(st) st.clr=+bestC.toFixed(1); return bestQ; }
  /* ② 换支候选 (节流: 较重, 120ms 最多一次): 同 TCP 下 j1/j3/j5/j6/j7 大偏移后可接受更大幅度的关节变化, 只要 TCP 误差≤1.5mm */
  if(!rig._avT || now-rig._avT>120){
    rig._avT=now;
    try{
      for(const pr of [[0,0.7],[2,0.7],[4,0.6],[5,0.8],[6,0.9],[3,0.5]]){
        for(const sg of [1,-1]){
          let qs=q.slice(); const j=pr[0];
          qs[j]=Math.min(MV_LIM[j][1],Math.max(MV_LIM[j][0],qs[j]+sg*pr[1]));
          qs=mvSolveIK(rig,tgt.slice(),qs,22);
          const er=mvErrFor(rig,qs,tgt);
          if(er.perr>1.5 || er.rerr>0.06) continue;
          const cc=mvClearQ(rig,qs);
          if(!isFinite(cc) || cc>1e8) continue;
          if(cc>bestC+1.0){ bestQ=qs; bestC=cc; }
          if(bestC>=18.0) break;
        }
        if(bestC>=18.0) break;
      }
    }catch(e){}
  }
  if(bestC>=18.0){ if(st) st.clr=+bestC.toFixed(1); return bestQ; }
  /* ③ 零空间梯度兜底: 中心差分求间隙梯度, 迭代 8 次, 接受前校验 TCP 位置误差≤1.2mm */
  for(let it=0; it<8; it++){
    if(bestC>=18.0) break;
    const J=mvJ6(rig,bestQ); const n=mvNullVec(J); if(!n) break;
    const g=new Array(7).fill(0);
    const dlt=0.05;
    for(let j=0;j<7;j++){
      const qp=bestQ.slice(); qp[j]=Math.min(MV_LIM[j][1],qp[j]+dlt*Math.abs(n[j]||1));
      const qm=bestQ.slice(); qm[j]=Math.max(MV_LIM[j][0],qm[j]-dlt*Math.abs(n[j]||1));
      const cp=mvClearQ(rig,qp), cm=mvClearQ(rig,qm);
      g[j]=(cp-cm);
    }
    let proj=0; for(let j=0;j<7;j++) proj+=g[j]*n[j];
    const sgn=proj>=0?1:-1;
    let q2=bestQ.map((v,j)=>Math.max(MV_LIM[j][0],Math.min(MV_LIM[j][1], v+sgn*n[j]*0.12)));
    q2=mvSolveIK(rig,tgt.slice(),q2,14);
    let _fin=true; for(let j=0;j<7;j++) if(!isFinite(q2[j])) _fin=false;
    if(!_fin) break;
    { const er=mvErrFor(rig,q2,tgt); if(!isFinite(er.perr) || er.perr>1.2 || er.rerr>0.05) break; }
    const c3=mvClearQ(rig,q2);
    if(!isFinite(c3) || c3>1e8) break;
    if(c3>bestC+0.2){ bestQ=q2; bestC=c3; } else break;
  }
  if(st) st.clr=+bestC.toFixed(1);
  return bestQ;
}
window.__MVCOL={clear:mvClearQ, obst:mvRefreshObstacles, avoid:mvAvoidQ};
function mvSolveLin(A,b,n){
  const M=A.map((row,i)=>row.slice().concat([b[i]]));
  for(let c=0;c<n;c++){
    let piv=c;
    for(let r=c+1;r<n;r++) if(Math.abs(M[r][c])>Math.abs(M[piv][c])) piv=r;
    if(piv!==c){ const t=M[c]; M[c]=M[piv]; M[piv]=t; }
    const d=M[c][c];
    if(!isFinite(d) || Math.abs(d)<1e-14) continue;
    for(let k=c;k<=n;k++) M[c][k]/=d;
    for(let r=0;r<n;r++){
      if(r===c) continue;
      const f=M[r][c]; if(!f) continue;
      for(let k=c;k<=n;k++) M[r][k]-=f*M[c][k];
    }
  }
  return M.map(row=>{ const v=row[n]; return isFinite(v)?v:0; });
}
function mvErr(rig,q,target){
  const r=mvCompute(rig,q);
  const ep=target.clone().sub(r.tcp.pos).multiplyScalar(1000);
  const qe=MV_QDOWN.clone().multiply(r.tcp.quat.clone().invert());
  let w=qe.w,x=qe.x,y=qe.y,z=qe.z; if(w<0){w=-w;x=-x;y=-y;z=-z;}
  const ang=2*Math.acos(Math.min(1,Math.max(-1,w)));
  const sn=Math.sqrt(Math.max(0,1-w*w));
  let rv;
  if(sn<1e-6) rv=[2*x,2*y,2*z]; else { const k=ang/sn; rv=[x*k,y*k,z*k]; }
  const ew=[rv[0]*MV_ROT_W,rv[1]*MV_ROT_W,rv[2]*MV_ROT_W];
  const e=[ep.x,ep.y,ep.z,ew[0],ew[1],ew[2]];
  let cost=0; for(let i=0;i<6;i++) cost+=e[i]*e[i];
  return {r,e,cost,perr:ep.length(),rerr:Math.hypot(rv[0],rv[1],rv[2])};
}
function mvSolveIK(rig,targetMM,qStart,iters){
  const target=new THREE.Vector3(targetMM[0]/1000,targetMM[1]/1000,targetMM[2]/1000);
  let q=qStart.slice();
  const eps=1e-3;
  let lam=0.30;
  for(let it=0;it<iters;it++){
    const cur=mvErr(rig,q,target);
    if(cur.perr<1.0 && cur.rerr<0.02) break;
    const J=Array.from({length:6},()=>new Array(7).fill(0));
    for(let j=0;j<7;j++){
      const qp=q.slice(); qp[j]+=eps;
      const fp=mvCompute(rig,qp);
      const dp=fp.tcp.pos.clone().sub(cur.r.tcp.pos).multiplyScalar(1000/eps);
      const dq=fp.tcp.quat.clone().multiply(cur.r.tcp.quat.clone().invert());
      let dw=dq.w,dx=dq.x,dy=dq.y,dz=dq.z; if(dw<0){dw=-dw;dx=-dx;dy=-dy;dz=-dz;}
      const da=2*Math.acos(Math.min(1,Math.max(-1,dw)));
      const ds=Math.sqrt(Math.max(0,1-dw*dw));
      let dxr,dyr,dzr;
      if(ds<1e-7){ dxr=2*dx; dyr=2*dy; dzr=2*dz; }
      else { const kk=da/ds; dxr=dx*kk; dyr=dy*kk; dzr=dz*kk; }
      J[0][j]=dp.x; J[1][j]=dp.y; J[2][j]=dp.z;
      J[3][j]=dxr*MV_ROT_W/eps; J[4][j]=dyr*MV_ROT_W/eps; J[5][j]=dzr*MV_ROT_W/eps;
    }
    let accepted=false;
    for(let tries=0;tries<6;tries++){
      const A=Array.from({length:6},()=>new Array(6).fill(0));
      for(let r1=0;r1<6;r1++) for(let c=0;c<6;c++){
        let s=0; for(let j=0;j<7;j++) s+=J[r1][j]*J[c][j];
        A[r1][c]=s + (r1===c ? lam*(r1<3?1.0:0.15) : 0);
      }
      const yv=mvSolveLin(A,cur.e,6);
      let maxStep=0; const dq=[];
      for(let j=0;j<7;j++){ let s=0; for(let r1=0;r1<6;r1++) s+=J[r1][j]*yv[r1]; dq[j]=s; maxStep=Math.max(maxStep,Math.abs(s)); }
      const cap=(it<2 && iters>20)?0.6:0.35;
      const sc=maxStep>cap?cap/maxStep:1;
      const q2=q.map((v,j)=>Math.max(MV_LIM[j][0],Math.min(MV_LIM[j][1],v+dq[j]*sc)));
      const nxt=mvErr(rig,q2,target);
      if(nxt.cost<cur.cost){
        q=q2; lam=Math.max(lam*0.45,1e-5); accepted=true; break;
      }
      lam*=5.0;
    }
    if(!accepted) break;
  }
  return q;
}
window.__MVDBG={compute:mvCompute,solve:mvSolveIK,apply:mvApply,rest:mvRestTarget,err:mvErr,clear:mvClearQ,avoid:mvAvoidQ,obst:mvRefreshObstacles};
function mvRestTarget(side){
  return [420, side==='left'?300:-300, 930];
}
function mvSeedQ(side){
  const poseDeg=(MARVIN_GEOM.pose&&(side==='left'?MARVIN_GEOM.pose.left_deg:MARVIN_GEOM.pose.right_deg))||[];
  return poseDeg.length===7?poseDeg.map(d=>d*Math.PI/180):null;
}
function mvErrFor(rig,q,tgt){
  return mvErr(rig,q,new THREE.Vector3(tgt[0]/1000,tgt[1]/1000,tgt[2]/1000));
}
function mvClampTarget(t,side){
  const shY=(side==='left'?1:-1)*145.5, shZ=1290;
  let dx=t[0], dy=t[1]-shY, dz=t[2]-shZ;
  let hr=Math.hypot(dx,dy);
  if(hr<300){ const k=300/(hr||1); dx*=k; dy*=k; }
  let d=Math.hypot(dx,dy,dz);
  if(d>824){ const k=824/d; dx*=k; dy*=k; dz*=k; }
  return [dx, dy+shY, shZ+dz];
}
const MV_TOOL_MOUNT_DOWN=0.0;   // M6S 末端法兰面 = TCP 帧所在平面 (Link7 腕部端面); ee/ee4 吸盘法兰顶面直接贴装于此, 中间无缝
/* 末端吸盘(单吸盘/4吸盘)直接装到 M6S 末端法兰: 工具组原点=法兰顶面, 唇口在其下 -tool.mouth.
   旧臂仍作运动学真值源, 其 arm.mouth 随所装工具同步(单 81.6 / 4吸 95.6);
   令 M6S TCP 帧 = 旧 TCP, 则工具法兰面 = 旧臂法兰面/旧 TCP, 吸盘唇口 = 旧吸盘唇口, 按旧轨迹精确对位.
   注: Link8 的 63mm 是腕侧相机/支架偏置, 不是中心法兰面; 法兰在 TCP 平面. */
function mvTargetLocal(oldArm,rob,side){
  const p=oldArm.tcp, rp=rob.position;
  return [p[0]-rp.x, p[1]-rp.y, p[2]-rp.z];
}
/* 将当前所装工具组贴到 M6S 腕部法兰 (世界朝下, 与 scene_single 末端姿态一致) */
function mvPlaceTool(rig){
  const oa=rig&&rig.oldArm; if(!oa || !oa.mod) return;
  const r=mvCompute(rig,rig.q);
  const tp=new THREE.Vector3().setFromMatrixPosition(r.tcp.M);
  oa.mod.visible=true;
  const _wx=rig.rob.position.x+tp.x*1000, _wy=rig.rob.position.y+tp.y*1000,
        _wz=rig.rob.position.z+tp.z*1000-MV_TOOL_MOUNT_DOWN;
  oa.mod.position.set(_wx,_wy,_wz);
  oa.mod.rotation.set(0,0,0);
  oa.dispTcp=[_wx,_wy,_wz];   /* 显示层真实 TCP(=7轴IK解 & 工具法兰); 被搬运件必须粘在这个帧上, 不能粘在规划真值 TCP 上 */
}
window.__MARVIN_FOLLOW=function(oldArm){
  /* 7轴 Marvin 臂 = 旧臂 TCP 的连续数值 IK 跟随。
     关键: IK 追的不是"当前真实目标"(每帧可跳几十毫米→IK 解成块蹦),
     而是一个限速虚拟目标 rig.tgtF (≤1500mm/s 平滑追真实目标) ⇒ 每拍目标增量都很小,
     IK 热启动 6 次迭代必收敛在同一分支, 视觉全程连续, 不跳、不回初始点。 */
  const rigs=window.__MARVIN; if(!rigs) return;
  const rig=rigs[oldArm.name]; if(!rig || !oldArm.tcp) return;
  rig.oldArm=oldArm;
  mvPlaceTool(rig);
  const real=mvClampTarget(mvTargetLocal(oldArm, rig.rob, rig.side), rig.side);
  const now=performance.now();
  const dt=Math.min(0.05, Math.max(0.004, (now-(rig.tPrev||now))/1000));
  rig.tPrev=now;
  if(!rig.tgtF) rig.tgtF=real.slice();
  let dx=real[0]-rig.tgtF[0], dy=real[1]-rig.tgtF[1], dz=real[2]-rig.tgtF[2];
  const dd=Math.hypot(dx,dy,dz), lim=4000*dt;   /* 跟随限速抬到 4m/s (> 轨迹峰值): 不再人为滞后 */
  if(dd>lim && dd>1e-6){ const k=lim/dd; rig.tgtF[0]+=dx*k; rig.tgtF[1]+=dy*k; rig.tgtF[2]+=dz*k; }
  else { rig.tgtF[0]=real[0]; rig.tgtF[1]=real[1]; rig.tgtF[2]=real[2]; }
  const tgt=rig.tgtF;
  if(rig.last && rig.lastT && now-rig.lastT<8){ try{ mvPlaceTool(rig); }catch(e){} return; }
  const dLast=rig.last?Math.hypot(tgt[0]-rig.last[0],tgt[1]-rig.last[1],tgt[2]-rig.last[2]):1e9;
  if(dLast<0.03 && rig.lastT && now-rig.lastT<40){
    /* 只有上一解已收敛才省迭代; 否则继续迭代收敛(否则停顿点会残留上一帧滞后, 释放时模块悬空掉盘) */
    if(rig.lastPe!=null && rig.lastPe<0.3 && (rig.lastRe==null || rig.lastRe<0.015)){ try{ mvPlaceTool(rig); }catch(e){} return; }
  }
  rig.last=tgt.slice(); rig.lastT=now;
  const _t=performance.now();
  let q=mvSolveIK(rig,tgt,rig.q,8);
  let e=mvErrFor(rig,q,tgt);
  let fb=0;
  if(e.perr>2.0 || e.rerr>0.02){
    fb=1;
    q=mvSolveIK(rig,tgt,q,12); e=mvErrFor(rig,q,tgt);
    if(e.perr>5.0 || e.rerr>0.04){ q=mvSolveIK(rig,tgt,q,24); e=mvErrFor(rig,q,tgt); }
  }
  /* 连续性闸: 单次更新任一关节变化 ≤0.5rad; 超了等比缩, 下一帧继续追 — 只慢不跳 */
  let _md=0; for(let j=0;j<7;j++) _md=Math.max(_md,Math.abs(q[j]-rig.q[j]));
  let snap=0;
  if(_md>0.25){ snap=1; const kk=0.25/_md; const base=rig.q.slice(); q=base.map(function(v,j){ return v+(q[j]-v)*kk; }); }
  { let _ok=Array.isArray(q)&&q.length===7; if(_ok) for(let j=0;j<7;j++) if(!isFinite(q[j])) _ok=false;
    if(!_ok && rig.q && rig.q.length===7) q=rig.q.slice(); }
  q=mvAvoidQ(rig,q,tgt);
  { let _ok=Array.isArray(q)&&q.length===7; if(_ok) for(let j=0;j<7;j++) if(!isFinite(q[j])) _ok=false;
    if(!_ok && rig.q && rig.q.length===7) q=rig.q.slice(); }
  /* 目标基本静止时多迭代把残余毫米级误差收干净(取/放/翻面暂停点): 显示工具与真值 TCP 对齐, 模块不瞬移 */
  if(dd<0.05){
    const e2=mvErrFor(rig,q,tgt);
    if(e2.perr>0.25 || e2.rerr>0.01){
      const q2=mvSolveIK(rig,tgt,q,40);
      const e3=mvErrFor(rig,q2,tgt);
      if(e3.perr<e2.perr) { q=q2; }
    }
  }
  /* 双臂互撞硬保护: 本帧解算后的最小间隙(含另一条臂)比上一帧更差且 <8mm → 保持上一帧姿态等对方让开;
     连续卡住超过 1.2s 就放行(避免两侧互等死锁) */
  try{
    if(rig._prevClr!=null){
      const cNew=mvClearQ(rig,q), cOld=rig._prevClr;
      if(cNew<8 && cNew<cOld-0.2){
        const nowMs=performance.now();
        if(!rig._holdT || nowMs-rig._holdT>1200){ rig._holdT=nowMs; }
        if(nowMs-rig._holdT<=1200){ q=rig.q.slice(); }
      } else { rig._holdT=0; }
    }
    rig._prevClr=mvClearQ(rig,q);
  }catch(e){}
  rig.q=q;
  mvApply(rig);
  /* 关键: 解完立刻按当前 rig.q 重摆工具 → oa.dispTcp 是当前帧 FK, 不再落后一帧(慢帧时曾落后~90mm 导致悬空释放) */
  try{ mvPlaceTool(rig); }catch(e){}
  let _ee={perr:0,rerr:0};
  try{
    window.__MVS2=window.__MVS2||{R:null,L:null};
    const _oa=rig.oldArm;
    let gap=null;
    if(_oa && _oa.dispTcp && _oa.tcp){
      gap=+Math.sqrt(Math.pow(_oa.dispTcp[0]-_oa.tcp[0],2)+Math.pow(_oa.dispTcp[1]-_oa.tcp[1],2)+Math.pow(_oa.dispTcp[2]-_oa.tcp[2],2)).toFixed(2);
    }
    _ee=mvErrFor(rig,q,tgt);
    window.__MVS2[rig.side]={pe:+_ee.perr.toFixed(2), re:+_ee.rerr.toFixed(3), fb:fb, snap:snap, gap:gap,
      clr:(window.__MVST&&window.__MVST.clr!=null)?window.__MVST.clr:null,
      aa:(rig._armClr!=null&&rig._armClr<1e8)?+rig._armClr.toFixed(1):null,
      worst:(window.__MVWORST||null)};
  }catch(e){}
  rig.lastPe=+_ee.perr; rig.lastRe=+_ee.rerr;
  const st=window.__MVST=window.__MVST||{n:0,fb:0,ms:0,snap:0};
  st.n++; if(fb) st.fb++; if(snap) st.snap++; st.ms+=(performance.now()-_t);
  st.pe=+e.perr.toFixed(1); st.re=+e.rerr.toFixed(3);
};

/* ─────────── Marvin Pro 机器人 (CCS-809 双臂 · 最新 /space/marvinpro 外形) ─────────── */
async function buildMarvinRobot(){
  const ROB = new THREE.Group(); ROB.name='marvin_robot'; ROB.position.set(80,250,-750);
  const MM={
    plate: new THREE.MeshStandardMaterial({color:0x31404f, roughness:.55, metalness:.25}),
    shell: new THREE.MeshStandardMaterial({color:0xeef2f6, roughness:.5, metalness:.12}),
    shell2: new THREE.MeshStandardMaterial({color:0xdde4ec, roughness:.55, metalness:.12}),
    joint: new THREE.MeshStandardMaterial({color:0x2b3441, roughness:.55, metalness:.25}),
    cam:   new THREE.MeshStandardMaterial({color:0x1b2732, roughness:.6, metalness:.2}),
    lens:  new THREE.MeshStandardMaterial({color:0x0a1219, roughness:.35, metalness:.5}),
    cyan:  new THREE.MeshStandardMaterial({color:0x38bdf8, emissive:0x0b7f8b, emissiveIntensity:.55, roughness:.4}),
    steel: new THREE.MeshStandardMaterial({color:0x9aa6b2, roughness:.45, metalness:.4}),
    pad:   new THREE.MeshStandardMaterial({color:0x28313c, roughness:.7, metalness:.2}),
    edge:  new THREE.LineBasicMaterial({color:0x8b98a6}),
    wheelDash: new THREE.LineDashedMaterial({color:0x9aa6b2, dashSize:16, gapSize:12, transparent:true, opacity:.85})
  };
  const bx=(x0,x1,y0,y1,z0,z1,mat,edges)=>{
    const m=box(x1-x0, y1-y0, z1-z0, mat);
    m.position.set((x0+x1)/2,(y0+y1)/2,(z0+z1)/2); ROB.add(m);
    if(edges){
      const eg=new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry), MM.edge);
      eg.position.copy(m.position); ROB.add(eg);
    }
    return m;
  };
  const cylX=(r,len,x,y,z,mat)=>{ const m=new THREE.Mesh(new THREE.CylinderGeometry(r,r,len,20),mat);
    m.rotation.z=Math.PI/2; m.position.set(x,y,z); ROB.add(m); return m; };
  const cylY=(r,len,x,y,z,mat)=>{ const m=new THREE.Mesh(new THREE.CylinderGeometry(r,r,len,20),mat);
    m.position.set(x,y,z); ROB.add(m); return m; };
  /* 固定立柱 ×4 (固定式底盘: x=±330, y=±365, 落地到 z=165) */
  [[-330,-365],[330,-365],[-330,365],[330,365]].forEach(([xx,yy])=>{
    bx(xx-42,xx+42,yy-42,yy+42,0,14,MM.pad,true);
    bx(xx-20,xx+20,yy-20,yy+20,14,165,MM.steel,true);
    bx(xx-32,xx+32,yy-32,yy+32,132,160,MM.shell2,true);
  });
  /* 四轮 (虚线示意, 不落地) */
  const addDashWheel=(x,y,z,r)=>{
    const pts=[]; const N=48;
    for(let i=0;i<=N;i++){ const t=i/N*Math.PI*2; pts.push(new THREE.Vector3(x, y+r*Math.cos(t), z+r*Math.sin(t))); }
    const geo=new THREE.BufferGeometry().setFromPoints(pts);
    const ln=new THREE.Line(geo, MM.wheelDash); ln.computeLineDistances(); ROB.add(ln);
    const pts2=[]; const R2=r*0.40;
    for(let i=0;i<=N;i++){ const t=i/N*Math.PI*2; pts2.push(new THREE.Vector3(x, y+R2*Math.cos(t), z+R2*Math.sin(t))); }
    const ln2=new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts2), MM.wheelDash);
    ln2.computeLineDistances(); ROB.add(ln2);
  };
  [[-250,-280],[-250,280],[250,-280],[250,280]].forEach(([xx,yy])=>addDashWheel(xx,yy,75,75));
  /* 底盘 600×800×70 (z 150..220, 无箱体) */
  bx(-300,300,-400,400,150,220,MM.plate,true);
  /* 中央基座 / 立柱 / 颈 / 方型头: 全部与底盘中心同轴 x=0 (前后对称); 总高 1570, 相机高 1500 */
  bx(-100,100,-150,150,220,300,MM.shell2,true);
  bx(-75,75,-100,100,300,1290,MM.shell,true);
  /* 外露肩关节 ×2: 连接点中线 x=0 (与身体前后对称), 高度 z=1290 (立柱顶=脖颈交界) */
  [1,-1].forEach(sg=>{
    const ya=Math.min(sg*95,sg*145.5), yb=Math.max(sg*95,sg*145.5);
    bx(-30,30,ya,yb,1252,1328,MM.shell2,true);
    cylY(56,14,0,sg*103,1290,MM.shell2);
    cylY(42,84,0,sg*146,1290,MM.joint);
    cylY(26,88,0,sg*146,1290,MM.steel);
    cylY(10,92,0,sg*146,1290,MM.cyan);
  });
  bx(-45,45,-45,45,1290,1370,MM.joint,false);
  bx(-90,90,-150,150,1370,1570,MM.shell,true);
  /* 方型头前后对称黑端面 (各 0.8mm 薄板) */
  bx(90,90.8,-139,139,1384,1556,MM.cam,true);
  bx(-90.8,-90,-139,139,1384,1556,MM.cam,true);
  /* 相机外形同步 /space/marvinpro: 前/后视 Gemini 335 (90×25×30) + 侧视 Gemini 305 (42×42×23), 下俯 35° 可调 */
  const MV_P = 35*Math.PI/180;
  const cbox=(grp,x0,x1,y0,y1,z0,z1,mat,edges)=>{
    const m=box(x1-x0,y1-y0,z1-z0,mat);
    m.position.set((x0+x1)/2,(y0+y1)/2,(z0+z1)/2); grp.add(m);
    if(edges){ const eg=new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry), MM.edge); eg.position.copy(m.position); grp.add(eg); }
    return m;
  };
  const lensX=(grp,x,y,z,r,len,mat)=>{ const m=new THREE.Mesh(new THREE.CylinderGeometry(r,r,len||2,16),mat);
    m.rotation.z=Math.PI/2; m.position.set(x,y,z); grp.add(m); return m; };
  const camGrp=(pivot, build)=>{
    const g=new THREE.Group(); g.position.set(pivot[0],pivot[1],pivot[2]); build(g); ROB.add(g); return g;
  };
  const build335=(g,ptsDrop)=>{          // 局部 +X 朝镜头方向, 枢轴在原点
    cbox(g,0,10,-24,24,-18,18,MM.steel,false);          // 安装座 (枢轴支架)
    cbox(g,10,40,-45,45,-12.5,12.5,MM.cam,true);        // 相机本体 90×25×30
    [-25,25].forEach(yy=>{
      lensX(g,40.8,yy,0,7.0,2.2,MM.lens);
      lensX(g,41.6,yy,0,3.2,1.4,MM.cyan);
    });
    lensX(g,40.8,0,0,4.4,2.0,MM.lens);
    lensX(g,41.5,0,0,2.0,1.2,MM.cyan);
  };
  const build305=(g)=>{                  // 局部 +X 朝镜头方向 (朝 ±Y 外), 42×42×23
    cbox(g,0,8,-16,16,-16,16,MM.steel,false);
    cbox(g,8,31,-21,21,-21,21,MM.cam,true);
    [-9,9].forEach(yy=>{ lensX(g,31.8,yy,0,4.8,2.0,MM.lens); lensX(g,32.5,yy,0,2.0,1.2,MM.cyan); });
    lensX(g,31.8,0,0,2.4,1.6,MM.lens);
  };
  const _mcams={};
  _mcams.F=camGrp([90,0,1500], g=>{ build335(g); g.rotation.y = +MV_P; });             // 前视 Gemini 335 (+X, 下俯 35°)
  _mcams.B=camGrp([-90,0,1500], g=>{ build335(g);
    const p=MV_P, c=Math.cos(p), sn=Math.sin(p);
    const X=new THREE.Vector3(-c,0,-sn), Z=new THREE.Vector3(-sn,0,c);
    const Y=new THREE.Vector3().crossVectors(Z,X);
    g.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(X,Y,Z));
  });   // 后视 Gemini 335 (-X, 下俯 35°, 正立不翻转)
  /* 前部两边圆形眼 ×2 (y=±84, z=1470 头部上下对称线, 更低更靠近) */
  [-84,84].forEach(yy=>{
    lensX(ROB,91.6,yy,1470,22,5.0,MM.cam);
    lensX(ROB,92.2,yy,1470,16,5.4,MM.joint);
    lensX(ROB,92.7,yy,1470,9.5,5.8,MM.lens);
    lensX(ROB,93.2,yy,1470,4.6,6.2,MM.cyan);
  });
  /* 侧视 305 内嵌头部侧面 + 下俯 35° (镜头朝 ±Y 外再向下 35°); 注册给 HMI 视角 headL/headR */
  const _sideAim=(sg)=>{
    const p=MV_P, c=Math.cos(p), sn=Math.sin(p);
    const X=new THREE.Vector3(0,sg*c,-sn), Z=new THREE.Vector3(0,sg*sn,c);
    const Y=new THREE.Vector3().crossVectors(Z,X);
    return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(X,Y,Z));
  };
  _mcams.L=camGrp([0,117.5,1500], g=>{ build305(g); g.quaternion.copy(_sideAim(1)); });
  _mcams.R=camGrp([0,-117.5,1500], g=>{ build305(g); g.quaternion.copy(_sideAim(-1)); });
  /* 胸前 Gemini 435: 身体前部中心 (立柱正面 x=75, y=0, z=1100)
     清淡浅色 + 嵌入身体平面 (x<=75 不突出) + 只显示平面, 不画俯角弧线/角度; 实际视角向下 40° 供 HMI「胸前」 */
  const _cMat=new THREE.MeshStandardMaterial({color:0xd3dce6, roughness:.72, metalness:.08});
  const _cLens=new THREE.MeshStandardMaterial({color:0xb3c0cd, roughness:.5, metalness:.15});
  const _cPanel=cbox(ROB, 74.2, 75.0, -38, 38, 1089, 1111, _cMat, false);
  _cPanel.layers.set(1);   /* 只给主视图看; HMI 各小视角 (环前等) 不渲染, 避免环前窗口底部露出灰块 */
  [-24,0,24].forEach(yy=>{ const lm=lensX(ROB, 74.7, yy, 1100, 2.6, 0.6, _cLens); lm.layers.set(1); });
  const _cAim=(()=>{
    const p=40*Math.PI/180, c=Math.cos(p), sn=Math.sin(p);
    const X=new THREE.Vector3(c,0,-sn), Z=new THREE.Vector3(sn,0,c);
    const Y=new THREE.Vector3().crossVectors(Z,X);
    return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(X,Y,Z));
  })();
  const _chest=new THREE.Group(); _chest.name='gemini435_chest';
  _chest.position.set(75,0,1100); _chest.quaternion.copy(_cAim); ROB.add(_chest);
  _mcams.CHEST=_chest;
  if(window.__S && window.__S.cam) window.__S.cam.layers.enable(1);   /* 主相机渲染胸前相机面板 */
  window.__TSC=window.__TSC||{}; window.__TSC.marvinCams=_mcams;
  /* M6S CCS-809 双臂: 官方 STL 低模 + 实时 FK/IK 跟随旧臂 TCP ⇒ 教师/上料真实摆盘 */
  if(MARVIN_GEOM && MARVIN_GEOM.chain){
    const stlLoader=new STLLoader();
    const base=MARVIN_GEOM.mesh_base||'/space/tray/scene_marvin/mesh/';
    const armMat={
      shell: MM.shell,
      silver: new THREE.MeshStandardMaterial({color:0xc9d3df, roughness:.42, metalness:.35}),
      joint: new THREE.MeshStandardMaterial({color:0x3a4553, roughness:.5, metalness:.3}),
      black: new THREE.MeshStandardMaterial({color:0x1d2530, roughness:.65, metalness:.18})
    };
    const geomCache={};
    const loadStl=async(nm)=>{
      if(geomCache[nm]) return geomCache[nm];
      const r=await fetch(base+nm);
      if(!r.ok) throw new Error('HTTP '+r.status+' '+nm);
      const buf=await r.arrayBuffer();
      geomCache[nm]=stlLoader.parse(buf);
      return geomCache[nm];
    };
    window.__MARVIN={};
    for(const side of ['left','right']){
      const key=side==='left'?'L':'R';
      const names=(MARVIN_GEOM.meshes&&MARVIN_GEOM.meshes[side])||[];
      const mats=MARVIN_GEOM.mats||[];
      const rig={side, key, parts:[], q:[0,0,0,0,0,0,0], rob:ROB, chain:MARVIN_GEOM.chain[side], last:null, lastT:0, homeXY:null};
      const geoms=await Promise.all(names.map(nm=>loadStl(nm).catch(e=>{
        console.warn('marvin STL load failed', nm, e); return null; })));
      geoms.forEach((geo,i)=>{
        if(!geo) return;
        const mk=String(mats[i]||'shell');
        const mesh=new THREE.Mesh(geo, armMat[mk]||armMat.shell);
        mesh.matrixAutoUpdate=false;
        mesh.name='marvin_arm_'+key+'_part'+(i+1);
        /* M6S 原装 Arm9 夹爪/手指网格隐藏: 末端改装我们的 ee 单吸盘 / ee4 四吸盘 (同 scene_single 末端) */
        if(/Arm_[LR]9_Link\.STL$/i.test(String(names[i]||''))) mesh.visible=false;
        ROB.add(mesh); rig.parts[i]=mesh;
      });
      /* 初始姿态: 以蓝图自然姿态为种子, 直接解到旧臂当前 home TCP (起手即对齐, 不从 rest 甩过来) */
      const oa0=ARMS[key];
      const tgt=(oa0 && oa0.tcp)?mvClampTarget(mvTargetLocal(oa0,ROB,side),side):mvRestTarget(side);
      const poseDeg=(MARVIN_GEOM.pose&&(side==='left'?MARVIN_GEOM.pose.left_deg:MARVIN_GEOM.pose.right_deg))||[];
      rig.q=poseDeg.length===7?poseDeg.map(d=>d*Math.PI/180):rig.q;
      rig.q=mvSolveIK(rig,tgt,rig.q,80);
      rig.last=tgt; rig.lastT=0; rig.tgtF=tgt.slice(); rig.tPrev=0;
      mvApply(rig);
      window.__MARVIN[key]=rig;
    }
  }
  scene.add(ROB); window.__TSC.marvinRobot=ROB;
  /* 隐藏原黑色小车 + 原双臂 (保留其 JS 逻辑对象, 不动外围桌子/料盘/治具/翻转电机) */
  if(CART && CART.group) CART.group.visible=false;
  Object.values(ARMS).forEach(a=>{
    (a.segs||[]).forEach(s=>{ if(s.mesh) s.mesh.visible=false; });
    (a.balls||[]).forEach(m=>{ if(m) m.visible=false; });
    if(a.tcpMesh) a.tcpMesh.visible=false;
    /* a.mod = ee/ee4 吸盘工具 (已改装到 M6S 腕部法兰, 必须保持可见) */
  });
  if(ARMS) Object.values(ARMS).forEach(a=>{ if(a && a.tcp) window.__MARVIN_FOLLOW && window.__MARVIN_FOLLOW(a); });
  return ROB;
}

if(D.robot_variant==='marvin' || IS_MARVIN_VARIANT){
  buildMarvinRobot().catch(e=>console.warn('buildMarvinRobot failed:', e));
}
/* ════════ 换吸盘治具 (机器人两侧小桌 ±Y 填充平板): 单吸盘 S / 4吸盘 Q 两位, 机器人自换末端 ════════ */
const TC_ZPARK=12;                      // 治具顶面 z=12, 停放时吸盘唇口落在此面
function makeToolMesh(type){
  const FL=12, FLD=63;
  const matSteel=new THREE.MeshStandardMaterial({color:0x9aa6b2,metalness:.5,roughness:.4});
  const matBody =new THREE.MeshStandardMaterial({color:0x2a333f,roughness:.6,metalness:.15});
  const matRub  =new THREE.MeshStandardMaterial({color:0x1b2229,roughness:.85});
  const mf=new THREE.Group(); scene.add(mf);
  const fl=new THREE.Mesh(new THREE.CylinderGeometry(FLD/2,FLD/2,FL,32),matSteel);
  fl.rotation.x=Math.PI/2; fl.position.set(0,0,-FL/2); if(type!=='thin') mf.add(fl);
  if(type==='ee4'){
    const OVL=107.3, OVW=50, OVH=49.6, BARL=150, BARW=30, BARH=14, BLKW=20, BLKD=24, BLKH=18, BBL=8, CUPD=15, CUPL=20;
    const Z_FL=-FL, Z_BOT=Z_FL-OVH, Z_BAR=Z_BOT-BARH, Z_BLK=Z_BAR-BBL, Z_CUP=Z_BAR-CUPL, MOUTH=-Z_CUP;
    const ov=new THREE.Mesh(new THREE.BoxGeometry(OVL,OVW,OVH),matBody); ov.position.set(0,0,Z_FL-OVH/2); mf.add(ov);
    const disp=new THREE.Mesh(new THREE.BoxGeometry(1.4,26,18),new THREE.MeshStandardMaterial({color:0x0f151b,roughness:.9}));
    disp.position.set(OVL/2+0.7,0,Z_FL-OVH/2+3); mf.add(disp);
    const bar=new THREE.Mesh(new THREE.BoxGeometry(BARW,BARL,BARH),matSteel); bar.position.set(0,0,(Z_BOT+Z_BAR)/2); mf.add(bar);
    const cups=[], ks=[-1.5,-0.5,0.5,1.5];
    for(let i=0;i<4;i++){
      const cg=new THREE.Group(); mf.add(cg); cups.push(cg);
      const sl=new THREE.Mesh(new THREE.BoxGeometry(BLKD,BLKW,BLKH),matSteel); sl.position.set(0,0,(Z_BLK+Z_BAR+10)/2); cg.add(sl);
      const th=new THREE.Mesh(new THREE.CylinderGeometry(4.8,4.8,5,14),matSteel); th.rotation.x=Math.PI/2; th.position.set(0,0,Z_BLK+2.5); cg.add(th);
      const CUPH=Z_BLK-Z_CUP;
      const cup=new THREE.Mesh(new THREE.CylinderGeometry(CUPD/2*0.55,CUPD/2,CUPH,24),matRub); cup.rotation.x=Math.PI/2; cup.position.set(0,0,(Z_BLK+Z_CUP)/2); cg.add(cup);
    }
    const tool={type:'ee4',group:mf,mouth:MOUTH,ee4:true,cups:cups,ks:ks,pitch:35};
    tool.setPitch=function(p){ p=Number(p); if(!isFinite(p)) p=35; p=Math.max(24,Math.min(40,p)); tool.pitch=p; cups.forEach((g,i)=>{g.position.y=ks[i]*p;}); return p; };
    tool.setPitch(35);
    return tool;
  }
  if(type==='thin'){
    const matThinBody=new THREE.MeshStandardMaterial({color:0x3c4a5a,metalness:.35,roughness:.55});
    const matThinFl  =new THREE.MeshStandardMaterial({color:0xaeb9c6,metalness:.65,roughness:.3});
    const matThinStl =new THREE.MeshStandardMaterial({color:0x8ea2b6,metalness:.75,roughness:.25});
    const matPu      =new THREE.MeshStandardMaterial({color:0xd9b382,roughness:.9});
    const flb=new THREE.Mesh(new THREE.BoxGeometry(56,40,6),matThinFl); flb.position.set(0,0,-3); mf.add(flb);
    const bd=new THREE.Mesh(new THREE.BoxGeometry(132,34,18),matThinBody); bd.position.set(0,0,-15); mf.add(bd);
    const act=new THREE.Mesh(new THREE.BoxGeometry(76,22,8),new THREE.MeshStandardMaterial({color:0x202a34,metalness:.3,roughness:.6})); act.position.set(0,0,-28); mf.add(act);
    [-1,1].forEach(sg=>{
      const st=new THREE.Mesh(new THREE.BoxGeometry(136,0.8,48),matThinStl); st.position.set(0,sg*12.29,-48); mf.add(st);
      const pu=new THREE.Mesh(new THREE.BoxGeometry(130,0.2,32),matPu); pu.position.set(0,sg*11.79,-54); mf.add(pu);
    });
    return {type:'thin',group:mf,mouth:72,ee4:false,cups:null,ks:null,pitch:null,setPitch:null,parkLift:1};
  }
  const OVL=107.3, OVW=50, OVH=49.6, CUPT=8, CUPL=20, CUPD=15, MOUTH=FL+OVH+CUPL;
  const ov=new THREE.Mesh(new THREE.BoxGeometry(OVL,OVW,OVH),matBody); ov.position.set(0,0,-FL-OVH/2); mf.add(ov);
  const disp=new THREE.Mesh(new THREE.BoxGeometry(1.4,26,18),new THREE.MeshStandardMaterial({color:0x0f151b,roughness:.9}));
  disp.position.set(OVL/2+0.7,0,-FL-OVH/2+3); mf.add(disp);
  const q6=new THREE.Mesh(new THREE.CylinderGeometry(5,5,14,14),matSteel); q6.rotation.x=Math.PI/2; q6.position.set(-OVL/2+24,0,-FL-2); mf.add(q6);
  const m8=new THREE.Mesh(new THREE.BoxGeometry(11,18,16),new THREE.MeshStandardMaterial({color:0x111a22,roughness:.9})); m8.position.set(-OVL/2-4,0,-FL-OVH+20); mf.add(m8);
  const thr=new THREE.Mesh(new THREE.CylinderGeometry(4.8,4.8,CUPT,14),matSteel); thr.rotation.x=Math.PI/2; thr.position.set(0,0,-FL-OVH-CUPT/2); mf.add(thr);
  const cup=new THREE.Mesh(new THREE.CylinderGeometry(CUPD/2*0.55,CUPD/2,CUPL-CUPT,24,1,false),matRub); cup.rotation.x=Math.PI/2; cup.position.set(0,0,-FL-OVH-CUPT-(CUPL-CUPT)/2); mf.add(cup);
  return {type:'single',group:mf,mouth:MOUTH,ee4:false,cups:null,ks:null,pitch:null,setPitch:null};
}
const TOOLCHANGER={busy:false,sides:{},last:null};
function _tcLabelSprite(text,color){
  const c=document.createElement('canvas'); c.width=360; c.height=96;
  const g=c.getContext('2d'); g.clearRect(0,0,360,96);
  g.font='bold 58px system-ui,"Noto Sans CJK SC",sans-serif'; g.textAlign='center'; g.textBaseline='middle';
  g.lineWidth=9; g.strokeStyle='rgba(255,255,255,.94)'; g.strokeText(text,180,50);
  g.fillStyle=color; g.fillText(text,180,50);
  const tex=new THREE.CanvasTexture(c); tex.anisotropy=4;
  const sp=new THREE.Sprite(new THREE.SpriteMaterial({map:tex,transparent:true,depthTest:false,depthWrite:false,sizeAttenuation:false}));
  const H=0.017; sp.scale.set(360*H/96,H,1); sp.renderOrder=1106; sp.userData={noFit:true};
  return sp;
}
function _tcBox(g,x,y,z,sx,sy,sz,mat){
  const m=new THREE.Mesh(new THREE.BoxGeometry(sx,sy,sz),mat); m.position.set(x,y,z); g.add(m); return m;
}
function _tcParkTool(fx,key,tool){
  const b=fx.bays[key]; b.tool=tool;
  tool.group.position.set(b.x,b.y,tool.mouth+TC_ZPARK+(tool.parkLift||0)); tool.group.visible=true;
  if(b.led){ b.led.material.color.set(0x22c55e); b.led.material.emissive.set(0x15803d); }
  if(b.occPad){ b.occPad.visible=true; }
}
function _tcAdoptTool(arm,tool){
  arm.mod=tool.group; arm._tool=tool;
  arm.mouth=-tool.mouth; arm.ee4=!!tool.ee4;
  arm._ee4=tool.ee4?{cups:tool.cups,ks:tool.ks}:undefined;
  arm.pitch=tool.ee4?(tool.pitch||35):undefined;
  /* 换工具后的工具(multitool makeToolMesh) setPitch 只改 tool.pitch/杯位, 不同步 arm.pitch:
     必须包一层同步 arm.pitch, 否则 _carryApply/单件偏置仍按旧 pitch(35) 摆模块, 杯位已变 ⇒ 模块离开吸盘在空中飞 */
  if(tool.ee4 && tool.setPitch){
    arm.setPitch=function(p){ const v=tool.setPitch(p); arm.pitch=v; return v; };
    arm.setPitch(arm.pitch||35);
  } else {
    arm.setPitch=tool.setPitch||null;
  }
  updateArm(arm);
}
(function buildToolChanger(){
  const matBase=new THREE.MeshStandardMaterial({color:0x27313d,metalness:.55,roughness:.4});
  const matTop =new THREE.MeshStandardMaterial({color:0x4b5a6b,metalness:.45,roughness:.45});
  const matPad =new THREE.MeshStandardMaterial({color:0x1f2937,roughness:.9});
  const matPost=new THREE.MeshStandardMaterial({color:0xaeb9c6,metalness:.7,roughness:.25});
  const matCyl =new THREE.MeshStandardMaterial({color:0x334155,metalness:.4,roughness:.5});
  const matLedOff=new THREE.MeshStandardMaterial({color:0x64748b,roughness:.6});
  function buildOne(side,cx,cy,curType,spareType,rot90,three,mirror){
    const g=new THREE.Group(); g.name='tool_changer_'+side; scene.add(g);
    const LL=three?460:298;
    const RW=rot90?180:LL, RD=rot90?LL:180;
    _tcBox(g,cx,cy,5,RW,RD,10,matBase);                                  // 铝合金底板 (三工位: 180×460×10)
    _tcBox(g,cx,cy,11,RW-20,RD-20,2,matTop);                             // 精加工定位面板
    const boltY=three?206:132;
    const _cs = rot90
      ? [[cx-72,cy-boltY],[cx+72,cy-boltY],[cx-72,cy+boltY],[cx+72,cy+boltY]]
      : [[cx-boltY,cy-72],[cx+boltY,cy-72],[cx-boltY,cy+72],[cx+boltY,cy+72]];
    _cs.forEach(p=>{
      const b=new THREE.Mesh(new THREE.CylinderGeometry(7,7,5,14),new THREE.MeshStandardMaterial({color:0x94a3b8,metalness:.8,roughness:.3}));
      b.position.set(p[0],p[1],14); g.add(b);
    });
    // 侧面锁止气缸 + 气管 (示意快换锁止机构): 长边末端 (rot90: +Y 端)
    if(rot90){
      const lkY=cy+(mirror?-1:1)*(three?210:138);
      _tcBox(g,cx,lkY,46,42,22,70,matCyl);
      _tcBox(g,cx,lkY,84,16,12,10,new THREE.MeshStandardMaterial({color:0xd97706,metalness:.4,roughness:.4}));
    } else {
      _tcBox(g,cx+138,cy,46,22,42,70,matCyl);
      _tcBox(g,cx+138,cy,84,12,16,10,new THREE.MeshStandardMaterial({color:0xd97706,metalness:.4,roughness:.4}));
    }
    const bays={};
    const _off3=rot90?(mirror?{S:136,Q:0,T:-136}:{S:-136,Q:0,T:136}):{S:-74,Q:74};
    const _keys=three?['S','Q','T']:['S','Q'];
    _keys.forEach(key=>{
      const bx=rot90?cx:cx+(_off3[key]!==undefined?_off3[key]:(key==='S'?-74:74));
      const by=rot90?cy+_off3[key]:cy;
      if(key==='T'){
        /* T 工位: 两根防护支承轨 150×3×49 (沿 X), 托住薄片夹爪本体, 刀尖 z=13 离底板 1mm */
        [-1,1].forEach(sg=>{ _tcBox(g,cx,by+sg*15.5,36.5,150,3,49,matTop); });
        const led=new THREE.Mesh(new THREE.SphereGeometry(7,14,10),matLedOff.clone());
        led.position.set(cx+78,by,TC_ZPARK+38); g.add(led);
        _tcBox(g,cx+78,by,TC_ZPARK+22,10,10,26,matCyl);
        const spT=_tcLabelSprite('T 薄片夹爪','#334155'); spT.position.set(bx,by,150); scene.add(spT);
        bays[key]={key:key,x:bx,y:by,tool:null,led:led,occPad:null,rail:true};
        return;
      }
      const pad=new THREE.Mesh(new THREE.CylinderGeometry(46,46,2,32),matPad);
      pad.rotation.x=Math.PI/2; pad.position.set(bx,by,TC_ZPARK); g.add(pad);
      // 四根定位/导入柱 (顶部锥面) — 兼容单吸盘与 4 吸盘; rot90: 两位沿 Y 并排
      const _ps = rot90
        ? [[bx-64,by-59],[bx+64,by-59],[bx-64,by+59],[bx+64,by+59]]
        : [[bx-59,by-64],[bx+59,by-64],[bx-59,by+64],[bx+59,by+64]];
      _ps.forEach(p=>{
        const post=new THREE.Mesh(new THREE.CylinderGeometry(5,5,48,14),matPost);
        post.rotation.x=Math.PI/2; post.position.set(p[0],p[1],TC_ZPARK+24); g.add(post);
        const tip=new THREE.Mesh(new THREE.ConeGeometry(8,10,16),matPost);
        tip.rotation.x=Math.PI/2; tip.position.set(p[0],p[1],TC_ZPARK+53); g.add(tip);
      });
      // 状态灯: 绿=位上有吸盘, 灰=空位 (rot90: 放在短边 +X 侧)
      const led=new THREE.Mesh(new THREE.SphereGeometry(7,14,10),matLedOff.clone());
      if(rot90){ led.position.set(bx+78,by,TC_ZPARK+38); g.add(led); _tcBox(g,bx+78,by,TC_ZPARK+22,10,10,26,matCyl); }
      else { led.position.set(bx,by-78,TC_ZPARK+38); g.add(led); _tcBox(g,bx,by-78,TC_ZPARK+22,10,10,26,matCyl); }
      const occPad=new THREE.Mesh(new THREE.BoxGeometry(rot90?60:106,rot90?106:60,1.5),new THREE.MeshStandardMaterial({color:0x10b981,roughness:.6,transparent:true,opacity:.35}));
      occPad.position.set(bx,by,TC_ZPARK+1.2); occPad.visible=false; g.add(occPad);
      const sp=_tcLabelSprite(key==='S'?'S 单吸盘':'Q 4吸盘', key==='S'?'#0e7490':'#b45309');
      sp.position.set(bx,by,150); scene.add(sp);
      bays[key]={key:key,x:bx,y:by,tool:null,led:led,occPad:occPad};
    });
    const fx={side:side,cx:cx,cy:cy,rot90:!!rot90,bays:bays,group:g};
    TOOLCHANGER.sides[side]=fx;
    // 用带元数据的工具替换原 arm.mod (原网格移出场景)
    const arm=ARMS[side];
    if(arm.mod && arm.mod.parent) arm.mod.parent.remove(arm.mod);
    _tcAdoptTool(arm, makeToolMesh(curType));
    const spare=makeToolMesh(spareType);
    _tcParkTool(fx, spareType==='single'?'S':'Q', spare);
    if(three){
      const thinTool=makeToolMesh('thin');
      _tcParkTool(fx,'T',thinTool);
    }
    updateArm(arm);
  }
  let initR='single', initL=(IS_MARVIN_VARIANT?'ee4':'single');
  try{
    const resumeKey='zmax_scene_teacher_resume_v1'+(IS_M900?'_900':'');
    if(localStorage.getItem(resumeKey)==='1'){
      const sv=JSON.parse(localStorage.getItem('zmax_tool_state_v1')||'null');
      if(sv && (sv.R==='single'||sv.R==='ee4')) initR=sv.R;
      if(sv && (sv.L==='single'||sv.L==='ee4')) initL=sv.L;
    } else {
      localStorage.removeItem('zmax_tool_state_v1');   // 手动刷新: R 单吸盘; marvin 左臂默认 ee4
    }
  }catch(e){}
  if(IS_MARVIN_VARIANT){
    /* Marvin: 三工位集成切换治具左右各一套, 关于台面中心 y=250 对称
       右: 替换 R_tab0 方盘 (415,-297.5), rot90, bays S=-433.5/Q=-297.5/T=-161.5
       左: 替换 L_tab0 方盘 (415, 797.5), rot90 + Y 镜像, bays S=+933.5/Q=+797.5/T=+661.5 */
    buildOne('R',415.0,-297.5,initR, initR==='ee4'?'single':'ee4',true,true,false);
    buildOne('L',415.0,797.5,initL, initL==='ee4'?'single':'ee4',true,true,true);
  } else {
    buildOne('R',80.0,-290.0,initR, initR==='ee4'?'single':'ee4');
    buildOne('L',80.0,790.0,initL, initL==='ee4'?'single':'ee4');
  }
})();
function _tcSolveAt(arm,target){
  const base=arm.base||[0,0,0];
  const rel=[target[0]-base[0],target[1]-base[1],target[2]-base[2]];
  const home=(arm.q0||arm.q).slice();
  const seeds=[arm.q.slice(),home];
  for(const j of [1,2,3,4,5]) for(const off of [0.35,-0.35]){ const s=home.slice(); s[j]=Math.max(-3,Math.min(3,s[j]+off)); seeds.push(s); }
  let best=null;
  for(const sd of seeds){
    let q=ikSolve(sd.slice(),rel,160,1.2);
    let t=tcpOf(q,base), e=Math.hypot(t[0]-target[0],t[1]-target[1],t[2]-target[2]);
    if(e>2.5){ q=ikSolve(q,rel,260,0.5); t=tcpOf(q,base); e=Math.hypot(t[0]-target[0],t[1]-target[1],t[2]-target[2]); }
    if(!best||e<best.e) best={q:q,e:e};
    if(e<1.5) break;
  }
  return best;
}
function _tcGoTcp(arm,target,ms){
  return new Promise((resolve,reject)=>{
    const r=_tcSolveAt(arm,target);
    if(!r || r.e>10) return reject(new Error((arm.name||'')+' 换吸盘 IK 不可达 ['+target.map(v=>Math.round(v)).join(',')+'] err '+(r?r.e.toFixed(1):'-')+'mm'));
    const q0=arm.q.slice(), q1=r.q, t0=performance.now();
    (function step(){
      const k=Math.min(1,(performance.now()-t0)/Math.max(120,ms));
      const e=k<.5?2*k*k:1-Math.pow(-2*k+2,2)/2;
      for(let j=0;j<6;j++) arm.q[j]=q0[j]+(q1[j]-q0[j])*e;
      updateArm(arm); try{draw(true);}catch(_){}
      if(k<1) requestAnimationFrame(step); else resolve();
    })();
  });
}
function _tcGoQ(arm,q1,ms){
  return new Promise(res=>{
    const q0=arm.q.slice(), t0=performance.now();
    (function step(){
      const k=Math.min(1,(performance.now()-t0)/Math.max(120,ms));
      const e=k<.5?2*k*k:1-Math.pow(-2*k+2,2)/2;
      for(let j=0;j<6;j++) arm.q[j]=q0[j]+(q1[j]-q0[j])*e;
      updateArm(arm); try{draw(true);}catch(_){}
      if(k<1) requestAnimationFrame(step); else res();
    })();
  });
}
const TC_KEY={single:'S',ee4:'Q',thin:'T'};
const TC_NAME={single:'单吸盘',ee4:'4吸盘 ee4',thin:'薄片夹爪'};
function _tcKey(type){ return TC_KEY[type]||'S'; }
async function toolChangeSide(side, targetType){
  const fx=TOOLCHANGER.sides[side], arm=ARMS[side];
  if(!fx) throw new Error(side==='L'?'左侧治具已改为翻转电机, 无换吸盘治具':'当前侧无换吸盘治具');
  const cur=arm&&arm._tool; if(!cur) throw new Error(side+' 无当前吸盘');
  let tgtType=targetType;
  if(!tgtType){
    if(cur.type==='thin') tgtType=(side==='L'&&IS_MARVIN_VARIANT)?'ee4':'single';
    else tgtType=(cur.type==='single')?'ee4':'single';
  }
  const curKey=_tcKey(cur.type), tgtKey=_tcKey(tgtType);
  if(tgtKey===curKey) return cur.type;
  const bCur=fx.bays[curKey], bTgt=fx.bays[tgtKey];
  if(!bCur || !bTgt) throw new Error(side+' 治具无 '+tgtKey+' 工位');
  if(bCur.tool) throw new Error(side+' 当前工具位 '+curKey+' 已占用');
  if(!bTgt.tool) throw new Error(side+' 目标位 '+tgtKey+' 无备用工具');
  const homeQ=arm.q.slice();
  const cName=TC_NAME[cur.type]||cur.type, tName=TC_NAME[bTgt.tool.type]||bTgt.tool.type;
  statEl.textContent='更换工具 '+side+': 机械臂去 '+curKey+' 位放下'+cName+' → 到 '+tgtKey+' 位取'+tName+' …';
  await _tcGoTcp(arm,[bCur.x,bCur.y,220],650);
  await _tcGoTcp(arm,[bCur.x,bCur.y,cur.mouth+TC_ZPARK+(cur.parkLift||0)],600);
  arm.mod=null; arm._tool=null;
  cur.group.position.set(bCur.x,bCur.y,cur.mouth+TC_ZPARK+(cur.parkLift||0));
  bCur.tool=cur; bCur.led.material.color.set(0x22c55e); bCur.led.material.emissive.set(0x15803d); if(bCur.occPad) bCur.occPad.visible=true;
  await _tcGoTcp(arm,[bCur.x,bCur.y,220],450);
  await _tcGoTcp(arm,[bTgt.x,bTgt.y,220],550);
  const spare=bTgt.tool;
  await _tcGoTcp(arm,[bTgt.x,bTgt.y,spare.mouth+TC_ZPARK+(spare.parkLift||0)],600);
  bTgt.tool=null; bTgt.led.material.color.set(0x64748b); bTgt.led.material.emissive.set(0x000000); if(bTgt.occPad) bTgt.occPad.visible=false;
  _tcAdoptTool(arm,spare); updateArm(arm);
  await _tcGoTcp(arm,[bTgt.x,bTgt.y,220],450);
  await _tcGoQ(arm,homeQ,800);
  return spare.type;
}
function _tcButtons(){ return ['bToolCh','bToolChL','bToolChR'].map(id=>document.getElementById(id)).filter(Boolean); }
function _tcSyncBtn(){
  const b=document.getElementById('bToolCh'); if(!ARMS.R) return;
  const hasL=!!(TOOLCHANGER.sides&&TOOLCHANGER.sides.L);
  const rt=(ARMS.R._tool&&ARMS.R._tool.type)||'single';
  const lt=(ARMS.L&&ARMS.L._tool&&ARMS.L._tool.type)||'single';
  const rn=rt==='ee4'?'4':(rt==='thin'?'薄':'单'), ln=lt==='ee4'?'4':(lt==='thin'?'薄':'单');
  if(b){
    if(PAGE_VARIANT==='single'){
      b.style.display='none';
    } else {
      b.textContent='🔄 更换吸盘 · R'+rn+'/L'+ln;
      b.title='机器人自动更换吸盘末端执行器: 当前 右臂 '+(rt==='ee4'?'4吸盘 ee4':'单吸盘')+
        (hasL?(' · 左臂 '+(lt==='ee4'?'4吸盘 ee4':'单吸盘')+'。点击后双臂到两侧小桌治具放下当前吸盘、取备用吸盘再回待机位')
              :'。左侧治具已改为翻转电机, 仅右臂可换吸盘 (右侧治具)');
    }
  }
  const br=document.getElementById('bToolChR'), bl=document.getElementById('bToolChL');
  if(br){
    br.textContent='右换吸盘';
    br.title='只更换右臂吸盘末端执行器: 当前 右臂 '+(rt==='ee4'?'4吸盘 ee4':'单吸盘')+'。点击后右臂去右侧治具放下当前吸盘、取备用吸盘再回待机位; 左臂不动';
  }
  if(bl){
    bl.style.display=hasL?'':'none';
    bl.textContent='左换吸盘';
    bl.title='只更换左臂吸盘末端执行器: 当前 左臂 '+(lt==='ee4'?'4吸盘 ee4':'单吸盘')+'。点击后左臂去左侧治具放下当前吸盘、取备用吸盘再回待机位; 右臂不动';
  }
}
async function toolChange(sides, targetType){
  sides=Array.isArray(sides)&&sides.length?sides:Object.keys(TOOLCHANGER.sides||{});
  sides=sides.filter(sd=>!!(TOOLCHANGER.sides&&TOOLCHANGER.sides[sd]));
  if(!sides.length) throw new Error('当前场景无换吸盘治具');
  if(TOOLCHANGER.busy) return 'busy';
  TOOLCHANGER.busy=true;
  const btns=_tcButtons(); btns.forEach(b=>{ b.disabled=true; });
  statEl.textContent='更换吸盘: '+(sides.length===2?'双臂':(sides[0]==='R'?'右臂':'左臂'))+'去治具 (放旧 → 取新) …';
  try{
    const rs=await Promise.all(sides.map(sd=>toolChangeSide(sd, targetType)));
    const cur={R:(ARMS.R&&ARMS.R._tool&&ARMS.R._tool.type)||'single', L:(ARMS.L&&ARMS.L._tool&&ARMS.L._tool.type)||'single'};
    TOOLCHANGER.last={ts:Date.now(),R:cur.R,L:cur.L};
    try{ localStorage.setItem('zmax_tool_state_v1', JSON.stringify(cur)); }catch(e){}
    const _tn=t=>TC_NAME[t]||t; statEl.textContent='✓ 更换工具完成: 右臂 '+_tn(cur.R)+' · 左臂 '+_tn(cur.L)+' · 已锁定并回待机位';
    return TOOLCHANGER.last;
  }catch(e){
    statEl.textContent='更换吸盘失败: '+((e&&e.message)||e);
    window.__TOOLCHANGER_ERR=String((e&&e.message)||e);
    throw e;
  }finally{
    TOOLCHANGER.busy=false; btns.forEach(b=>{ b.disabled=false; });
    _tcSyncBtn(); try{draw(true);}catch(_){}
  }
}
async function toolChangeAll(){ return toolChange(Object.keys(TOOLCHANGER.sides||{})); }
async function toolChangeOne(side){ return toolChange([side]); }
window.__TOOLCHANGER={
  get busy(){ return TOOLCHANGER.busy; },
  get last(){ return TOOLCHANGER.last; },
  get sides(){ return TOOLCHANGER.sides; },
  change: toolChangeAll,
  changeSide: toolChangeOne,
  changeTo: (sides,type)=>toolChange(sides,type),
  state(){ return {R:ARMS.R&&ARMS.R._tool?ARMS.R._tool.type:null,L:ARMS.L&&ARMS.L._tool?ARMS.L._tool.type:null,
                   bays:Object.keys(TOOLCHANGER.sides).reduce((o,k)=>{const bb=TOOLCHANGER.sides[k].bays;o[k]={S:!!bb.S.tool,Q:!!bb.Q.tool,T:!!(bb.T&&bb.T.tool)};return o;},{}),
                   busy:TOOLCHANGER.busy}; }
};
(function(){
  const b=document.getElementById('bToolCh');
  if(b && PAGE_VARIANT==='single'){
    b.style.display='none';
    const mk=(id,txt,side)=>{ const x=document.createElement('button'); x.className='b'; x.id=id;
      x.textContent=txt; x.style.borderColor='#0f766e'; x.style.color='#0f766e'; x.style.fontWeight='600';
      b.parentNode.insertBefore(x,b);
      x.onclick=()=>{ if(TOOLCHANGER.busy) return; toolChangeOne(side).catch(()=>{}); };
      return x; };
    mk('bToolChL','左换吸盘','L');
    mk('bToolChR','右换吸盘','R');
  } else if(b){
    b.onclick=()=>{ if(TOOLCHANGER.busy) return; toolChangeAll().catch(()=>{}); };
  }
  _tcSyncBtn();
})();
/* ---------- 右臂 R / 左臂 L 场景文字标注 (字号与坐标轴 X/Y/Z 一致: 86px, sprite 高 0.020) ---------- */
(function(){
  function labelSprite(text, color, fontPx, cw, ch, sw, sh){
    const c=document.createElement('canvas'); c.width=cw; c.height=ch;
    const g=c.getContext('2d'); g.clearRect(0,0,cw,ch);
    g.font='bold '+fontPx+'px system-ui,"Noto Sans CJK SC",sans-serif';
    g.textAlign='center'; g.textBaseline='middle';
    g.lineWidth=Math.max(5,fontPx*0.16); g.strokeStyle='rgba(255,255,255,.94)';
    g.strokeText(text,cw/2,ch/2+2);
    g.fillStyle=color; g.fillText(text,cw/2,ch/2+2);
    const tex=new THREE.CanvasTexture(c); tex.anisotropy=4;
    const sp=new THREE.Sprite(new THREE.SpriteMaterial({map:tex,transparent:true,depthTest:false,depthWrite:false,sizeAttenuation:false}));
    sp.scale.set(sw,sh,1); sp.renderOrder=1106; sp.userData={noFit:true};
    return sp;
  }
  const H=0.020, TW=360*H/128;
  const rBase=ARMS.R&&ARMS.R.base?ARMS.R.base:[0,0,0];
  const lBase=ARMS.L&&ARMS.L.base?ARMS.L.base:[0,500,0];
  const spR=labelSprite('右臂 R', '#1d4ed8', 86, 360, 128, TW, H);
  spR.position.set(rBase[0], rBase[1]-150, rBase[2]+120);
  scene.add(spR);
  const spL=labelSprite('左臂 L', '#b91c1c', 86, 360, 128, TW, H);
  spL.position.set(lBase[0], lBase[1]+150, lBase[2]+120);
  scene.add(spL);
})();
window.__EE4L={
  get ee4(){ return !!(ARMS.L && ARMS.L.ee4); },
  get pitch(){ return ARMS.L ? ARMS.L.pitch : null; },
  get mouth(){ return ARMS.L ? Math.abs(ARMS.L.mouth||0) : null; },
  get cupsY(){ return (ARMS.L && ARMS.L._ee4) ? ARMS.L._ee4.cups.map(g=>+g.position.y.toFixed(2)) : null; },
  setPitch(p){ return (ARMS.L && ARMS.L.setPitch) ? ARMS.L.setPitch(p) : null; }
};
window.__CAM_LOOK=(tx,ty,tz,yawDeg,pitchDeg,dist,fov)=>{
  try{
    if(typeof TARGET==='undefined' || typeof V==='undefined') return false;
    TARGET.set(tx,ty,tz); V.yaw=yawDeg*Math.PI/180; V.pitch=pitchDeg*Math.PI/180; V.dist=dist;
    if(fov && window.__S && window.__S.cam){ const c=window.__S.cam; c.fov=fov; c.updateProjectionMatrix(); }
    place(); draw(true);
    return true;
  }catch(e){ return false; }
};


/* 手腕相机 (eye-in-hand 仿真视角): 随腕部姿态 (tool0→tool1) 计算相机位姿 */
function wristPose(side, camObj){
  const arm=ARMS[side]; if(!arm||!arm.pts||arm.pts.length<2) return false;
  const pts=arm.pts, p6=pts[pts.length-2], tcp=pts[pts.length-1];
  const axis=new THREE.Vector3().subVectors(tcp,p6); const L=axis.length()||1; axis.multiplyScalar(1/L);
  /* 侧向 = 工具轴与世界里向的叉积; 相机离 flange 反向 28mm + 侧偏 52mm, 看吸嘴前方 170mm */
  let lat=new THREE.Vector3().crossVectors(axis, new THREE.Vector3(0,1,0));
  if(lat.lengthSq()<1e-6) lat.crossVectors(axis, new THREE.Vector3(1,0,0));
  lat.normalize().multiplyScalar(side==='R'?52:-52);
  const pos=p6.clone().addScaledVector(axis,-28).add(lat);
  const tgt=tcp.clone().addScaledVector(axis,170);
  camObj.position.copy(pos);
  camObj.fov=58; camObj.updateProjectionMatrix();
  const look=tgt.clone().sub(pos).normalize();
  if(Math.abs(look.z)<0.92) camObj.up.set(0,0,1); else camObj.up.set(0,1,0);
  camObj.lookAt(tgt);
  return true;
}
function updateWristCam(){ if(WRIST_CAM_SIDE) wristPose(WRIST_CAM_SIDE, cam); }
/* 🎥 右TCP双小窗视角: ①后→前 ②前→后, 均参考大地固定后/前斜上45°俯视 TCP 点, 不随通道/轨迹变角 */
let TCP_VIEW_ON=false, TCP_VIEW_DBG={back:{}, front:{}};
const TCP_PIPS={back:null, front:null};
const TCP_PIP_CFG={back:{id:'tcpPipBack', label:'①后→前', bottom:244},
                   front:{id:'tcpPipFront', label:'②前→后', bottom:12}};
const TCP_PIP_W=330, TCP_PIP_H=198;
function _tcpViewCenterline(){
  try{ const st=window.__FUTURE_CORR_STATES&&window.__FUTURE_CORR_STATES.R;
    if(st&&Array.isArray(st.pts)&&st.pts.length>1) return {pts:st.pts, src:'future_R'};
  }catch(e){}
  try{ if(CORR_LAST&&CORR_LAST.ok&&Array.isArray(CORR_LAST.path)&&CORR_LAST.path.length>1&&(!CORR_LAST.side||CORR_LAST.side==='R'))
    return {pts:CORR_LAST.path, src:'corr_R'};
  }catch(e){}
  return null;
}
function _tcpPathSample(pts, s){
  let acc=0;
  for(let i=1;i<pts.length;i++){
    const a=pts[i-1], b=pts[i];
    const dx=b[0]-a[0], dy=b[1]-a[1], dz=b[2]-a[2], L=Math.hypot(dx,dy,dz);
    if(acc+L>=s-1e-6 || i===pts.length-1){
      const t=L>0?Math.max(0,Math.min(1,(s-acc)/L)):0;
      return {p:new THREE.Vector3(a[0]+dx*t, a[1]+dy*t, a[2]+dz*t),
              t:new THREE.Vector3(dx/(L||1), dy/(L||1), dz/(L||1))};
    }
    acc+=L;
  }
  return null;
}
function _tcpWorldFwd(){
  /* 世界/大地参考的固定"后→前"方向 (后灰桌 → 前桌): 不随通道转弯/切换而改变 */
  let fwd=new THREE.Vector3(1,0,0);
  try{
    if(D&&D.table&&D.table.pos_mm&&typeof TABLE_GRAY!=='undefined'&&TABLE_GRAY&&TABLE_GRAY.pos){
      const dx=(D.table.pos_mm[0]||0)-(TABLE_GRAY.pos[0]||0);
      if(Math.abs(dx)>10) fwd.set(dx,0,0);
    }
  }catch(e){}
  fwd.z=0; if(fwd.lengthSq()<1e-6) fwd.set(1,0,0);
  return fwd.normalize();
}
function _tcpViewFrame(){
  const arm=(window.ARMS&&ARMS.R)||ARMS.R; if(!arm) return null;
  const tc=(arm.dispTcp&&arm.dispTcp.length===3)?arm.dispTcp:(arm.tcp&&arm.tcp.length===3?arm.tcp:null);
  if(!tc) return null;
  const tcp=new THREE.Vector3(tc[0],tc[1],tc[2]);
  return {tcp, fwd:_tcpWorldFwd(), src:'world', s0:null, total:0, lookS:null};
}
function _tcpViewUpdate(camObj, mode){
  const c=camObj; if(!c) return false;
  const f=_tcpViewFrame(); if(!f) return false;
  const tcp=f.tcp, fwd=f.fwd;
  const D=450, c45=Math.SQRT1_2;
  const sgn=(mode==='front')?1:-1;   /* back=从后上方45°(世界后方); front=从前上方45°(世界前方) */
  const eye=tcp.clone().addScaledVector(fwd, sgn*D*c45);
  eye.z += D*c45;                    /* 俯角恒 45°, 参考大地, 不随轨迹/通道方向变化 */
  c.position.copy(eye);
  c.fov=62; c.aspect=TCP_PIP_W/TCP_PIP_H; c.near=5; c.far=30000; c.updateProjectionMatrix();
  c.up.set(0,0,1); c.lookAt(tcp);
  TCP_VIEW_DBG[mode]={on:true, mode:mode, bias:(sgn<0?'behind':'front'), src:'world',
    tcp:[+tcp.x.toFixed(1),+tcp.y.toFixed(1),+tcp.z.toFixed(1)],
    eye:[+eye.x.toFixed(1),+eye.y.toFixed(1),+eye.z.toFixed(1)],
    fwd:[+fwd.x.toFixed(2),+fwd.y.toFixed(2),+fwd.z.toFixed(2)],
    world_fixed:true};
  return true;
}
function _tcpPipEnsure(key){
  if(TCP_PIPS[key]&&TCP_PIPS[key].renderer) return TCP_PIPS[key];
  const cfg=TCP_PIP_CFG[key];
  const div=document.createElement('div'); div.className='tcpPip'; div.id=cfg.id; div.style.bottom=cfg.bottom+'px';
  div.innerHTML='<div class="ph"><span class="tcpPipTitle">🎥 TCP '+cfg.label+' · 45°俯视(大地固定)</span><button class="tcpPipClose" title="关闭此小窗 (主视角不受影响)">✕</button></div><div class="pb"></div>';
  document.body.appendChild(div);
  const cv=document.createElement('canvas'); cv.width=TCP_PIP_W; cv.height=TCP_PIP_H;
  cv.style.width=TCP_PIP_W+'px'; cv.style.height=TCP_PIP_H+'px'; cv.style.display='block';
  div.querySelector('.pb').appendChild(cv);
  const r=new THREE.WebGLRenderer({canvas:cv, antialias:true, alpha:false});
  r.setPixelRatio(1); r.setSize(TCP_PIP_W, TCP_PIP_H, false); r.setClearColor(0x05080c,1);
  const pcam=new THREE.PerspectiveCamera(62, TCP_PIP_W/TCP_PIP_H, 5, 30000);
  pcam.layers.set(0);   /* 只渲染主几何 layer0, 不含主视口独占的胸前相机面板 layer1 */
  const pip={key:key, div:div, canvas:cv, renderer:r, cam:pcam,
    title:div.querySelector('.tcpPipTitle'), lastTxt:0, err:'', label:cfg.label};
  div.querySelector('.tcpPipClose').onclick=function(){ _tcpPipClose(key); };
  TCP_PIPS[key]=pip;
  return pip;
}
function _tcpPipClose(key){
  const p=TCP_PIPS[key]; if(p&&p.div) p.div.style.display='none';
  if(!Object.values(TCP_PIPS).some(q=>q&&q.div&&q.div.style.display==='block')){
    TCP_VIEW_ON=false;
    const b=document.getElementById('bTcpView');
    if(b){ b.classList.remove('on'); b.textContent='🎥 右TCP视角'; }
  }
}
function _tcpPipRender(force){
  if(!TCP_VIEW_ON) return false;
  let ok=false;
  const _rest=[];
  try{
    /* 小窗内临时打开安全通道可见性 (主视口若关着, 渲染后立即还原; 不改主界面) */
    try{ [CORR, FUTURE_CORR_GRP&&FUTURE_CORR_GRP.R, FUTURE_CORR_GRP&&FUTURE_CORR_GRP.L].forEach(g=>{ if(g&&!g.visible){ _rest.push([g,false]); g.visible=true; } }); }catch(e){}
    ['back','front'].forEach(key=>{
      const p=TCP_PIPS[key]; if(!p||!p.renderer||!p.div||p.div.style.display==='none') return;
      try{
        const thisOk=_tcpViewUpdate(p.cam, key);
        ok=thisOk||ok;
        const now=performance.now();
        if(p.title && (force || now-p.lastTxt>400)){
          p.lastTxt=now;
          const d=TCP_VIEW_DBG[key]||{};
          let s='🎥 TCP '+p.label+' · 45°俯视(大地固定)';
          if(d.tcp) s+=' · TCP '+JSON.stringify(d.tcp)+' · '+(d.bias==='behind'?'从后向前':'从前向后');
          else s+=' · 等待右臂位姿';
          p.title.textContent=s;
        }
        p.renderer.render(scene, p.cam);
        p.err='';
      }catch(e){ try{ p.err=String((e&&e.message)||e); if(p.title) p.title.textContent='🎥 TCP '+p.label+' · 出错: '+p.err; }catch(_e){} }
    });
    _rest.forEach(pp=>{ try{ pp[0].visible=pp[1]; }catch(e){} });
  }catch(e){ try{ _rest.forEach(pp=>{ try{ pp[0].visible=pp[1]; }catch(_e){} }); }catch(_e){} }
  return ok;
}
function _tcpViewSet(on){
  on=!!on; if(on===TCP_VIEW_ON){ if(on) _tcpPipRender(true); return TCP_VIEW_ON; }
  TCP_VIEW_ON=on;
  const b=document.getElementById('bTcpView');
  if(on){
    ['back','front'].forEach(k=>{ const p=_tcpPipEnsure(k); p.div.style.display='block'; });
    _tcpPipRender(true);
  } else {
    TCP_VIEW_DBG={back:{}, front:{}};
    ['back','front'].forEach(k=>{ const p=TCP_PIPS[k]; if(p&&p.div) p.div.style.display='none'; });
  }
  if(b){ b.classList.toggle('on',on); b.textContent= on?'🎥 右TCP视角 ✓':'🎥 右TCP视角'; }
  return TCP_VIEW_ON;
}
window.__TCP_VIEW_SET=_tcpViewSet;
window.__TCP_VIEW={get on(){return TCP_VIEW_ON;}, set:_tcpViewSet, dbg:()=>TCP_VIEW_DBG, pip:()=>TCP_PIPS};
/* 总览各视角画面: HMI 父页调用 __S.viewFrame(name,w,h) 取 JPEG dataURL (独立小渲染器, 不动主相机)
   name = wristL|wristR|topcam|top|rearcam (固定机位与 ?cam= 完全同口径) */
const _VCAM={L:null,R:null,topcam:null,top:null,topall:null,rearcam:null,ringF:null,ringB:null,headF:null,headB:null,headL:null,headR:null,chest:null,flipL:null,flipR:null}; let _WR=null, _WR_SIZE=[0,0];
function camPresetPose(name, c){
  const orbit=(tx,ty,tz,yawRad,pitchRad,dist,fov)=>{
    const cp=Math.cos(pitchRad), sp=Math.sin(pitchRad);
    c.position.set(tx+dist*cp*Math.cos(yawRad), ty+dist*cp*Math.sin(yawRad), tz+dist*sp);
    c.up.set(0,0,1); c.lookAt(tx,ty,tz); c.fov=fov; c.updateProjectionMatrix();
  };
  if(name==='topcam'){ const _cx=(D.table&&D.table.pos_mm?D.table.pos_mm[0]:650); orbit(_cx,250,0, Math.PI, 48*Math.PI/180, 943, 58); return true; }
  if(name==='topall'){
    /* 对象感知专用高俯视全场景: 覆盖黄桌/灰桌/flipN/flipS/左右三工位治具 (800x450 上限) */
    c.position.set(250,250,3000); c.up.set(0,1,0); c.lookAt(250,250,0);
    c.fov=45; c.near=1; c.far=30000; c.updateProjectionMatrix(); return true;
  }
  if(name==='top'){ const _cx=(D.table&&D.table.pos_mm?D.table.pos_mm[0]:650); orbit(_cx,250,0, -Math.PI/2, 88*Math.PI/180, 2000, 38); return true; }
  if(name==='rearcam'){ const gx=(TABLE_GRAY&&TABLE_GRAY.pos)?TABLE_GRAY.pos[0]:-660;
    orbit(gx,250,0, 0, 48*Math.PI/180, 943, 58); return true; }
  if(name==='headF' || name==='headB' || name==='headL' || name==='headR' || name==='chest'){
    const mc=(window.__TSC&&window.__TSC.marvinCams)||null;
    const g=mc&&mc[name==='chest'?'CHEST':name.slice(4)]; if(!g) return false;
    g.updateWorldMatrix(true,true);
    const p=new THREE.Vector3().setFromMatrixPosition(g.matrixWorld);
    const rq=new THREE.Quaternion().setFromRotationMatrix(g.matrixWorld);
    const dir=new THREE.Vector3(1,0,0).applyQuaternion(rq).normalize();
    const up=new THREE.Vector3(0,0,1).applyQuaternion(rq).normalize();
    const side=(name==='headL'||name==='headR');
    const off=name==='chest'?0.8:(side?34:43);
    c.position.copy(p).addScaledVector(dir, off);
    c.up.copy(up);
    c.lookAt(c.position.clone().addScaledVector(dir, 1000));
    c.fov=name==='chest'?58:(side?68:55); c.near=5; c.far=30000; c.updateProjectionMatrix();
    return true;
  }
  if(name==='ringF' || name==='ringB'){        /* 顶视柱上方 φ200 安装环: 前/后环视相机 (D435 90×25×25, 俯 45°) */
    const rp=(window.__TSC&&window.__TSC.camRing)||null;
    const o=rp&&rp.userData?(name==='ringF'?rp.userData.camFront:rp.userData.camBack):null;
    if(!o) return false;
    o.updateWorldMatrix(true,true);
    let cp=o; while(cp.children.length===1 && cp.children[0]&&cp.children[0].isGroup) cp=cp.children[0];
    const m=cp.matrixWorld;
    const p=new THREE.Vector3().setFromMatrixPosition(m);
    const rq=new THREE.Quaternion().setFromRotationMatrix(m);
    const dir=new THREE.Vector3(1,0,0).applyQuaternion(rq).normalize();
    const up=new THREE.Vector3(0,0,1).applyQuaternion(rq).normalize();
    c.position.copy(p).addScaledVector(dir, 13.5);     /* 镜头前表面 (机身深 25/2 + 面板 1) */
    c.up.copy(up);
    c.lookAt(c.position.clone().addScaledVector(dir, 1000));
    c.fov=58; c.near=5; c.far=30000; c.updateProjectionMatrix();
    return true;
  }
  if(name==='flipL' || name==='flipR'){
    /* 左/右翻转电机专用视角: 从外侧斜上方看 flipN(+Y, 双面长叉) / flipS(-Y) */
    const uid=(name==='flipL')?'flipN':'flipS';
    const units=((D.flip_motors&&D.flip_motors.units)||[]);
    const u=units.find(x=>x&&x.id===uid)||null;
    const ax=(u&&u.fork_axis)||[91.0,(uid==='flipN'?980.0:-489.0),200.0];
    const tx=ax[0]-60.0, ty=ax[1], tz=Math.max(120.0, ax[2]-80.0);   /* 电机本体~叉夹持区中心 */
    const sgn=(name==='flipL')?1:-1;
    c.position.set(tx+160, ty+sgn*430, tz+290);
    c.up.set(0,0,1); c.lookAt(tx,ty,tz);
    c.fov=58; c.near=5; c.far=30000; c.updateProjectionMatrix();
    return true;
  }
  return false;
}
window.__ZMAX_CAM_PRESET__ = camPresetPose;   /* 供合成数据脚本复用 HMI 实际相机位姿 */
function renderViewFrame(name, W, H){
  let key=String(name||'');
  if(key==='wristL') key='L'; else if(key==='wristR') key='R';
  if(!Object.prototype.hasOwnProperty.call(_VCAM,key)) return null;
  W=Math.max(120, Math.min(800, W|0||360)); H=Math.max(68, Math.min(450, H|0||203));
  if(!_WR){
    _WR=new THREE.WebGLRenderer({antialias:true, alpha:false, preserveDrawingBuffer:true});
    _WR.setPixelRatio(1); _WR.setClearColor(0x05080c,1);
  }
  if(_WR_SIZE[0]!==W || _WR_SIZE[1]!==H){ _WR.setSize(W,H,false); _WR_SIZE=[W,H]; }
  if(!_VCAM[key]) _VCAM[key]=new THREE.PerspectiveCamera(58, W/H, 1, 30000);
  const wc=_VCAM[key]; wc.aspect=W/H; wc.updateProjectionMatrix();
  const ok=(key==='L'||key==='R')?wristPose(key,wc):camPresetPose(key,wc);
  if(!ok) return null;
  /* 对象感知 topall 用浅底渲染: 暗色机体/治具才不会和深色背景连成一块 (其余视角保持原深色底) */
  const _lightBg=(key==='topall');
  if(_lightBg) _WR.setClearColor(0xf4f1e8,1);
  const _hid=[]; try{ [VIS_MARKS,CORR,WP_GRP,YOLO_LAYER].forEach(g=>{ if(g){ _hid.push([g,g.visible]); g.visible=false; } }); }catch(e){}
  _WR.render(scene, wc);
  _hid.forEach(function(pair){ try{ pair[0].visible=pair[1]; }catch(e){} });
  const _out=_WR.domElement.toDataURL('image/jpeg', 0.72);
  if(_lightBg) _WR.setClearColor(0x05080c,1);
  return _out;
}
function renderWristFrame(side, W, H){ return renderViewFrame(side, W, H); }
/* ---------- 上料动作 (24 步, 右臂): 规划数据 + IK + 播放 ---------- */
const matMetal=new THREE.MeshStandardMaterial({color:0xcdd5dd, roughness:.35, metalness:.55});
const matPlast=new THREE.MeshStandardMaterial({color:0x2b333d, roughness:.7});
const matRing =new THREE.MeshStandardMaterial({color:0x2ee05f, roughness:.55, emissive:0x0d5c25});
const matHole =new THREE.MeshStandardMaterial({color:0x0d2f16, roughness:.9});
const matRingRed =new THREE.MeshStandardMaterial({color:0xe5484d, roughness:.55, emissive:0x5c1014});
const matHoleRed =new THREE.MeshStandardMaterial({color:0x4a0d0d, roughness:.9});
const matRingYellow=new THREE.MeshStandardMaterial({color:0xf2c31a, roughness:.5, emissive:0x6b5200});
const matHoleYellow=new THREE.MeshStandardMaterial({color:0x4a3a0a, roughness:.9});
const matHeatsink=new THREE.MeshStandardMaterial({color:0x1b2229, roughness:.5, metalness:.65});
const statEl=document.getElementById('stat');window.__STAT_GET=function(){ try{ return statEl.textContent||''; }catch(e){ return ''; } };
let PLAN=null, MODMESH=[], KF=null, LOADGEN=0;
const PLAY={on:false, k:0, t:0, speed:1, lastT:0, frame:0};

/* ════════ 执行链: 每拍调用 manifold /correct (安全层真实生效) ════════
   安全段 approach/pick/lift: 每 80ms 把当前 TCP 真值 + 力(现在 sim_zero) 送 /space/tray/scene/exec_correct
   (内部同进程调用 space_manifold_service.post_correct) → 把 delta 转成关节偏置并入实际轨迹;
   over/place/retreat 不施加安全修正, 落槽仍由精准层/精确 IK 目标负责。 */
const EXEC={on:true, force_src:'sim_zero', force:{R:[0,0,0,0,0,0], L:[0,0,0,0,0,0]},
            calls:0, lastT:0};
EXEC.setForce=function(side, arr){ EXEC.force[side]=Array.isArray(arr)?arr.slice(0,6):[0,0,0,0,0,0]; };
window.__EXEC=EXEC; window.__EXEC_LAST=null;
function _execActiveWp(wp){ return wp==='approach'||wp==='pick'||wp==='lift'; }
function execResetSide(sd, st){
  const ex={step:(st&&st.i!=null)?st.i:null, corridor_id:null, ready:false, req:false, calls:0,
            busy:false, lastT:0, cursorInit:false, qBias:[0,0,0,0,0,0],
            delta:[0,0,0], corrOff:[0,0,0], error:null, metrics:null,
            warning:null, error_mm:null, error_norm_mm:null, s_mm:null, index:null, V:null, force_n:null,
            sHint:null, traj:null, wpIdx:null};
  sd.exec=ex;
  if(!EXEC.on || !st || st.kind!=='mod' || !st.wps || st.wps.length<5) return;
  if(!sd.corrMap) sd.corrMap={};
  if(sd.corrMap[st.i]){
    execBindCorr(sd, ex, sd.corrMap[st.i], st);
    return;
  }
  ex.req=true;
  if(!sd._pref) execPrefetchSide(sd);
}
/* 预取本条臂所有 mod 步的安全通道 (每条约 40ms; 播放期间随时可用, 避免迟到的第一拍跨过折返) */
function execPrefetchSide(sd){
  if(!EXEC.on || !sd || !sd.plan || sd._pref) return;
  sd._pref=true; if(!sd.corrMap) sd.corrMap={};
  (async function(){
    const steps=sd.plan.steps||[];
    for(const st of steps){
      if(!EXEC.on) break;
      if(!st || st.kind!=='mod' || !st.wps || st.wps.length<5) continue;
      if(sd.corrMap[st.i]) continue;
      const pick=st.wps[1]&&st.wps[1].xyz, place=st.wps[4]&&st.wps[4].xyz;
      if(!pick||!place) continue;
      try{
        const r=await fetch('/space/tray/scene/exec_corridor',{method:'POST',headers:{'content-type':'application/json'},
          body:JSON.stringify({side:sd.arm, step:st.i, task_id:'TRAY_SCENE_EXEC',
            start_pose:{x:pick[0],y:pick[1],z:pick[2]},
            goal_pose:{x:place[0],y:place[1],z:place[2]}})});
        const j=await r.json();
        if(j && j.ok && j.corridor_id){
          sd.corrMap[st.i]={corridor_id:j.corridor_id, metrics:j.metrics, engine:j.engine, trajectory:j.trajectory||null};
          if(sd.exec && sd.exec.step===st.i && !sd.exec.ready){
            execBindCorr(sd, sd.exec, sd.corrMap[st.i], st);
          }
        }
      }catch(e){ /* 单步预取失败: 该步 execResetSide 会再触发一轮预取 */ }
    }
    sd._pref=false;
  })();
}
function execResetAll(){
  EXEC.calls=0; window.__EXEC_LAST=null;
  SIDES.forEach(function(sd){
    sd.exec=null; sd.corrMap={}; sd._pref=false;
    if(sd.plan && sd.plan.steps && sd.plan.steps[0]) execResetSide(sd, sd.plan.steps[0]);
    execPrefetchSide(sd);
  });
}
function execCorrectTick(sd, tcp, a){
  const ex=sd.exec;
  if(!EXEC.on || !ex || !ex.ready || !ex.corridor_id || !tcp) return;
  if(!_execActiveWp(a.wp)) return;
  const now=performance.now();
  if(ex.busy || (now-(ex.lastT||0))<50) return;
  ex.lastT=now; ex.busy=true;
  const body={corridor_id:ex.corridor_id, side:sd.arm,
    current_pose:{x:tcp.x,y:tcp.y,z:tcp.z},
    force_torque:(EXEC.force[sd.arm]||[0,0,0,0,0,0]).slice(),
    law:'natural_gradient', reset_cursor:!ex.cursorInit};
  if(ex.sHint!=null) body.cursor_s_mm=+ex.sHint.toFixed(2);
  ex.cursorInit=true;
  const reqTcp=[tcp.x, tcp.y, tcp.z];
  fetch('/space/tray/scene/exec_correct',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)})
    .then(r=>r.json()).then(function(j){
      if(sd.exec!==ex) return;
      ex.busy=false;
      if(!PLAY.on) return;                 // 已停止/复位: 迟到的响应不再改执行目标
      if(j && j.ok){
        const d=[+j.delta_x||0, +j.delta_y||0, +j.delta_z||0];
        ex.delta=d; ex.error_mm=j.error_mm; ex.error_norm_mm=j.error_norm_mm;
        ex.warning=j.warning; ex.s_mm=j.s_mm; ex.index=j.index; ex.V=j.V; ex.force_n=j.force_n;
        ex.calls++; EXEC.calls++;
        const arm=ARMS[sd.arm];
        if(j.error_norm_mm!=null && j.error_norm_mm>60){
          /* 安全闸: 参考点与当前位姿差 >60mm (游标/坐标错位) 不施加修正, 防止把臂解飞 */
          ex.warning=String(j.warning||'')+',out_of_sync_hold';
          ex.qBias=[0,0,0,0,0,0];
          ex.error_norm_mm=j.error_norm_mm; ex.error_mm=j.error_mm;
          ex.delta=[0,0,0];
          window.__EXEC_LAST={kind:'correct',side:sd.arm,step:ex.step,corridor_id:ex.corridor_id,
            calls:ex.calls,delta:[0,0,0],hold:true,error_norm_mm:j.error_norm_mm,warning:ex.warning,t:performance.now()};
          return;
        }
        if(arm){
          /* ikSolve 的 target 是基座相对坐标 (urdfFK 不含 base 偏移); reqTcp 是世界坐标,
             所以先减 base 再解, 否则 L 臂会偏 500mm 把关节解飞.
             tol=0.05mm: 默认 ikSolve 早停 2.5mm 会把 1~2mm 的 correct 增量直接吞掉 (qBias 恒 0). */
          const bx=(arm.base&&arm.base[0])||0, by=(arm.base&&arm.base[1])||0, bz=(arm.base&&arm.base[2])||0;
          /* 关键: 响应可能比请求晚几十 ms, 臂已沿关键帧前进 (实测 FK(arm.q) 与 reqTcp 差 35~57mm);
             所以 IK 必须从**当前** arm.q 解到 **当前** arm.tcp + delta, 不能拿旧 reqTcp 当目标,
             否则每次解出 0.05~0.2rad 的大偏差, 高速时位姿跑飞并被 >60mm 安全闸拦成 hold. */
          const cur=arm.tcp||reqTcp;
          const tgt=[cur[0]+d[0]-bx, cur[1]+d[1]-by, cur[2]+d[2]-bz];
          const mfk=urdfFK(arm.q)['tool1'].t;
          const fkt=[mfk[0]*1000+bx, mfk[1]*1000+by, mfk[2]*1000+bz];
          const qNew=ikSolveLocal(arm.q.slice(), tgt, 8);
          const oldBias=ex.qBias||[0,0,0,0,0,0];
          const baseQ=arm.q.map((v,i)=>v-oldBias[i]);
          ex.qBias=qNew.map((v,i)=>Math.max(-0.6, Math.min(0.6, v-baseQ[i])));
          ex.last_qd=+Math.max.apply(null, ex.qBias.map((v,i)=>Math.abs(v-oldBias[i]))).toFixed(5);
          ex.last_tcp=[cur[0],cur[1],cur[2]]; ex.last_tgt=tgt.slice();
          ex.last_hint=body.cursor_s_mm; ex.last_target=j.target||null;
          ex.last_fk=+Math.hypot(fkt[0]-cur[0],fkt[1]-cur[1],fkt[2]-cur[2]).toFixed(3);
          const mn=urdfFK(qNew)['tool1'].t;
          ex.last_ikres=+Math.hypot(tgt[0]-(mn[0]*1000),tgt[1]-(mn[1]*1000),tgt[2]-(mn[2]*1000)).toFixed(3);
          ex.corrOff[0]+=d[0]; ex.corrOff[1]+=d[1]; ex.corrOff[2]+=d[2];
          for(let k=0;k<3;k++) ex.corrOff[k]=Math.max(-30, Math.min(30, ex.corrOff[k]));
        }
        window.__EXEC_LAST={kind:'correct',side:sd.arm,step:ex.step,corridor_id:ex.corridor_id,
          calls:ex.calls,delta:d,corr_off:ex.corrOff.slice(),error_mm:ex.error_mm,
          error_norm_mm:ex.error_norm_mm,warning:ex.warning,s_mm:ex.s_mm,index:ex.index,
          force_n:ex.force_n,force_src:EXEC.force_src,t:performance.now()};
      } else {
        ex.error=(j&&(j.err||(j.detail&&j.detail.detail)||'exec_correct failed'))||'exec_correct failed';
      }
    }).catch(function(e){ ex.busy=false; ex.error=String(e); });
}

/* 单模块合并为 1 个 mesh (顶点色), 不再 5~13 个独立 Mesh:
   810 个模块 → 由约 4000+ 次 draw call 降到 810 次, 软件 WebGL 下渲染从 ~7fps 提到 ~30fps.
   几何按绿/红/黄三种变体缓存, 所有同色模块共享同一份 BufferGeometry + 材质. */
const _MODGEO={}, _MOD_VCOL=new THREE.MeshStandardMaterial({vertexColors:true, roughness:.55, metalness:.35});
function _moduleGeo(md, ringVariant){
  const key=ringVariant+'|'+md.L+'|'+md.W+'|'+md.H+'|'+md.fMetal+'|'+md.fPlast+'|'+md.ring_h+'|'+md.holeL+'|'+md.holeW;
  if(_MODGEO[key]) return _MODGEO[key];
  const red=(ringVariant==='red'), yellow=(ringVariant==='yellow');
  const L=md.L, W=md.W, H=md.H, rh=md.ring_h;
  const xA=-L/2, xB=xA+L*md.fMetal, xC=xA+L*md.fPlast, xD=L/2;
  const pos=[], nor=[], col=[]; const _c=new THREE.Color();
  const addB=(w,d,h,cx,cy,cz,hex)=>{
    const bg=new THREE.BoxGeometry(Math.max(1,w),Math.max(1,d),Math.max(1,h));
    const g=bg.toNonIndexed(); const p=g.attributes.position.array, n=g.attributes.normal.array;
    _c.setHex(hex);
    for(let i=0;i<p.length;i+=3){ pos.push(p[i]+cx,p[i+1]+cy,p[i+2]+cz); nor.push(n[i],n[i+1],n[i+2]); col.push(_c.r,_c.g,_c.b); }
    g.dispose(); bg.dispose();
  };
  addB(xB-xA, W, H, (xA+xB)/2,0,0, 0xcdd5dd);                 // 金属
  addB(xC-xB, W, H, (xB+xC)/2,0,0, 0x2b333d);                 // 塑胶
  const ringZ = (red||yellow) ? (H-rh)/2 : (rh-H)/2;
  addB(xD-xC, W, rh, (xC+xD)/2,0,ringZ, yellow?0xf2c31a:(red?0xe5484d:0x2ee05f));
  const holeL=Math.max(1,md.holeL!=null?md.holeL:(xD-xC)-9.0);
  const holeW=Math.max(1,md.holeW!=null?md.holeW:W*0.48);
  const holeHex = yellow?0x4a3a0a:(red?0x4a0d0d:0x0d2f16);
  const zTop=(red||yellow)?(H/2):(-H/2+rh), zBot=(red||yellow)?(H/2-rh):(-H/2);
  addB(holeL,holeW,0.6,(xC+xD)/2,0,zTop+0.05-0.3,holeHex);
  addB(holeL,holeW,0.6,(xC+xD)/2,0,zBot+0.3-0.05,holeHex);
  if(yellow){
    const hx0=-68.0, hx1=-4.0, hcx=(hx0+hx1)/2, hL=hx1-hx0, hW=18.0, baseT=2.0, finH=6.0, nFin=7, finT=1.4;
    addB(hL,hW,baseT,hcx,0,H/2+baseT/2,0x1b2229);
    const pitch=hW/nFin;
    for(let k=0;k<nFin;k++){
      const yc=-hW/2+finT/2+k*pitch;
      addB(hL,finT,finH,hcx,yc,H/2+baseT+finH/2,0x1b2229);
    }
  }
  const geo=new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos,3));
  geo.setAttribute('normal',   new THREE.Float32BufferAttribute(nor,3));
  geo.setAttribute('color',    new THREE.Float32BufferAttribute(col,3));
  geo.computeBoundingSphere();
  _MODGEO[key]=geo; return geo;
}
function makeModule(md, xyz, ringVariant){
  ringVariant=ringVariant||'green';
  const g=new THREE.Group();
  g.add(new THREE.Mesh(_moduleGeo(md,ringVariant), _MOD_VCOL));
  g.userData=Object.assign({},g.userData||{},{isModule:true, ring:ringVariant});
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
    const g=makeModule(D.module, m.xyz, m.ring||'green'); MODALL.push(g);
    g.userData.home=m.xyz.slice();                 // 看门狗归位用: 这只件的"原件位"世界坐标
    const pz=m.pan_xyz||[m.pan[0],m.pan[1],20];
    MODBY[pz.map(v=>Math.round(v*10)/10).join('|')+'|'+m.k]=g;
    if(m.id) MODBY_ID[m.id]=g;
    const pm=PAN_IDX[pz.map(v=>Math.round(v*10)/10).join('|')];
    if(pm) mountTo(g, pm, m.xyz[0], m.xyz[1], m.xyz[2]);
  });
}

/* ════════ 翻转电机 + 长叉夹爪 ×2 (D.flip_motors): 黑色机器人两侧桌面, 4×M8 螺栓固定, 夹光模块翻转 0..180° ════════ */
const FLIP_UNITS=[];
function buildFlipMotor(u){
  const g=new THREE.Group(); g.name='flipMotor_'+u.id;
  const T=(u.plate&&u.plate.size?u.plate.size[2]:12), az=u.fork_axis[2];
  const dual=!!u.dual_fork;               // 前后双面翻转夹爪: 电机本体下沉让出后叉通道
  const bodyZ=dual?-90:0;
  const mSteel=new THREE.MeshStandardMaterial({color:0xb8c2cc,roughness:.35,metalness:.6});
  const mDark =new THREE.MeshStandardMaterial({color:0x2b333d,roughness:.55,metalness:.35});
  const mBlack=new THREE.MeshStandardMaterial({color:0x141b22,roughness:.65,metalness:.25});
  const mBelt =new THREE.MeshStandardMaterial({color:0x1d3b35,roughness:.88});
  const mBolt =new THREE.MeshStandardMaterial({color:0xdfe6ec,roughness:.3,metalness:.75});
  /* 底板 (桌面螺栓固定) + 4×M8 (平垫 + 六角头) */
  const pl=box(u.plate.size[0],u.plate.size[1],T,mSteel);
  pl.position.set(u.plate.center_local[0],u.plate.center_local[1],-az+T/2); pl.name='basePlate'; g.add(pl);
  const topZ=-az+T;
  (u.bolts_local||[]).forEach(([bx,by])=>{
    const ws=new THREE.Mesh(new THREE.CylinderGeometry(9.5,9.5,2.2,18),mBolt);
    ws.rotation.x=Math.PI/2; ws.position.set(bx,by,topZ+1.1); ws.name='washerM8'; g.add(ws);
    const hd=new THREE.Mesh(new THREE.CylinderGeometry(7.2,7.2,8.5,6),mBolt);
    hd.rotation.x=Math.PI/2; hd.position.set(bx,by,topZ+2.2+4.25); hd.name='boltM8'; g.add(hd);
  });
  /* 平躺低底块: 贴底板托住电机 (无高立柱; 140×86×H 低座, 电机卧式水平放上面) */
  const colTop=bodyZ-41, colBot=topZ, colH=Math.max(1,colTop-colBot);
  const col=box(140,86,colH,mDark); col.position.set(-96,0,(colTop+colBot)/2); col.name='motorBase'; g.add(col);
  /* 翻转电机本体 (EPAS 集成伺服): 长 150×82×82, 轴线沿 X; 后端盖 + 前端法兰 + 耦合 */
  const mb=box(150,82,82,mBlack); mb.position.set(-96,0,bodyZ); mb.name='flipMotorBody'; g.add(mb);
  [-1,1].forEach(sz=>{ for(let k=0;k<4;k++){ const fin=box(140,3,10,mDark);
    fin.position.set(-96, sz*28, bodyZ+sz*(41+1)); } });
  const cap=new THREE.Mesh(new THREE.CylinderGeometry(30,30,10,24),mDark);
  cap.rotation.z=Math.PI/2; cap.position.set(-176,0,bodyZ); cap.name='motorRearCap'; g.add(cap);
  const fl=new THREE.Mesh(new THREE.CylinderGeometry(48,48,10,36),mSteel);
  fl.rotation.z=Math.PI/2; fl.position.set(-26,0,bodyZ); fl.name='motorFlange'; g.add(fl);
  if(dual){
    /* 下沉电机 → 上方转轴 的传动立座 (让出后叉摆动空间) */
    const drv=box(36,28,88,mDark); drv.position.set(-18,0,-46); drv.name='driveRiser'; g.add(drv);
  }
  /* 轴毂 φ84×26 + 夹持板 40×68×8 (接电机输出端) */
  const hub=new THREE.Mesh(new THREE.CylinderGeometry(42,42,26,36),mSteel);
  hub.rotation.z=Math.PI/2; hub.position.set(0,0,0); hub.name='hub84'; g.add(hub);
  const cp=box(8,u.plate?40:40,68,mSteel); cp.position.set(-17,0,0); cp.name='clampPlate'; g.add(cp);
  for(let i=0;i<6;i++){ const a=i*Math.PI/3;
    const b=new THREE.Mesh(new THREE.CylinderGeometry(3.2,3.2,4,12),mBolt);
    b.rotation.z=Math.PI/2; b.position.set(14,35*Math.cos(a),35*Math.sin(a)); g.add(b);
  }
  /* 长叉夹爪: 两指沿 +X 指向黄色桌子; 两指在 ±Y 对称, 中间中心线与旋转轴 X 重合;
     叉指 100×34×22; 光模块长轴沿 X 居中夹在两指间, 模块中心也在 X 轴上, 绕 X 自转翻面 */
  const fg=new THREE.Group(); fg.name='forkRot'; g.add(fg);
  const gap=(u.gap!=null?u.gap:24), tW=34, tL=100, beamOver=12;
  const yc0=gap/2+tW/2;                  // 指中心 ±Y = ±29
  const x0=40;                            // 指根位置 (让开 φ84 轴毂)
  const xc=x0+tL/2;                       // 指中心 X = 90
  /* 尾部横梁: 中央留 24mm 槽让光模块穿过, 两侧梁连两指 */
  const beamY=(tW+beamOver);
  [-1,1].forEach(sg=>{
    const bm=box(26, beamY, 40, mDark);
    bm.position.set(x0-13, sg*(gap/2+beamY/2), 0); bm.name='beam'; fg.add(bm);
  });
  [-1,1].forEach(sg=>{
    const yc=sg*yc0;
    [[-7.5,7,mSteel],[0,8,mBelt],[7.5,7,mSteel]].forEach(([zc,h,m])=>{
      const t=box(tL,tW,h,m); t.position.set(xc,yc,zc); t.name='tine'; fg.add(t);
    });
    for(let k=0;k<4;k++){
      const s=new THREE.Mesh(new THREE.CylinderGeometry(2.5,2.5,3,10),mBolt);
      s.position.set(x0+14+k*((tL-28)/3), sg*(gap/2+tW+1.2), 0); s.name='m4'; fg.add(s);
    }
  });
  /* 前后双面翻转夹爪 (dual_fork): 同一旋转轴 −X 侧再装一副对称长叉夹爪, 前后都能夹光模块 */
  if(dual){
    [-1,1].forEach(sg=>{
      const bm=box(26, beamY, 40, mDark);
      bm.position.set(-(x0-13), sg*(gap/2+beamY/2), 0); bm.name='beamRear'; fg.add(bm);
    });
    [-1,1].forEach(sg=>{
      const yc=sg*yc0;
      [[-7.5,7,mSteel],[0,8,mBelt],[7.5,7,mSteel]].forEach(([zc,h,m])=>{
        const t=box(tL,tW,h,m); t.position.set(-xc,yc,zc); t.name='tineRear'; fg.add(t);
      });
      for(let k=0;k<4;k++){
        const sc=new THREE.Mesh(new THREE.CylinderGeometry(2.5,2.5,3,10),mBolt);
        sc.position.set(-(x0+14+k*((tL-28)/3)), sg*(gap/2+tW+1.2), 0); sc.name='m4Rear'; fg.add(sc);
      }
    });
  }
  const mod=new THREE.Group(); mod.name='clampedModule';
  { const md=D.module, L=md.L, W=md.W, H=md.H, rh=md.ring_h;
    const xA=-L/2, xB=xA+L*md.fMetal, xC=xA+L*md.fPlast, xD=L/2;
    const bx=(x0,x1,h,mat,z)=>{ const m=new THREE.Mesh(new THREE.BoxGeometry(Math.max(1,x1-x0),W,h),mat);
      m.position.set((x0+x1)/2,0,z||0); mod.add(m); };
    bx(xA,xB,H,matMetal); bx(xB,xC,H,matPlast); bx(xC,xD,rh,matRing,(rh-H)/2);
  }
  /* 模块中心在旋转轴上 (y=0,z=0), 长轴沿 X; 翻转只改变滚转角, 不甩动位置 */
  const clampX=x0+tL*0.80;                 // 向外靠叉尖: 模块后端离电机/横梁更远, 仍夹在两指 100mm 内
  mod.position.set(clampX,0,0); fg.add(mod);
  let clampRear=null;
  if(dual){
    clampRear=mod.clone(true); clampRear.name='clampedModuleRear';
    clampRear.position.set(-clampX,0,0); clampRear.visible=false; fg.add(clampRear);
  }
  return {group:g, fork:fg, clamp:mod, clampRear:clampRear, clampX:clampX, dual:!!dual};
}
(D.flip_motors&&Array.isArray(D.flip_motors.units)?D.flip_motors.units:[]).forEach(u=>{
  const o=buildFlipMotor(u);
  o.group.position.set(u.fork_axis[0],u.fork_axis[1],u.fork_axis[2]);
  o.group.rotation.z=(u.yaw_deg||0)*Math.PI/180;
  scene.add(o.group);
  FLIP_UNITS.push({id:u.id, group:o.group, fork:o.fork, axis:u.fork_axis.slice(), theta:0,
                   defaultTheta:(u.theta_default!=null?+u.theta_default:90), gap:(u.gap!=null?u.gap:24),
                   yawDeg:(u.yaw_deg||0), yawRad:(u.yaw_deg||0)*Math.PI/180,
                   clamp:o.clamp, clampRear:o.clampRear, dual:!!o.dual, clampX:o.clampX});
});
window.__TSC=window.__TSC||{}; window.__TSC.flipMotors=FLIP_UNITS;
function setFlipTheta(d){
  d=Math.max(0,Math.min(180,+d||0));
  FLIP_UNITS.forEach(u=>{ u.theta=d; u.fork.rotation.x=d*Math.PI/180; });
  const rng=document.getElementById('flipRng'), val=document.getElementById('flipVal'), btn=document.getElementById('bFlip');
  if(rng) rng.value=d;
  if(val) val.textContent='θ '+Math.round(d)+'°';
  if(btn) btn.textContent='🔄 翻转电机 '+Math.round(d)+'°';
  try{ draw(); }catch(e){}
}
(function(){
  const btn=document.getElementById('bFlip'), pn=document.getElementById('flip');
  if(!btn||!pn) return;
  const rng=document.getElementById('flipRng'), val=document.getElementById('flipVal'), pb=document.getElementById('flipPlay');
  btn.onclick=()=>{ const on=!pn.classList.contains('on'); pn.classList.toggle('on',on); btn.classList.toggle('on',on); };
  if(rng) rng.oninput=()=>setFlipTheta(rng.value);
  pn.querySelectorAll('[data-th]').forEach(b=>b.onclick=()=>setFlipTheta(+b.dataset.th));
  if(pb) pb.onclick=()=>{ const t0=performance.now(), dur=Math.round(1600/3); pb.disabled=true; setFlipTheta(0);
    (function step(t){ const f=Math.min(1,(t-t0)/dur); const e=f<0.5?2*f*f:1-Math.pow(-2*f+2,2)/2;
      setFlipTheta(180*e);
      if(f<1) requestAnimationFrame(step); else { setFlipTheta(180); pb.disabled=false; } })(t0);
  };
  setFlipTheta(FLIP_UNITS.length?FLIP_UNITS[0].defaultTheta:90);   /* 默认 θ=90°: 长叉水平平躺 */
})();

const JV=(URDF.joints||[]).filter(j=>j.type==='revolute'||j.type==='continuous');
const r3=a=>new THREE.Matrix3().set(a[0][0],a[0][1],a[0][2],a[1][0],a[1][1],a[1][2],a[2][0],a[2][1],a[2][2]);
function ikSolve(q0, target, iters, tol){
  const q=q0.slice(), T=new THREE.Vector3(target[0],target[1],target[2]);
  const tolMm=(tol==null)?2.5:tol;
  for(let it=0; it<(iters||45); it++){
    const M0=urdfFK(q), t0=M0['tool1'].t;
    if(Math.hypot(t0[0]*1000-T.x, t0[1]*1000-T.y, t0[2]*1000-T.z)<tolMm) break;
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
      q[j]=Math.max(-3.25, Math.min(3.25, q[j]+Math.max(-0.35, Math.min(0.35, ang))));
    }
  }
  return q;
}
/* 执行链增量 IK: 小位移 (correct 每拍 ≤2mm) 用阻尼最小二乘/最小范数, 只动必要的关节;
   ikSolve (CCD) 会把 1mm 增量解成 0.14rad 的腕/肘空转 (实测 qBias=0.14). */
function ikSolveLocal(q0, target, iters){
  const q=q0.slice(), T=[target[0],target[1],target[2]];
  const eps=1e-4, lam=100.0;
  const inv3=function(A){
    const a=A[0][0],b=A[0][1],c=A[0][2],d=A[1][0],e=A[1][1],f=A[1][2],g=A[2][0],h=A[2][1],i=A[2][2];
    const det=a*(e*i-f*h)-b*(d*i-f*g)+c*(d*h-e*g);
    if(Math.abs(det)<1e-12) return null;
    return [[(e*i-f*h)/det,(c*h-b*i)/det,(b*f-c*e)/det],
            [(f*g-d*i)/det,(a*i-c*g)/det,(c*d-a*f)/det],
            [(d*h-e*g)/det,(b*g-a*h)/det,(a*e-b*d)/det]];
  };
  for(let it=0; it<(iters||8); it++){
    const t0=urdfFK(q)['tool1'].t;
    const p0=[t0[0]*1000,t0[1]*1000,t0[2]*1000];
    const e=[T[0]-p0[0],T[1]-p0[1],T[2]-p0[2]];
    if(Math.hypot(e[0],e[1],e[2])<0.02) break;
    const J=[];
    for(let j=0;j<6;j++){
      const qp=q.slice(); qp[j]+=eps;
      const t1=urdfFK(qp)['tool1'].t;
      J.push([(t1[0]*1000-p0[0])/eps,(t1[1]*1000-p0[1])/eps,(t1[2]*1000-p0[2])/eps]);
    }
    const A=[[0,0,0],[0,0,0],[0,0,0]];
    for(let j=0;j<6;j++){ const c=J[j]; for(let r0=0;r0<3;r0++) for(let c0=0;c0<3;c0++) A[r0][c0]+=c[r0]*c[c0]; }
    A[0][0]+=lam; A[1][1]+=lam; A[2][2]+=lam;
    const inv=inv3(A); if(!inv) break;
    const y=[inv[0][0]*e[0]+inv[0][1]*e[1]+inv[0][2]*e[2],
             inv[1][0]*e[0]+inv[1][1]*e[1]+inv[1][2]*e[2],
             inv[2][0]*e[0]+inv[2][1]*e[1]+inv[2][2]*e[2]];
    const dq=[]; let mx=0;
    for(let j=0;j<6;j++){ const d=J[j][0]*y[0]+J[j][1]*y[1]+J[j][2]*y[2]; dq.push(d); mx=Math.max(mx,Math.abs(d)); }
    if(mx<1e-6) break;
    const sc=mx>0.03?0.03/mx:1;
    for(let j=0;j<6;j++) q[j]=Math.max(-3,Math.min(3,q[j]+dq[j]*sc));
  }
  return q;
}
function execBindCorr(sd, ex, en, st){
  if(!ex || !en) return;
  ex.corridor_id=en.corridor_id; ex.ready=true; ex.metrics=en.metrics||null; ex.engine=en.engine; ex.traj=en.trajectory||null;
  if(ex.traj && st && st.wps && st.wps.length>=2){
    const tr=ex.traj, idxs=[]; let from=0;
    for(const w of st.wps){
      let best=from, be=1e18;
      for(let q=from;q<tr.length;q++){
        const t=tr[q], l=Math.hypot(t.x-w.xyz[0],t.y-w.xyz[1],t.z-w.xyz[2]);
        if(l<be){ be=l; best=q; }
      }
      idxs.push(best); from=best;
    }
    ex.wpIdx=idxs;
  }
}
function tcpOf(q, base){
  const Mx=urdfFK(q), t=Mx['tool1'].t;
  return [t[0]*1000+base[0], t[1]*1000+base[1], t[2]*1000+base[2]];
}
function tcpPose6d(q, base){
  const Mx=urdfFK(q), mR=(Mx['tool1']||{}).R;
  const t=Mx['tool1'].t;
  const xyz=[t[0]*1000+base[0], t[1]*1000+base[1], t[2]*1000+base[2]];
  if(!mR) return {xyz:xyz.map(v=>+v.toFixed(2)), rpy_deg:null, quat_wxyz:null, tool_axis:null};
  const pitch=Math.asin(Math.max(-1,Math.min(1,-mR[2][0])));
  const yaw=Math.atan2(mR[1][0],mR[0][0]);
  const roll=Math.atan2(mR[2][1],mR[2][2]);
  const m4=new THREE.Matrix4().set(mR[0][0],mR[0][1],mR[0][2],0,
    mR[1][0],mR[1][1],mR[1][2],0, mR[2][0],mR[2][1],mR[2][2],0, 0,0,0,1);
  const qq=new THREE.Quaternion().setFromRotationMatrix(m4);
  return {xyz:xyz.map(v=>+v.toFixed(2)),
    rpy_deg:[roll*180/Math.PI,pitch*180/Math.PI,yaw*180/Math.PI].map(v=>+v.toFixed(2)),
    quat_wxyz:[qq.w,qq.x,qq.y,qq.z].map(v=>+v.toFixed(5)),
    tool_axis:[mR[0][2],mR[1][2],mR[2][2]].map(v=>+v.toFixed(4))};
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
  const USED=new Set();                      // 本侧已占用的件 (一只件只允许被一个步骤搬)
  // 计划源件只允许在桌面/灰桌工位区内 (x -960..950, y -550..1050); 架车上的件只由 ③ 换盘搬盘带跑,
  // 任何计划 (旧 plan.json / 视觉 / 补盘) 都不许把架顶件当上料源 (否则摘出方盘 → 像飞出来)。
  const onDesk=function(m){
    try{ const q=wpos(m); return q[0]>=-970 && q[0]<=960 && q[1]>=-560 && q[1]<=1060; }catch(e){ return false; }
  };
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
    let m=null;
    /* ① 先按计划里那只件的实测坐标找最近的件 (几何真值, 不受换盘后 id/k 排序变化影响);
       并且「一只件只能被一个步骤占用」—— 否则两只步会指到同一只件: 同一槽叠两件 (碰撞报警)
       或少搬一件 (料盘 29/30)。候选按距离排序, 取第一只还没被占用的。 */
    if(st.mod && st.mod.xyz){
      const t=st.mod.xyz, cand=[];
      modMeshes().forEach(function(g){ if(!g.visible) return; if(USED.has(g)) return; if(!onDesk(g)) return; const q=wpos(g);
        const d=(q[0]-t[0])*(q[0]-t[0])+(q[1]-t[1])*(q[1]-t[1])+(q[2]-t[2])*(q[2]-t[2]);
        if(d<=1600) cand.push([d,g]); });                 // 40mm 内候选
      cand.sort(function(a,b){ return a[0]-b[0]; });
      if(cand.length){ m=cand[0][1]; USED.add(m); }
    }
    /* ② 退路: 按 id / 盘位+序号 */
    if(!m){
      const a=(st.mod_id && MODBY_ID[st.mod_id]) || MODBY[panKey(st.pan_xyz_src||st.pan_xyz)+'|'+st.k] || null;
      if(a && !USED.has(a) && onDesk(a)){ m=a; USED.add(a); }
    }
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
function layoutLeft(){
  /* 新版布局: #seqbtns 与 #btns 统一收进左侧停靠栏 #leftDock (固定左边缘竖排, 自己滚动);
     #stat 与 #seq 面板位置由 CSS 固定 (left:208px), 不再动态往下推。 */
  const st=document.getElementById('stat');
  if(st && st.style.top) st.style.top='';
}
window.addEventListener('resize',()=>setTimeout(layoutLeft,60));
setTimeout(layoutLeft,0); setTimeout(layoutLeft,150); setTimeout(layoutLeft,500); setTimeout(layoutLeft,1200);
// 首帧时 #stage 可能还没排版(宽高为 0) ⇒ 取景算错/画布空白; 排版完再触发一次 resize
setTimeout(()=>{ try{ window.dispatchEvent(new Event('resize')); }catch(e){} },350);
// 工具条按钮换行/字体加载会改高度 ⇒ 用 ResizeObserver 跟着重排, 不然左侧会留一条空档
try{ const _ro=new ResizeObserver(()=>layoutLeft());
  ['btns','seqbtns','stat'].forEach(id=>{ const el=document.getElementById(id); if(el) _ro.observe(el); });
}catch(e){}
fetch('/space/plan/task_plan',{cache:'no-store'}).then(r=>r.json())
  .then(t=>{ try{ paintPanNumbers(t.pans||[]); draw(true); }catch(e){} }).catch(()=>{});

/* 点动作清单里的某一行 → 画那一行的轨迹 (臂通道 + 货物轨迹 + 起终点)
   再点同一行 = 收起。只读: 不动计划、不动视角。 */
let _seqSel=null;
async function showStepPath(side, step, li, frm, to){
  try{
    if(typeof wpSelectStep==='function' && side) wpSelectStep(side, step);
  }catch(e){}
  if(_seqSel && _seqSel.li===li){ corrClear(); li.classList.remove('sel'); _seqSel=null; draw(); return; }
  if(_seqSel) _seqSel.li.classList.remove('sel');
  li.classList.add('sel'); _seqSel={li:li, side:side, step:step, frm:frm, to:to};
  CORR_TOK++; CORR_AUTO_STEP=step||null; clearTimeout(_CORR_AUTO_T);
  try{
    const qs = (frm && to)
      ? ('&from='+encodeURIComponent(frm)+'&to='+encodeURIComponent(to))
      : ('&step='+Math.max(0, (step|0)-1));   // 动作行 data-step 是 1-based st.i, 服务端 step 是 0-based
    const r=await fetch('/space/tray/scene/corridor.json?side='+side+qs,{cache:'no-store'});
    const d=await r.json();
    if(!d.ok){ li.title='这一步没有可用轨迹: '+(d.err||'?'); return; }
    drawCorridor(d); draw(true);
  }catch(e){ li.title='取轨迹失败: '+e; }
}
/* 动作清单点击 → 画那一行的轨迹 (清单一再重建, 用事件委托绑一次) */
seqList.addEventListener('click', ev=>{
  const li=ev.target.closest('li[data-step]'); if(!li) return;
  showStepPath(li.dataset.side||'R', li.dataset.step!=null?+li.dataset.step:null, li,
               li.dataset.from, li.dataset.to);
});
function seqBuild(T){
  const head='<span class="ph">上料</span> 方盘 D1/D2/D3/D4 → 料盘 T1/T2 · 位姿来自 ① 视觉引导 · 两侧并行不交叉';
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
  /* 不切俯视: 全程保持用户当前视角 (老倪要求) */
  statEl.textContent='视觉扫描中 … 在桌面找方盘与料盘';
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
/* 用页面实时占用改写"上料目标槽位": 服务器按静态 payload 排的槽位, 页面搬过盘/换过盘后
   会和实际占用的槽位错开 ⇒ 有的件被放到已占槽位(两件重合 = 碰撞报警)。这里按实时 mask 重排。 */
/* 单 tray 盘场景: 左右臂共享同一只 tray ⇒ 按槽位 y 半区硬分区 (R 低 y 列 / L 高 y 列),
   任何取放路径都只能选自己半区的空槽, 防止两侧同时把件放进同一个槽里碰撞。 */
function singleTraySlotOk(side, rc){
  if(!(D && D.tray && D.tray.single)) return true;
  const nY=(D.tray.spec && D.tray.spec.nY) || 10;
  const half=Math.floor(nY/2);
  return side==='R' ? rc[1] < half : rc[1] >= nY - half;
}
/* 单 tray 盘 + 教师红环每一步的槽位动态分配: 不按左右硬切死 (4吸盘换盘后还需要连续 4 槽),
   改为每拍从全部空槽里给两侧分配互不重叠的槽 (4吸盘侧先挑连续 4 槽窗口, 单吸盘侧再挑剩余端头)。 */
function _singleTrayFreeSlots(){
  const sp=D.tray.spec, occ=trayOccupancy(), o=occ['R']||occ['L'];
  const out=[]; if(!(sp && o && TRAYBY_ID['R_tray1'])) return out;
  for(let r=0;r<sp.nX;r++) for(let c=0;c<sp.nY;c++){
    const bit=(1<<(r*sp.nY+c)); if(o.mask & bit) continue;
    const p=traySlotWorld('R_tray1',[r,c]); if(!p || p[0]>860) continue;
    out.push({rc:[r,c], xyz:p});
  }
  return out;
}
function _pickRowWindow(pool, side, n){
  const rows={}; pool.forEach(s=>{ (rows[s.rc[0]]=rows[s.rc[0]]||[]).push(s); });
  let best=null;
  Object.keys(rows).map(Number).forEach(r=>{
    const arr=rows[r].sort((a,b)=>a.rc[1]-b.rc[1]);
    for(let j=0;j+n<=arr.length;j++){
      const w=arr.slice(j,j+n); let ok=true;
      for(let k=1;k<n;k++) if(w[k].rc[1]!==w[0].rc[1]+k){ ok=false; break; }
      if(!ok) continue;
      const sy=w.map(s=>s.xyz[1]);
      const score=sy[0]+sy[n-1];
      if(!best || (side==='R' ? score<best.score : score>best.score)) best={w:w, score:score};
    }
  });
  return best ? best.w : null;
}
function _allocAltRedSlots(infoR, infoL, r4, l4){
  const pool=_singleTrayFreeSlots();
  const take=w=>w.forEach(s=>{ const i=pool.findIndex(p=>p.rc[0]===s.rc[0] && p.rc[1]===s.rc[1]); if(i>=0) pool.splice(i,1); });
  const R=[], L=[];
  const needR=infoR.src.length>=(r4?4:1), needL=infoL.src.length>=(l4?4:1);
  if(r4 && needR){ const w=_pickRowWindow(pool,'R',4); if(w){ R.push.apply(R,w); take(w); } }
  if(l4 && needL){ const w=_pickRowWindow(pool,'L',4); if(w){ L.push.apply(L,w); take(w); } }
  if(!r4 && needR && pool.length){ pool.sort((a,b)=>a.xyz[1]-b.xyz[1] || a.rc[0]-b.rc[0] || a.rc[1]-b.rc[1]); R.push(pool[0]); take([pool[0]]); }
  if(!l4 && needL && pool.length){ pool.sort((a,b)=>b.xyz[1]-a.xyz[1] || b.rc[0]-a.rc[0] || b.rc[1]-a.rc[1]); L.push(pool[0]); take([pool[0]]); }
  return {R:R, L:L};
}
function retargetLoadSlots(PL){
  const TID={R:'R_tray1', L:'L_tray1'}, occ=trayOccupancy(), sp=D.tray.spec;
  ['R','L'].forEach(function(sd){
    const o=occ[sd], tid=TID[sd]; if(!o||!TRAYBY_ID[tid]) return;
    const free=[];
    for(let r=0;r<sp.nX;r++) for(let c=0;c<sp.nY;c++){
      if(singleTraySlotOk(sd,[r,c])===false) continue;
      if(!(o.mask&(1<<(r*sp.nY+c)))) free.push([r,c]);
    }
    (PL.sides||[]).filter(x=>x.side===sd).forEach(function(s){
      let i=0;
      (s.steps||[]).forEach(function(st){
        if(st.kind!=='mod'||st.phase!=='load') return;
        const rc=free[i++]; if(!rc) return;
        const p=traySlotWorld(tid,rc); if(!p) return;
        st.slot=Object.assign({},(st.slot||{}),{xyz:p, rc:rc});
      });
    });
  });
  return PL;
}
/* ── 上料计划就地生成 (页面实时状态口径) ──
   服务端的 task.json 是按"静态场景"排的槽位; 一旦换过盘/搬过盘, 槽位占用就和实际不一致,
   会出现"把件往已占槽位放"(两件重合⇒碰撞报警)。这里按页面实时状态重新配对:
     源 = 现在真在桌面方盘里的件 (按盘 x → 件 x 排序)
     目标 = 料盘现在真正空着的槽 (按 r,c 排序)
   机械臂 IK 用页面自带解算器就地解 (只在上料时, 件数少, 不卡)。 */
let PANS_MOVED=false;                     // 换过盘 ⇒ 上料计划必须就地重算
function liveLoadPlan(){
  const TID={R:'R_tray1', L:'L_tray1'}, sp=D.tray.spec, tcy=(D.table.pos_mm||[650,250,0])[1];
  const occ=trayOccupancy(), MODH=(D.module&&D.module.H)||10;
  const sides=[];
  ['R','L'].forEach(function(sd){
    const tid=TID[sd], o=occ[sd];
    if(!o || !TRAYBY_ID[tid]) return;
    const pans=[];
    Object.entries(PANBY_ID).forEach(function(e){
      const id=e[0], g=e[1], w=g.getWorldPosition(g.position.clone());
      if(id[0]!==sd) return;
      if(Math.abs(w.z-20)>25) return;                      // 只要桌面方盘 (z=20); 架子车中层/架顶不算
      const _tblx=(D.table&&D.table.pos_mm?D.table.pos_mm[0]:650);
      if(Math.abs(w.x-_tblx)>330 || Math.abs(w.y-tcy)>790) return;   // 桌面范围外 (架子车在 y≈-825) 一律不取
      if((w.y<tcy)!==(sd==='R')) return;
      pans.push({id:id, x:w.x, y:w.y, z:w.z});
    });
    pans.sort(function(a,b){ return b.x-a.x; });           // r1 = 最靠观察者 (x 大) 先取
    const free=[];
    for(let r=0;r<sp.nX;r++) for(let c=0;c<sp.nY;c++){
      if(singleTraySlotOk(sd,[r,c])===false) continue;
      if(!(o.mask&(1<<(r*sp.nY+c)))) free.push([r,c]);
    }
    const steps=[]; let fi=0;
    pans.forEach(function(p){
      const inpan=[];
      modMeshes().forEach(function(m){ if(!m.visible) return; const q=wpos(m);
        if(Math.abs(q[0]-p.x)<125 && Math.abs(q[1]-p.y)<150 && q[2]>p.z+5 && q[2]<p.z+20) inpan.push({m:m, q:q}); });
      inpan.sort(function(a,b){ return a.q[1]-b.q[1]; });  // 盘内按 y 顺取
      inpan.forEach(function(o2,k){
        const rc=free[fi]; if(!rc) return;
        const dst=traySlotWorld(tid, rc); if(!dst) return;
        fi++;
        const sx=o2.q, wz=sx[2];
        const dlab='D'+((pans.indexOf(p))%10+1);
        steps.push({i:steps.length+1, kind:'mod', phase:'load', k:k,
          pan_label:dlab, tray_label:(sd==='R'?'T1':'T2'), mod_measured:true,
          pan_id:p.id, pan_xyz:[p.x,p.y,p.z], pan_xyz_src:[p.x,p.y,p.z],
          slot:{id:tid, rc:rc, xyz:dst}, mod:{xyz:[sx[0],sx[1],sx[2]]},
          what:'件 → '+tid+' r'+(rc[0]+1)+'c'+(rc[1]+1),
          wps:[{n:'approach', xyz:[sx[0],sx[1],wz+50], grip:0},
               {n:'pick',     xyz:[sx[0],sx[1],wz],    grip:1},
               {n:'lift',     xyz:[sx[0],sx[1],wz+50], grip:1},
               /* 目标位姿带高度: 转移高度 = 槽位 z + 50 (不是取件高度, 也不是常量 0);
                  放置 = 悬在槽位上方 10mm 放开 (不压进槽, 落下这段由重力约束完成) */
               {n:'over',     xyz:[dst[0],dst[1],dst[2]+50], grip:1},
               {n:'place',    xyz:[dst[0],dst[1],dst[2]+10], grip:0},
               {n:'retreat',  xyz:[dst[0],dst[1],dst[2]+60], grip:0}]});
      });
    });
    sides.push({side:sd, arm:sd, n:steps.length, tool_len:86.6, steps:steps});
  });
  const nt=sides.reduce(function(a,x){ return a+(x.n||0); },0);
  return {ok:true, unit:'mm', up_mm:50.0, tool_len:86.6, task:'上料(实时)', sides:sides, n:nt,
          n_mod_load:nt, n_mod_back:0,
          round:{steps_per_side:{R:(sides[0]||{}).n||0, L:(sides[1]||{}).n||0}}};
}
async function runTask(){
  _MIRROR_HOLD=performance.now();
  try{ healOverlaps(); }catch(e){}
  try{ unparentDeskTrays(); }catch(e){}
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  if(ESTOP){ statEl.textContent='⛔ 处于碰撞急停状态 — 先点 ↺ 复位场景 解除, 再重来'; return; }
  /* ② 上料: ① 视觉引导 已经把本轮计划(含逐件起点→终点 + IK)算好了 ⇒ 直接执行, 不重扫、不切视角 */
  if(!ROUNDTASK || !ROUNDIKS){
    statEl.textContent='上料: 取本轮计划 (① 视觉引导 的结果) …';
    try{ await planRound(); }catch(e){}
  }
  /* ② 只执行 ① 视觉引导 冻结的计划: 不重算、不改槽位、不换源 (源永远是桌面方盘) */
  if(PLAN_RUN){
    try{
      if(!FULLPLAN && PLAN && !PLAN.task){ FULLPLAN=PLAN; FULLIKS=IKSIDES; }
      resetPanClaims(); clearSlotMarks();
      applyPlan(PLAN_RUN, PLAN_RUN_IK);            // 用 ① 冻结的那份计划 + IK, 一个字不改
      resetItems();
      seqBuild(PLAN_RUN); seqSub.textContent+=' · 按①视觉引导冻结的计划执行 (源=桌面方盘)';
      seqEl.style.display='block'; SEQON=true;
      const sp=(PLAN_RUN.round&&PLAN_RUN.round.steps_per_side)||{};
      statEl.textContent='▶ 上料(①计划) R'+(sp.R||0)+'/L'+(sp.L||0);
      draw(true); playPlan(); return;
    }catch(e){ statEl.textContent='上料失败: '+e.message; return; }
  }
  if(!PLAN_RUN){ statEl.textContent='上料: 先点 ① 视觉引导 出本轮计划 (② 只执行, 不改方案)'; return; }
  if(ROUNDTASK && ROUNDIKS){
    try{
      if(!FULLPLAN && PLAN && !PLAN.task){ FULLPLAN=PLAN; FULLIKS=IKSIDES; }
      resetPanClaims(); clearSlotMarks();
      applyPlan(ROUNDTASK, ROUNDIKS);
      resetItems();
      seqBuild(ROUNDTASK); seqSub.textContent+=' · 按①视觉引导的计划上料';
      seqEl.style.display='block'; SEQON=true;
      const sp=(ROUNDTASK.round&&ROUNDTASK.round.steps_per_side)||{};
      statEl.textContent='▶ 上料 R'+(sp.R||0)+'/L'+(sp.L||0)+' · 抬50→移→降→放';
      draw(true); playPlan(); return;
    }catch(e){ statEl.textContent='上料失败: '+e.message; return; }
  }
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
      const _tblx=(D.table&&D.table.pos_mm?D.table.pos_mm[0]:650);
      const home=(D.tray&&D.tray.single)?{R:[_tblx,250,5],L:[_tblx,250,5]}:{R:[_tblx,50,5],L:[_tblx,450,5]}, off=[];
      for(const sd of ['R','L']){
        const g=TRAYBY_ID[(sd==='R'?'R_tray1':'L_tray1')]; if(!g) continue;
        const h=home[sd];
        if(Math.abs(g.position.x-h[0])>20||Math.abs(g.position.y-h[1])>20||Math.abs(g.position.z-h[2])>20) off.push('T'+(sd==='R'?1:2));
      }
      let why='没有「空槽+有件」的可摆对';
      if(off.length) why='盘 '+off.join('/')+' 不在桌面位 (在别处/车上) → 先做 ⑥ 下车';
      else if(src.R.length+src.L.length===0) why='方盘里没有件了';
      else if(t1.free+t2.free===0) why='两只 tray 都摆满了 → 先做 ④ 上车';
      /* 方盘空了 = 上一轮已摆完: 自动先做 ③ 换盘 把架顶满盘换上来, 再接着摆 (否则点了"没动作")
         —— 老倪反复报"点了摆盘不显示", 真因就是这一步没人告诉他 */
      if(!off.length && src.R.length+src.L.length===0 && t1.free+t2.free>0) why='桌面方盘里 0 件 (上一轮已摆完) → 先点 ③ 换盘 把架顶满盘换上来';
      statEl.textContent+=' | '+why; return;
    }
    await new Promise(r=>setTimeout(r,1400));      // 让「绿=有件 / 青=空槽」标记停 1.4s 可看
    /* ② 按空槽规划 (蛇形槽序 + 件就近) */
    const q='?occ=R:'+t1.mask.toString(16)+',L:'+t2.mask.toString(16)+'&n='+nR+','+nL
      +'&src='+encodeURIComponent(src.R.join(';')+';'+src.L.join(';'))+'&t='+Date.now();
    TASK=null;
    statEl.textContent+=' | 取上料规划 …';
    const qNoT=q.replace(/&t=\d+$/,'');
    let r=null;
    if(ROUNDQ===qNoT && ROUNDTASK){ r={json:async()=>ROUNDTASK}; statEl.textContent+=' (复用视觉引导的本轮计划)'; }
    else r=await fetch('/space/plan/task_plan'+q,{cache:'no-store'});
    TASK=await r.json(); if(!TASK.ok) throw new Error(TASK.err||'task ok=false');
    ROUNDQ=qNoT; ROUNDTASK=TASK;
    const ir=await fetch('/space/plan/task_ik'+q,{cache:'no-store'});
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
      /* 仅作预览/镜像计划缓存: 不脱离方盘、不写世界坐标。旧版这里把 plan 里的件 scene.attach 并
         placeMods, 导致一进页面就把桌面/架顶方盘里的件摘出来 (换盘或复位时像从架子车飞出来)。
         真正播放 (②/⑦/镜像) 时由 applyPlan + placeMods 再接管。 */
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
    statEl.textContent='';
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
  // 2026-12-16: 槽位高度与 server _slot_xyz 统一为「盘内落位」: 模块中心 = 盘心 + T/2 - mH/2
  // (盘心 z=5, T=10, mH=10 ⇒ z=5, 顶面齐盘沿; 旧 +mH/2 会整体高 10mm 悬空)
  const T=(sp.T||10), mH=(D.module&&D.module.H)||10;
  /* 必须用世界位姿: 盘被挂到车上之后 g.position 是局部坐标, 直接加会算出错误的高度 */
  const W=g.getWorldPosition(g.position.clone());
  const rz2=(function(){ try{ const e=new THREE.Euler().setFromQuaternion(g.getWorldQuaternion(new THREE.Quaternion())); return e.z; }catch(x){ return rz; } })();
  const c2=Math.cos(rz2), s2=Math.sin(rz2);
  return [W.x+lx*c2-ly*s2, W.y+lx*s2+ly*c2, W.z + T/2 - mH/2];
}
/* ── 视觉检查: 数当前 tray 槽位谁有件 / 桌面方盘还剩几件 (只读, 不动件) ── */
const VIS_MARKS=new THREE.Group(); VIS_MARKS.name='visMarks'; scene.add(VIS_MARKS);
const YOLO_LAYER=new THREE.Group(); YOLO_LAYER.name='yoloLayer'; scene.add(YOLO_LAYER);
let PERCEP_ON=false; try{ PERCEP_ON=(localStorage.getItem('zmax_percep_vis')==='1'); }catch(e){}
const WP_GRP=new THREE.Group(); WP_GRP.name='waypoints'; WP_GRP.userData={noFit:true}; WP_GRP.visible=false; scene.add(WP_GRP);
/* ── 实际机械臂运动轨迹: 逐帧采样真实 TCP 落点, 小点 + 连线组成很多点的轨迹 ── */
const TRACE_GRP=new THREE.Group(); TRACE_GRP.name='actual_trace'; TRACE_GRP.userData={noFit:true}; scene.add(TRACE_GRP);
const TRACE_MAX=30000;
const TRACE={R:null,L:null};
function _traceEnsure(side){
  if(TRACE[side]) return TRACE[side];
  const pos=new Float32Array(TRACE_MAX*3);
  const geo=new THREE.BufferGeometry();
  geo.setAttribute('position',new THREE.BufferAttribute(pos,3));
  geo.setDrawRange(0,0);
  const col=(side==='L')?0xf97316:0x0ea5e9;
  const pmat=new THREE.PointsMaterial({color:col,size:4.5,sizeAttenuation:true,transparent:true,opacity:0.95,depthTest:false,depthWrite:false});
  const pts=new THREE.Points(geo,pmat); pts.frustumCulled=false; pts.renderOrder=995; pts.userData={noFit:true}; pts.visible=false;
  const lmat=new THREE.LineBasicMaterial({color:col,transparent:true,opacity:0.9,depthTest:false});
  const line=new THREE.Line(geo,lmat); line.frustumCulled=false; line.renderOrder=994; line.userData={noFit:true}; line.visible=false;
  TRACE_GRP.add(line); TRACE_GRP.add(pts);
  const st={geo:geo,pos:pos,pts:pts,line:line,n:0,last:null};
  TRACE[side]=st;
  return st;
}
function _traceReset(side){
  const sides=(side==null)?['R','L']:[(String(side).toUpperCase()==='L')?'L':'R'];
  sides.forEach(function(sd){
    const st=_traceEnsure(sd);
    st.n=0; st.last=null;
    st.geo.setDrawRange(0,0); st.geo.attributes.position.needsUpdate=true;
    st.pts.visible=false; st.line.visible=false;
  });
}
function _traceAdd(side, p){
  if(!p || p.length<3) return;
  const x=Number(p[0]), y=Number(p[1]), z=Number(p[2]);
  if(!isFinite(x)||!isFinite(y)||!isFinite(z)) return;
  const sd=(String(side||'R').toUpperCase()==='L')?'L':'R';
  const st=_traceEnsure(sd);
  if(st.last && Math.hypot(x-st.last[0],y-st.last[1],z-st.last[2])<0.35) return;
  if(st.n>=TRACE_MAX) return;
  const k=st.n*3; st.pos[k]=x; st.pos[k+1]=y; st.pos[k+2]=z; st.n++;
  st.last=[x,y,z];
  st.geo.setDrawRange(0,st.n);
  st.geo.attributes.position.needsUpdate=true;
  st.pts.visible=true; st.line.visible=(st.n>1);
}
window.__TRACE_RESET=_traceReset;
window.__TRACE_ADD=_traceAdd;
window.__TRACE_STATE=TRACE;
function modMeshes(){
  const out=[];
  scene.traverse(m=>{ if(m.isGroup&&((m.userData&&m.userData.isModule)||m.children.filter(c=>c.isMesh).length===4)&&m.visible) out.push(m); });
  return out;
}
function wpos(m){ const v=new m.position.constructor(); m.getWorldPosition(v); return [v.x,v.y,v.z]; }
function moduleRingOf(m){
  if(m && m.userData && m.userData.ring) return m.userData.ring;
  let r='?';
  m.children.forEach(c=>{ if(c.isMesh&&c.material&&c.material.color){
    const h=c.material.color.getHexString();
    if(h==='e5484d') r='red'; else if(h==='2ee05f') r='green'; else if(h==='f2c31a') r='yellow';
  }});
  return r;
}
/* 工作表 tray 当前已有的件是什么拉环: 空盘返回 null; 混色返回 'mixed'。
   防止上一盘未满/教师重开时, 下一托盘颜色的件被塞进剩槽 (红盘最后 5 个变绿)。 */
function trayActiveRing(){
  try{
    if(!D||!D.tray||!D.tray.pos_mm||!D.tray.pos_mm[0]) return null;
    const sp=D.tray.spec, tid='R_tray1';
    if(!sp || !TRAYBY_ID[tid]) return null;
    const c=D.tray.pos_mm[0], pts=[];
    modMeshes().forEach(m=>{
      const p=wpos(m);
      /* 先按 tray 外接盒粗筛; 再逐槽命中, 避免把灰桌/近邻方盘里的件误算进 tray (reset 后误报 mixed) */
      if(Math.abs(p[0]-c[0])>300||Math.abs(p[1]-c[1])>210||p.z>80) return;
      pts.push({m:m,p:p});
    });
    if(!pts.length) return null;
    const cnt={}; let n=0;
    for(let r=0;r<sp.nX;r++) for(let col=0;col<sp.nY;col++){
      const p=traySlotWorld(tid,[r,col]); if(!p) continue;
      const hit=pts.find(q=>Math.abs(q.p[0]-p[0])<9&&Math.abs(q.p[1]-p[1])<9&&Math.abs(q.p[2]-p[2])<7);
      if(!hit) continue;
      const rng=moduleRingOf(hit.m); if(rng==='?') continue;
      cnt[rng]=(cnt[rng]||0)+1; n++;
    }
    if(!n) return null;
    const ks=Object.keys(cnt).sort((a,b)=>cnt[b]-cnt[a]);
    return ks.length>1 ? 'mixed' : ks[0];
  }catch(e){ return null; }
}
function _trayRingDetail(){
  try{
    if(!D||!D.tray||!D.tray.pos_mm||!D.tray.pos_mm[0]) return {ring:null,counts:{},slots:[]};
    const sp=D.tray.spec, tid='R_tray1';
    if(!sp || !TRAYBY_ID[tid]) return {ring:null,counts:{},slots:[]};
    const c=D.tray.pos_mm[0], pts=[];
    modMeshes().forEach(m=>{ const p=wpos(m);
      if(Math.abs(p[0]-c[0])>300||Math.abs(p[1]-c[1])>210||p.z>80) return;
      pts.push({m:m,p:p}); });
    const cnt={}; const slots=[];
    for(let r=0;r<sp.nX;r++) for(let col=0;col<sp.nY;col++){
      const p=traySlotWorld(tid,[r,col]); if(!p) continue;
      const hit=pts.find(q=>Math.abs(q.p[0]-p[0])<9&&Math.abs(q.p[1]-p[1])<9&&Math.abs(q.p[2]-p[2])<7);
      if(!hit) continue;
      const rng=moduleRingOf(hit.m); if(rng==='?') continue;
      cnt[rng]=(cnt[rng]||0)+1; slots.push({rc:[r,col], ring:rng});
    }
    const ks=Object.keys(cnt).sort((a,b)=>cnt[b]-cnt[a]);
    return {ring:ks.length?(ks.length>1?'mixed':ks[0]):null, counts:cnt, slots:slots};
  }catch(e){ return {ring:null,counts:{},slots:[]}; }
}
/* mixed 自救: 把 tray 里异色件退回它的原件位 (home), 不丢件; 只保留当前 kind 的件 */
function _ejectWrongRing(kind){
  const out={n:0, items:[]};
  try{
    if(!D||!D.tray||!D.tray.pos_mm||!D.tray.pos_mm[0]) return out;
    const sp=D.tray.spec, tid='R_tray1', c=D.tray.pos_mm[0];
    if(!sp || !TRAYBY_ID[tid]) return out;
    const pts=[]; modMeshes().forEach(m=>{ const p=wpos(m);
      if(Math.abs(p[0]-c[0])>300||Math.abs(p[1]-c[1])>210||p.z>80) return;
      pts.push({m:m,p:p}); });
    for(let r=0;r<sp.nX;r++) for(let col=0;col<sp.nY;col++){
      const p=traySlotWorld(tid,[r,col]); if(!p) continue;
      const hit=pts.find(q=>Math.abs(q.p[0]-p[0])<9&&Math.abs(q.p[1]-p[1])<9&&Math.abs(q.p[2]-p[2])<7);
      if(!hit) continue;
      const rng=moduleRingOf(hit.m);
      if(rng===kind || rng==='?') continue;
      const m=hit.m, h=(m.userData&&m.userData.home)?m.userData.home:null;
      try{ if(m.userData) delete m.userData._rel; }catch(e){}
      try{ if(h){ setWorldPos(m,h); m.visible=true; } else { m.visible=false; } }catch(e){ try{ m.visible=false; }catch(x){} }
      out.n++; out.items.push({rc:[r,col], ring:rng, to:(h?'home':'hidden')});
    }
  }catch(e){}
  return out;
}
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
function sourcePanStacks(){
  /* 当前场景的源方盘: 有后灰桌中间两盘(table_gray)时只用它们; 旧标准场景才退回黄桌 table */
  const all=(D.pan&&D.pan.stack_pos)?D.pan.stack_pos:[];
  const gray=all.filter(s=>s.on==='table_gray');
  return gray.length?gray:all.filter(s=>s.on==='table');
}
function panSources(){
  /* 视觉检查第二件: 桌面方盘里此刻真有哪些件 (id@盘:k), 报给服务端当摆盘源 */
  const tabs=sourcePanStacks();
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
    if(best&&bd<900) out[best.xyz[1]<250?'R':'L'].push(id+'@'+best.id+':'+bk+'@'
      +[p[0],p[1],p[2]].map(v=>Math.round(v*10)/10).join(','));   // 30mm 内算这个槽; 末段是实测坐标
  }
  return out;
}
let ROUNDQ=null, ROUNDTASK=null, ROUNDIKS=null;
let VISION_RESULT=null;   // ① 真 YOLO 推理结果 (src/occ/dets/stats)
/* 当前状态 → 本轮查询串 (occ 占位掩码 / n 件数 / src 视觉实测源件) */
function roundQuery(){
  const occ=VISION_RESULT?VISION_RESULT.occ:trayOccupancy();
  const src=VISION_RESULT?VISION_RESULT.src:panSources();
  const t1=occ.R||{mask:0,free:30}, t2=occ.L||{mask:0,free:30};
  const nR=Math.max(0,Math.min(t1.free,src.R.length)), nL=Math.max(0,Math.min(t2.free,src.L.length));
  return {t1:t1, t2:t2, nR:nR, nL:nL, src:src,
    q:'?occ=R:'+t1.mask.toString(16)+',L:'+t2.mask.toString(16)+'&n='+nR+','+nL
      +'&src='+encodeURIComponent(src.R.join(';')+';'+src.L.join(';'))};
}
function roundOf(j){
  const r=j.round||{}, sp=r.steps_per_side||{};
  return {steps:{R:sp.R||0,L:sp.L||0}, n_mod:r.n_mod||0, travel_mm:r.travel_mm||0,
          t_s:r.t_s||0, n_measured:r.n_measured||0, n_assumed:r.n_assumed||0};
}
/* 视觉引导第三步: 定位完立刻规划本轮路径与步数 (同一份结果留给 ② 摆盘, 不再重算) */
/* 带超时的 fetch: 服务重启或网络中断时, promise 永远不 resolve ⇒ 按钮点了没反应("卡住")。
   统一 9s 超时, 失败就让状态栏说清楚, 而不是一直转圈。 */
function fetchT(url, ms){
  ms=ms||9000;
  try{
    const ac=new AbortController(), t=setTimeout(()=>{ try{ac.abort();}catch(e){} }, ms);
    return fetch(url,{cache:'no-store',signal:ac.signal}).finally(()=>clearTimeout(t));
  }catch(e){ return fetch(url,{cache:'no-store'}); }
}
/* 本轮计划 = 页面按实时状态算的一份定稿 (① 视觉引导 出, ② 上料 原样执行, 不许临时改) */
let PLAN_RUN=null, PLAN_RUN_IK=null;
let PLAY_TOK=0;   // 播放/规划代次: 停止/复位/重新点开始都会 +1, 正在等计划的旧点击自动作废
async function solvePlanIk(LP){
  for(let i=0;i<(LP.sides||[]).length;i++){
    const sp=LP.sides[i];
    if(!sp.steps||!sp.steps.length){ sp.kf=[]; continue; }
    const tmp={side:sp.side, arm:sp.arm||sp.side, plan:sp};
    solveSideKf(tmp);
    sp.kf=tmp.kf||[]; sp.errMax=tmp.errMax;
    await new Promise(r=>setTimeout(r,0));            // 让出主线程, 别把页面卡住
  }
  return LP;
}
async function buildFrozenPlan(){
  const LP=liveLoadPlan();
  if(!LP||!LP.n) return LP;
  await solvePlanIk(LP);
  return LP;
}
function planRows(LP){
  const rows=['<li data-vis="1" class="sep">—— 本轮计划 (已冻结 · ② 原样执行) ——</li>'];
  const r0=LP.sides[0]||{n:0}, r1=LP.sides[1]||{n:0};
  rows.push('<li data-vis="1">步数 <b>R '+r0.n+' 步 / L '+r1.n+' 步</b> · 取件 <b>'+LP.n+
    ' 件</b> · 源 = <b>桌面方盘</b> (不上架子车) · 目标 = T1/T2 空槽</li>');
  const err=(LP.sides||[]).map(x=>x.side+' '+(x.errMax==null?'?':x.errMax.toFixed(1))+'mm').join(' · ');
  rows.push('<li data-vis="1">就地解 IK 残差 '+err+'</li>');
  rows.push('<li data-vis="1" class="sep">—— 每件动作 (起点 → 终点) ——</li>');
  let n=0;
  (LP.sides||[]).forEach(function(sp){
    (sp.steps||[]).forEach(function(st){
      n++; const m=st.mod.xyz, sl=st.slot.xyz, rc=st.slot.rc||[0,0];
      rows.push('<li data-vis="1" data-side="'+sp.side+'" data-step="'+st.i+'"'
        +' data-from="'+m.join(',')+'" data-to="'+sl.join(',')+'">'+String(n).padStart(2,'0')+' '+sp.side+' · '+(st.pan_label||'D?')+
        ' 槽'+((st.k||0)+1)+' ('+m.map(Math.round).join(',')+') → '+(st.tray_label||'T?')+
        ' [r'+((rc[0]||0)+1)+'c'+((rc[1]||0)+1)+'] ('+sl.map(Math.round).join(',')+')</li>');
    });
  });
  return rows;
}
async function planRound(){
  const k=roundQuery();
  if(ROUNDQ===k.q && ROUNDTASK && ROUNDIKS) return roundOf(ROUNDTASK);
  const r=await fetchT('/space/plan/task_plan'+k.q);
  if(!r.ok) return null;
  const j=await r.json(); if(!j.ok) return null;
  let iks=null, ikms=null;
  try{ const ir=await fetchT('/space/plan/task_ik'+k.q, 180000);
       if(ir.ok){ const ij=await ir.json(); if(ij.ok&&ij.sides){ iks=ij.sides; ikms=(ij.ik_ms!=null?ij.ik_ms:null); } } }catch(e){}
  ROUNDQ=k.q; ROUNDTASK=j; ROUNDIKS=iks;
  window.__PLAN_LAST={service:(j&&j.service)||'', service_path:(j&&j.service_path)||'',
    plan_ms:(j&&j.plan_ms)||null, ik_ms:ikms, q:k.q,
    n_mod:(j&&j.n_mod)||0, steps_per_side:((j&&j.round)||{}).steps_per_side||{}};
  return roundOf(j);
}
/* 常驻件数看板: 画面里到底有几件、在哪 (方盘/料盘/被隐藏), 用来区分「数据没了」还是「画不出来」 */
function modCounts(){
  const out={panR:0,panL:0,panG:0,trayR:0,trayL:0,rack:0,hidden:0,total:0,other:0};
  const all=(D.pan&&D.pan.stack_pos)||[];
  const tabs=all.filter(s=>s.on==='table');
  const gtab=all.filter(s=>s.on==='table_gray');
  const racks=all.filter(s=>s.on==='rack'||s.on==='rack_y');
  const tr=[{k:'R',g:TRAYBY_ID['R_tray1']},{k:'L',g:TRAYBY_ID['L_tray1']}];
  /* 料盘用「世界坐标 + 盘面足迹」判件, 不用盘组的局部坐标 (换车后盘挂在车下, 局部坐标会错位) */
  const tw=tr.map(function(t){ return {k:t.k, p: t.g? t.g.getWorldPosition(t.g.position.clone()) : null}; });
  scene.traverse(function(o){
    if(!(o.isGroup && ((o.userData&&o.userData.isModule)||(o.children.length===4&&o.children.every(x=>x.isMesh))))) return;
    out.total++; if(!o.visible){ out.hidden++; return; }
    const v=o.getWorldPosition(o.position.clone());
    for(const t of tabs){
      if(Math.abs(v.x-t.xyz[0])<125 && Math.abs(v.y-t.xyz[1])<175 && v.z>18 && v.z<70){
        (t.xyz[1]<250?out.panR++:out.panL++); return; }
    }
    for(const t of gtab){                        // 灰桌桌面 2 盘: 单独一栏
      if(Math.abs(v.x-t.xyz[0])<125 && Math.abs(v.y-t.xyz[1])<175 && v.z>18 && v.z<70){
        out.panG++; return; }
    }
    for(const t of racks){                       // 架子车上的方盘件: 单独一栏, 不算"其他位置"
      if(Math.abs(v.x-t.xyz[0])<125 && Math.abs(v.y-t.xyz[1])<175 &&
         v.z>t.xyz[2]-30 && v.z<t.xyz[2]+70){ out.rack++; return; }
    }
    for(const t of tw){
      if(!t.p) continue;
      /* 只认黄桌区域内的料盘: 红车 tray 在黄桌 +X 外侧, 换 tray 时满盘飞向红车、与红车上已叠放盘处于同一
         世界 x/y 投影; 旧逻辑只按 footprint+z 窗口判，会在途中把下面/旁边的旧满盘临时算进来,
         造成 TAKT 完成件数正跳变（6盘180件会虚增到300+）。x<900 限定黄桌台面区。 */
      if(v.x>=900) continue;
      if(Math.abs(v.x-t.p.x)<=282 && Math.abs(v.y-t.p.y)<=198 &&
         v.z>t.p.z-8 && v.z<t.p.z+30){
        (t.k==='R'?out.trayR++:out.trayL++); return; }
    }
    out.other++;                      // 不在方盘也不在料盘: 显式报出来, 不要静默吞掉
  });
  return out;
}
/* 全局硬保证: 任何"件"都不许丢 —— 只要它跑到合理范围外(被写坏/被搬到虚空), 立刻按 home 归位。
   有效范围: 台面/架子车/两台车所在区域 (x -300..1700, y -1600..2100, z -100..900)。 */
function healMods(){
  if(window.__HEAL_HOLD) return 0;
  let fixed=0;
  MODALL.forEach(g=>{
    if(!g||!g.userData||!g.userData.home) return;
    const v=g.getWorldPosition(g.position.clone());
    const bad = (v.z<-60 || v.z>900 || v.x<-1200 || v.x>1800 || v.y<-1700 || v.y>2300);
    if(!bad) return;
    const h=g.userData.home;
    if(g.parent && g.parent!==scene){
      const pan=g.parent, p=pan.position.clone();
      const rz=pan.rotation.z||0, c=Math.cos(rz), sn=Math.sin(rz);
      const dx=h[0]-p.x, dy=h[1]-p.y;
      g.position.set(dx*c+dy*sn, -dx*sn+dy*c, h[2]-p.z);
    } else {
      g.position.set(h[0],h[1],h[2]);
    }
    g.visible=true; fixed++;
  });
  if(fixed) draw(true);
  return fixed;
}
/* 全局碰撞约束: 任何两个"已渲染"的光模块在空间上重合(中心距 < 各自半尺寸之和) ⇒ 报警。
   模块本体 149.7×22.58×10 ⇒ 沿三轴重合判据 |dx|<149.7 且 |dy|<22.58 且 |dz|<10 (同型件互相重合)。 */
const COL={n:0, first:null};
const RIGIDCOL={n:0, hits:[], first:null};
/* 2D OBB 分离轴 + Z 差判据: 件 149.7×22.58×10, 允许 0.6mm 贴边公差 (含旋转, 不能用轴对齐近似) */
function modOBB(g){
  const v=g.getWorldPosition(g.position.clone());
  const e=g.matrixWorld.elements;
  return {x:v.x, y:v.y, z:v.z, th:Math.atan2(e[1], e[0]), hx:74.85, hy:11.29, hz:5.0, g:g};
}
function obbHit(a,b){
  const TOL=0.6;
  if(Math.abs(b.z-a.z) >= (a.hz+b.hz-TOL)) return false;
  const dx=b.x-a.x, dy=b.y-a.y;
  const ca=Math.cos(a.th), sa=Math.sin(a.th), cb=Math.cos(b.th), sb=Math.sin(b.th);
  const axes=[[ca,sa],[-sa,ca],[cb,sb],[-sb,cb]];
  for(let i=0;i<4;i++){
    const ax=axes[i][0], ay=axes[i][1];
    const ra=Math.abs(a.hx*(ax*ca+ay*sa))+Math.abs(a.hy*(-ax*sa+ay*ca));
    const rb=Math.abs(b.hx*(ax*cb+ay*sb))+Math.abs(b.hy*(-ax*sb+ay*cb));
    if(Math.abs(dx*ax+dy*ay) > ra+rb-TOL) return false;
  }
  return true;
}
/* 正在被吸盘搬的件 (空中掠过别的件不算碰撞: 夹爪本身不在碰撞模型内, 只有自由件才参与) */
const CARRY=new Set();
const HOVT=new Map();      // 件悬空不动计时 (只给"停在空中"的件加锚, 别抢正在搬的件)
const MOVE_WATCH=new WeakMap();
function movingNow(g){
  const p=wpos(g), now=performance.now();
  const e=MOVE_WATCH.get(g);
  if(!e){ MOVE_WATCH.set(g,{x:p[0],y:p[1],z:p[2],t:now}); return true; }
  const d=Math.abs(e.x-p[0])+Math.abs(e.y-p[1])+Math.abs(e.z-p[2]);
  if(d>0.15){ MOVE_WATCH.set(g,{x:p[0],y:p[1],z:p[2],t:now}); return true; }
  return (now-e.t)<250;
}
function checkCollisions(forceAll){
  const list=[];
  MODALL.forEach(function(g){
    if(!g || g.visible===false) return;
    if(CARRY.has(g)) return;                       // 在吸盘上 ⇒ 不参与自由件碰撞
    if(!forceAll && movingNow(g)) return;          // 正在搬运/下落的件扫过邻件不算碰撞; 落稳后才判
    g.updateMatrixWorld();
    list.push(modOBB(g));
  });
  const cell=200, map=new Map();
  for(let i=0;i<list.length;i++){
    const m=list[i], k=Math.floor(m.x/cell)+'_'+Math.floor(m.y/cell)+'_'+Math.floor(m.z/cell);
    let a=map.get(k); if(!a){ a=[]; map.set(k,a); } a.push(m);
  }
  const hits=[], hitObjs=[];
  map.forEach(function(a){
    for(let i=0;i<a.length;i++) for(let j=i+1;j<a.length;j++){
      if(obbHit(a[i],a[j])){ hits.push([a[i],a[j]]); hitObjs.push([a[i],a[j]]); }
    }
  });
  COL.n=hits.length; COL.pairObjs=hitObjs;
  COL.first=hits.length? {a:[+hits[0][0].x.toFixed(1),+hits[0][0].y.toFixed(1),+hits[0][0].z.toFixed(1)],
                          b:[+hits[0][1].x.toFixed(1),+hits[0][1].y.toFixed(1),+hits[0][1].z.toFixed(1)]} : null;
  /* 刚体碰撞: 机械臂连杆 + 吸盘末端 vs 桌子/料盘/方盘/光模块/翻转电机 */
  const armHits=[];
  try{
    const now=performance.now();
    if(!RIGID.builtAt || (now-RIGID.builtAt)>600) refreshRigidColliders();
    ['R','L'].forEach(function(sd){
      const arm=(typeof ARMS!=='undefined')?ARMS[sd]:null;
      if(!arm || !arm.q || arm.q.length<6) return;
      const r=_flipClear(arm, arm.q);
      if(r && r.hits && r.hits.length){
        r.hits.forEach(function(h){ armHits.push(Object.assign({side:sd}, h)); });
      }
    });
  }catch(e){}
  RIGIDCOL.n=armHits.length; RIGIDCOL.hits=armHits; RIGIDCOL.first=armHits[0]||null;
  /* 急停不该变成"死锁": 重叠如果已经被重力/穿模修复解决掉了, 每 250ms 的这次检查就自动解除,
     否则用户看到的就是"点了没反应/一直吸不走" (实际是被急停闸住, 没人告诉他) */
  if(!hits.length && !armHits.length && ESTOP && !(window.__SAFETY_GATE && window.__SAFETY_GATE.blocked)){
    ESTOP=false;
    const el=document.getElementById('alarm');
    if(el){ el.style.display='none'; el.textContent=''; el.onclick=null; }
    try{ statEl.textContent='重叠/刚体碰撞已消失 · 急停自动解除'; }catch(e){}
  }
  if(hits.length && PLAY.on){
    const a=hits[0][0], b=hits[0][1];
    emergencyStop(hits.length+' 对光模块重合 · A('+a.x.toFixed(1)+','+a.y.toFixed(1)+','+a.z.toFixed(1)+') B('+b.x.toFixed(1)+','+b.y.toFixed(1)+','+b.z.toFixed(1)+')');
  }
  if(armHits.length && !ESTOP){
    const h=armHits[0];
    const reason='刚体碰撞: '+h.side+'臂 '+h.part+' 撞 '+h.label+' · 穿入 '+h.depth+'mm @('+h.at.join(',')+')';
    try{ if(typeof REDLOAD!=='undefined'&&REDLOAD.on) REDLOAD.on=false; }catch(e){}
    try{ if(typeof FLIPLOAD!=='undefined'&&FLIPLOAD.on) FLIPLOAD.on=false; }catch(e){}
    if(PLAY.on) emergencyStop(reason);
    else{
      ESTOP=true;
      const el=document.getElementById('alarm');
      if(el){ el.style.display='block'; el.textContent='⛔ '+reason+' · 点 ↺ 复位场景 解除'; estopBannerBtn(); }
      try{ statEl.textContent='⛔ '+reason+' · 已急停'; }catch(e){}
    }
  }
  const el=document.getElementById('alarm');
  if(el){
    if(hits.length || armHits.length){
      el.style.display='block';
      let msg='⚠ 碰撞报警: ';
      if(hits.length) msg+=(hits.length+' 对光模块重合 · 首对 A('+COL.first.a.join(',')+') B('+COL.first.b.join(',')+')');
      if(armHits.length){
        const h=armHits[0];
        msg+=(hits.length?' | ':'')+armHits.length+' 处刚体碰撞 · 首个 '+h.side+'臂 '+h.part+' 撞 '+h.label+' 穿入 '+h.depth+'mm';
      }
      el.textContent=msg;
      if(ESTOP) estopBannerBtn();
    } else if(!ESTOP){ el.style.display='none'; el.textContent=''; }
  }
  return COL.n;
}
let ESTOP=false;
/* 碰撞急停: 冻结在当前姿态(不回 q0), 停止播放, 红条报警; 处理完点 ↺ 复位场景 解除 */
/* 急停横幅里直接给解除按钮: 否则所有按钮都被 ESTOP 挡住, 看上去就是"页面卡住了" */
function estopBannerBtn(){
  try{
    const al=document.getElementById('alarm'); if(!al) return;
    if(document.getElementById('bEstopReset')) return;
    const b=document.createElement('button');
    b.id='bEstopReset'; b.textContent='↺ 解除急停 (复位场景)';
    b.style.cssText='margin-left:10px;padding:3px 10px;border-radius:6px;border:1px solid rgba(255,255,255,.5);'+
      'background:#dc2626;color:#fff;font:600 12px system-ui;cursor:pointer';
    b.onclick=function(){ try{ resetScene(); }catch(e){} };
    al.appendChild(b);
  }catch(e){}
}
/* 停机/急停时把"还在吸盘上"的件放掉: 记锚后自由落体竖直落到底 (不能吊在半空) */
function dropCarried(){
  try{
    CARRY.forEach(function(m){ if(m && m.parent){ releasedSet(m); } });
    CARRY.clear();
  }catch(e){}
}
/* 把重叠的件退回其原件位 (userData.home) 直到无重叠: 点击开始/上料前先自愈,
   防止上一次中途停机留下的两个件叠在同一槽位 ⇒ 一开跑就碰撞急停/再次卡住 */
function healOverlaps(){
  let n=0;
  try{
    for(let pass=0; pass<16; pass++){
      const c=checkCollisions(true); if(!c) break;
      const pr=(COL.pairObjs&&COL.pairObjs[0])||null; if(!pr) break;
      const a=pr[0], b=pr[1];
      const m=(a&&a.g&&b&&b.g&&a.g!==b.g)?a.g:(b&&b.g?b.g:null);
      if(!m) break;
      const h=(m.userData&&m.userData.home)?m.userData.home:null;
      if(!h) break;
      if(m.userData) delete m.userData._rel;
      try{ setWorldPos(m, h); m.visible=true; n++; }catch(e){ break; }
    }
    if(!checkCollisions(true) && !RIGIDCOL.n && ESTOP){
      ESTOP=false;
      const el=document.getElementById('alarm');
      if(el){ el.style.display='none'; el.textContent=''; el.onclick=null; }
    }
    if(n) try{ refreshCnt(); draw(true); }catch(e){}
  }catch(e){}
  return n;
}
/* 停机时不要把手里的件竖直丢下 (会正好砸在已占槽位上叠成碰撞): 退回原件位 */
function parkCarried(){
  try{
    CARRY.forEach(function(m){
      if(!m) return;
      if(m.userData) delete m.userData._rel;
      const h=(m.userData&&m.userData.home)?m.userData.home:null;
      if(h){ try{ setWorldPos(m, h); m.visible=true; }catch(e){} }
    });
    CARRY.clear();
    HOVT.clear();
  }catch(e){}
}
function emergencyStop(reason){
  if(!PLAY.on && !ESTOP) return;
  parkCarried();
  PLAY.on=false; ESTOP=true;
  draw(true);
  const el=document.getElementById('alarm');
  if(el){ el.style.display='block'; el.textContent='⛔ 碰撞急停 — '+reason; estopBannerBtn(); }
  statEl.textContent='⛔ 碰撞急停: '+reason+' · 播放已停 (点 ↺ 复位场景 解除后重来)';
}
setInterval(function(){
  try{ checkCollisions(); }catch(e){}
  /* 全局自由落体: 任何"不在吸盘上、又没有落位锚"的件, 只要离支撑面还有空隙就让它竖直落下 */
  try{
    MODALL.forEach(function(m){
      if(!m||m.visible===false) return;
      if(CARRY.has(m)) return;
      if(m.userData && m.userData._rel) return;                    // 已有锚, 守卫每次 50ms 在管
      const p=wpos(m);
      if(p[2]<-40 || p[2]>900) return;
      const s=supportOf(p[0],p[1],p[2]);
      if(!s) return;
      if(p[2] - s.wz > 1.5){
        /* 只有在空中"停住不动"的件才交给重力。
           否则正在被吸盘举起/搬运的件会被扫到并锚回盘面 —— 表现就是「一直吸不走」 */
        const h=HOVT.get(m), t0=(typeof performance!=='undefined'?performance.now():Date.now());
        if(!h || Math.abs(h.p[0]-p[0])>0.6 || Math.abs(h.p[1]-p[1])>0.6 || Math.abs(h.p[2]-p[2])>0.6){
          HOVT.set(m, {p:[p[0],p[1],p[2]], t:t0});
        } else if(t0-h.t > 1200){
          releasedSet(m); HOVT.delete(m);
        }
      } else { HOVT.delete(m); }
    });
  }catch(e){}
}, 250);
function refreshCnt(){
  const el=document.getElementById('cnt'); if(!el) return;
  const fixed=healMods();
  const ncol=checkCollisions();
  const c=modCounts();
  el.textContent='件数: 桌面方盘 R'+c.panR+'/L'+c.panL+' (共48) · 桌面料盘 R'+c.trayR+'/L'+c.trayL
    +' · 架子车 '+c.rack+' · 隐藏 '+c.hidden+' · 场景总件 '+c.total+(c.other?(' · 其他位置 '+c.other):'')
    +(fixed?(' · 已自动归位 '+fixed+' 件'):'')+(ncol?(' · ⚠ 碰撞 '+ncol+' 对'):'');
}
setInterval(refreshCnt, 700);
/* ── 生产节拍: 实测完成件 / 有效用时 + 步骤甘特(时间严格从左→右) + 每模块节拍 ── */
(function(){
  const STEP_LABEL={approach:'接近',pick:'吸取',lift:'抬起',over:'移载',place:'放置',retreat:'退出',
    toClamp:'送夹',retract:'退避',flip:'翻面',pickFlipped:'再吸',park:'停放',
    pick4:'吸×4',lift4:'抬×4',over4:'移×4',place4:'放×4',retreat4:'退×4',model:'模型'};
  const BATCH_MAP={pick4:'pick',lift4:'lift',over4:'over',place4:'place',retreat4:'retreat'};
  const RED_ROWS=['approach','pick','lift','over','place','retreat'];
  const GREEN_ROWS=['pick','toClamp','retract','flip','pickFlipped','place','park'];
  function normStep(raw){
    let t=String(raw||'').trim();
    t=t.replace(/^[RL]\s+/,'').replace(/1$/,'');
    const map={approachRed:'approach',pickRed:'pick',liftRed:'lift',overRed:'over',placeRed:'place',retreatRed:'retreat',
      approach:'approach',pick:'pick',lift:'lift',over:'over',place:'place',retreat:'retreat',
      pick4:'pick4',lift4:'lift4',over4:'over4',place4:'place4',retreat4:'retreat4',
      toClamp:'toClamp',retract:'retract',flip:'flip',pickFlipped:'pickFlipped',park:'park',model:'model'};
    return map[t]||null;
  }
  const TAKT={count:0,bySide:{R:0,L:0},activeMs:0,lastAction:null,actions:[],modules:[],
    cur:null,last:null,_init:false,_last:0,_uiLast:0,prevTray:0,prevTrayR:0,prevTrayL:0,
    busy:false,actionStart:0,actionLabel:'',actionStartCount:0,paused:false,
    pausePending:false,frozenAt:0,lastPlacedAt:0,
    shownAvg:0,shownUph:0,shownCount:0,shownActiveMs:0,uphSamples:[]};
  function refreshShownTakt(){                    // 只在「一个光模块摆好」时快照, 防止实时跳动
    const avg=(TAKT.count>0 && TAKT.activeMs>0)?(TAKT.activeMs/1000/TAKT.count):0;
    TAKT.shownAvg=avg; TAKT.shownUph=avg>0?(3600/avg):0;
    TAKT.shownCount=TAKT.count; TAKT.shownActiveMs=TAKT.activeMs;
    if(TAKT.shownUph>0){
      const t=TAKT.lastPlacedAt||performance.now();
      TAKT.uphSamples.push({t:t,v:TAKT.shownUph});
      const cut=t-600000;
      while(TAKT.uphSamples.length && TAKT.uphSamples[0].t<cut) TAKT.uphSamples.shift();
      if(TAKT.uphSamples.length>3000) TAKT.uphSamples.splice(0,TAKT.uphSamples.length-3000);
    }
  }
  function busyLabel(){
    try{
      if(window.__STUDENT_FULL_STATE && window.__STUDENT_FULL_STATE.busy) return '学生完整闭环';
      if(typeof REDLOAD!=='undefined' && REDLOAD.on) return '教师交替/上料';
      if(typeof FLIPLOAD!=='undefined' && FLIPLOAD.on) return '绿环翻面';
      if(window.__INTACT_LOAD_STATE && window.__INTACT_LOAD_STATE.on) return 'INTACT 摆盘';
      if(typeof MODEL_LOAD!=='undefined' && MODEL_LOAD.on) return 'SmolVLA 摆盘';
      if(typeof PLAY!=='undefined' && PLAY.on) return '规划播放';
    }catch(e){}
    return '';
  }
  function snapTray(){
    try{ const c=modCounts(); return {tr:c.trayR||0, tl:c.trayL||0}; }catch(e){ return null; }
  }
  function fmtSec(s){ return s<10?s.toFixed(2):(s<100?s.toFixed(1):s.toFixed(0)); }
  function newAct(label,start){
    return {label:label||'动作',start:start,end:null,steps:[],modules:[],
      openStep:{R:null,L:null},openMod:{R:null,L:null},seq:{R:0,L:0}};
  }
  function closeOpenStep(act,side,now){
    const s=act.openStep[side]; if(!s) return;
    s.end=now; act.steps.push({side:side,step:s.step,start:s.start,end:now,mod:s.mod});
    act.openStep[side]=null;
  }
  function finalizeModule(act,side,now){
    const m=act.openMod[side]; if(!m) return;
    m.end=now; m.dur=(now-m.start)/1000;
    if(m.dur>0.05){
      const cnt=Math.max(1,m.seqCount||1);
      for(let k=0;k<cnt;k++){
        const mm={side:m.side,seq:m.seq+k,start:m.start,end:now,dur:m.dur};
        act.modules.push(mm);
        TAKT.modules.push({side:mm.side,seq:mm.seq,dur:mm.dur,start:mm.start,end:mm.end,label:act.label});
      }
      while(TAKT.modules.length>300) TAKT.modules.shift();
    }
    act.openMod[side]=null;
  }
  function startAction(lbl,now){
    if(TAKT.cur && TAKT.busy) closeAct(now);
    TAKT.busy=true; TAKT.actionStart=now; TAKT.actionLabel=lbl; TAKT.actionStartCount=TAKT.count;
    TAKT.cur=newAct(lbl,now);
  }
  function closeAct(now){
    if(!TAKT.cur){ TAKT.busy=false; return; }
    const act=TAKT.cur;
    for(const side of ['R','L']){ closeOpenStep(act,side,now); finalizeModule(act,side,now); }
    act.end=now;
    TAKT.last=act; TAKT.actions.push(act); if(TAKT.actions.length>30) TAKT.actions.shift();
    const n=TAKT.count-TAKT.actionStartCount, sec=(now-TAKT.actionStart)/1000;
    if(n>0 && sec>0.2) TAKT.lastAction={label:act.label,n:n,sec:sec};
    TAKT.cur=null; TAKT.busy=false;
  }
  function onStep(side,rawTag){
    side=(String(side||'').toUpperCase()==='L')?'L':'R';
    const canon=normStep(rawTag); if(!canon) return;
    const now=performance.now();
    if(!TAKT.busy || !TAKT.cur) startAction(busyLabel()||'动作',now);
    const act=TAKT.cur; if(!act) return;
    const prevOpen=act.openStep[side];
    if(prevOpen && prevOpen.step===canon) return;
    const prevCanon=prevOpen?prevOpen.step:null;
    if(prevOpen) closeOpenStep(act,side,now);
    let mod=act.openMod[side];
    const moduleStart=(canon==='approach'||canon==='pick4') ||
      (canon==='pick' && (!mod || prevCanon==='park' || prevCanon==='retreat' || prevCanon==='place'));
    if(moduleStart){
      if(mod) finalizeModule(act,side,now);
      const cnt=(canon==='pick4')?4:1;
      mod={side:side,seq:act.seq[side]+1,seqCount:cnt,start:now,end:null,dur:null};
      act.seq[side]+=cnt;
      act.openMod[side]=mod;
    } else if(canon!=='model' && !mod){
      mod={side:side,seq:++act.seq[side],start:now,end:null,dur:null};
      act.openMod[side]=mod;
    }
    act.openStep[side]={step:canon,start:now,mod:mod?mod.seq:null};
  }
  function liveSteps(act,now,busy){
    const steps=act.steps.slice();
    for(const side of ['R','L']){
      const s=act.openStep[side];
      if(s) steps.push({side:side,step:s.step,start:s.start,end:busy?now:(act.end||now),mod:s.mod});
    }
    return steps;
  }
  function renderMods(act,now){
    const el=document.getElementById('taktMods'); if(!el) return;
    if(!act){ el.textContent='模块节拍: —'; return; }
    const mods=act.modules.slice();
    if(TAKT.busy){
      for(const side of ['R','L']){
        const m=act.openMod[side];
        if(m) mods.push({side:m.side,seq:m.seq,dur:(now-m.start)/1000,start:m.start,end:now});
      }
    }
    if(!mods.length){ el.textContent='模块节拍: '+act.label+' 进行中…'; return; }
    const shown=mods.slice(-10);
    const txt=shown.map(m=>m.side+'#'+m.seq+' '+m.dur.toFixed(2)+'s').join(' · ');
    const avg=mods.reduce((a,m)=>a+m.dur,0)/mods.length;
    el.textContent='模块节拍: '+txt+(mods.length>10?' …':'')+' · 均 '+avg.toFixed(2)+'s';
    el.title=mods.map(m=>m.side+'#'+m.seq+' '+m.dur.toFixed(2)+'s').join(' · ');
  }
  function drawGantt(now){
    const cv=document.getElementById('taktGantt'); if(!cv) return;
    const ctx=cv.getContext('2d'); const W=360,H=138;
    ctx.setTransform(2,0,0,2,0,0); ctx.clearRect(0,0,W,H);
    const meta=document.getElementById('taktGanttMeta');
    const act=TAKT.busy?TAKT.cur:(TAKT.last||null);
    if(!act){
      ctx.fillStyle='#94a3b8'; ctx.font='10px system-ui'; ctx.textAlign='center';
      ctx.fillText('运行动作后按步骤1..N列出，时间轴固定 0–30s',W/2,H/2+4);
      if(meta) meta.textContent='固定 30s 窗 · 等待动作…';
      renderMods(null,now); return;
    }
    const rawSteps=liveSteps(act,now,TAKT.busy);
    const steps=rawSteps.map(s=>({...s,step:BATCH_MAP[s.step]||s.step}));
    const liveEnd=TAKT.busy?now:(act.end||now);
    const actStart=act.start;
    /* 时间轴固定 30 秒，不随动作时长缩放/滚动；始终 左=0s → 右=30s */
    const winStart=actStart, winMs=30000, winEnd=actStart+winMs;
    const isGreen=steps.some(s=>['toClamp','retract','flip','pickFlipped','park'].includes(s.step)) || /翻面|绿/.test(String(act.label||''));
    const rowOrder=(isGreen?GREEN_ROWS:RED_ROWS).slice();
    steps.forEach(s=>{ if(!rowOrder.includes(s.step)) rowOrder.push(s.step); }); /* 出现非常规步骤才追加 */
    const lm=60, rm=8, top=4, bottom=14;
    const bw=W-lm-rm;
    const rowH=Math.min(18,(H-top-bottom)/Math.max(1,rowOrder.length));
    ctx.strokeStyle='#cbd5e1'; ctx.lineWidth=1;
    ctx.beginPath(); ctx.moveTo(lm,H-bottom+1); ctx.lineTo(W-rm,H-bottom+1); ctx.stroke();
    rowOrder.forEach((step,i)=>{
      const y=top+i*rowH, cy=y+rowH/2;
      ctx.strokeStyle='#e8edf2'; ctx.beginPath(); ctx.moveTo(lm,cy); ctx.lineTo(W-rm,cy); ctx.stroke();
      ctx.fillStyle='#475569'; ctx.font='8.5px system-ui'; ctx.textAlign='right';
      ctx.fillText((i+1)+' '+ (STEP_LABEL[step]||step),lm-4,cy+3);
      steps.filter(s=>s.step===step).forEach(s=>{
        const a=Math.max(s.start,winStart), b=Math.min(s.end,winEnd);
        if(b<=a) return;
        const x=lm+((a-winStart)/winMs)*bw;
        const w=Math.max(2,((b-a)/winMs)*bw);
        const isR=(s.side==='R');
        ctx.fillStyle=isR?'#2563eb':'#ea580c';
        ctx.globalAlpha=0.9;
        const by=(isR?cy-5.5:cy+0.5);
        ctx.fillRect(x,by,Math.min(w,W-rm-x),5);
        ctx.globalAlpha=1;
        if(w>=18){
          ctx.fillStyle='#fff'; ctx.font='bold 6.8px ui-monospace,monospace'; ctx.textAlign='left';
          ctx.fillText((isR?'R':'L')+(s.mod||''),x+2,by+4.2);
        }
      });
    });
    /* 固定刻度 0s / 15s / 30s */
    ctx.fillStyle='#94a3b8'; ctx.font='7.5px ui-monospace,monospace'; ctx.textAlign='center';
    [0,15,30].forEach(sec=>{
      const x=lm+(sec*1000/winMs)*bw;
      ctx.fillText(sec.toFixed(1)+'s',x,H-3);
    });
    if(meta) meta.textContent='固定30s · R蓝 L橙 · '+act.label+' · '+((liveEnd-actStart)/1000).toFixed(1)+'s'+(TAKT.paused?' 已暂停':(TAKT.busy?' 进行中':''));
    renderMods(act,now);
  }
  function drawUph(now){
    const cv=document.getElementById('uphChart'); if(!cv) return;
    const ctx=cv.getContext('2d'); if(!ctx) return;
    const W=cv.width, H=cv.height;
    const L=44, R=66, T=16, B=20, pw=W-L-R, ph=H-T-B;
    const REF=969;
    const samps=TAKT.uphSamples||[];
    let ymax=REF;
    for(const q of samps) if(q.v*1.05>ymax) ymax=q.v*1.05;
    if(ymax>REF) ymax=Math.ceil(ymax/100)*100;
    const py=v=>T+ph-Math.max(0,Math.min(ymax,v))/ymax*ph;
    const UPH_WIN_MS=600000;  // 右侧 UPH 曲线 10 分钟滚动窗口
    const nowT=now!=null?now:(TAKT.paused&&TAKT.frozenAt?TAKT.frozenAt:performance.now());
    const t0=nowT-UPH_WIN_MS;
    const px=t=>L+Math.max(0,Math.min(1,(t-t0)/UPH_WIN_MS))*pw;
    ctx.clearRect(0,0,W,H);
    ctx.fillStyle='#f8fafc'; ctx.fillRect(0,0,W,H);
    ctx.font='10px ui-monospace,monospace'; ctx.textAlign='right'; ctx.textBaseline='middle';
    /* horizontal grid */
    for(let k=0;k<=2;k++){
      const y=T+ph*k/2;
      ctx.strokeStyle=k===0?'#cbd5e1':'#e2e8ee';
      ctx.lineWidth=1; ctx.beginPath(); ctx.moveTo(L,y); ctx.lineTo(L+pw,y); ctx.stroke();
      const val=Math.round(ymax*(1-k/2));
      ctx.fillStyle='#64748b'; ctx.fillText(String(val),L-5,y);
    }
    ctx.textAlign='left'; ctx.fillStyle='#94a3b8';
    ctx.fillText('10min 前',L,T+ph+12); ctx.textAlign='right'; ctx.fillText('现在',L+pw,T+ph+12);
    /* 1741 baseline/target */
    if(REF<=ymax){
      const yr=py(REF);
      ctx.save(); ctx.setLineDash([5,4]); ctx.strokeStyle='#16a34a'; ctx.lineWidth=1.2;
      ctx.beginPath(); ctx.moveTo(L,yr); ctx.lineTo(L+pw,yr); ctx.stroke(); ctx.restore();
      ctx.textAlign='left'; ctx.fillStyle='#15803d'; ctx.font='bold 10px ui-monospace,monospace';
      ctx.fillText('969 件/h',L+pw+4,yr);
    }
    /* realtime UPH series (sliding 10min window) */
    const pts=samps.filter(q=>q.t>=t0).map(q=>({x:px(q.t),y:py(q.v)}));
    if(pts.length){
      /* extend last sample to now as current horizontal */
      if(pts[pts.length-1].x<L+pw) pts.push({x:L+pw,y:pts[pts.length-1].y});
      ctx.beginPath(); ctx.moveTo(pts[0].x,py(0));
      for(const p of pts) ctx.lineTo(p.x,p.y);
      ctx.lineTo(pts[pts.length-1].x,py(0)); ctx.closePath();
      const g=ctx.createLinearGradient(0,T,0,T+ph);
      g.addColorStop(0,'rgba(11,127,139,.24)'); g.addColorStop(1,'rgba(11,127,139,.02)');
      ctx.fillStyle=g; ctx.fill();
      ctx.beginPath(); ctx.moveTo(pts[0].x,pts[0].y);
      for(let i=1;i<pts.length;i++) ctx.lineTo(pts[i].x,pts[i].y);
      ctx.strokeStyle='#0b7f8b'; ctx.lineWidth=2; ctx.stroke();
      const last=pts[pts.length-2]||pts[pts.length-1];
      ctx.beginPath(); ctx.arc(last.x,last.y,3.2,0,Math.PI*2); ctx.fillStyle='#0b7f8b'; ctx.fill();
      if(last.y>py(ymax)+12) ctx.fillStyle='#0b7f8b'; else ctx.fillStyle='#0b7f8b';
    }else{
      ctx.textAlign='center'; ctx.fillStyle='#94a3b8'; ctx.font='11px system-ui';
      ctx.fillText('开始摆盘后实时采样 UPH …',L+pw/2,T+ph/2);
    }
    const m=document.getElementById('uphMeta');
    if(m){
      const cur=TAKT.shownUph>0?TAKT.shownUph.toFixed(0):'—';
      m.textContent='目标 '+REF+' 件/h · 当前 '+cur+' 件/h · 10min'+(TAKT.paused?' · 已暂停':'');
    }
  }
  function render(now){
    const el=id=>document.getElementById(id);
    const avg=TAKT.shownAvg||0, uph=TAKT.shownUph||0;
    if(el('taktAvg')) el('taktAvg').textContent=avg>0?fmtSec(avg):'—';
    if(el('taktUph')) el('taktUph').textContent=uph>0?uph.toFixed(0):'—';
    if(el('taktCount')) el('taktCount').textContent=String(TAKT.shownCount||0);
    if(el('taktActive')) el('taktActive').textContent=((TAKT.shownActiveMs||0)/1000).toFixed(1);
    let note='优化配置: 红1208 / 绿886 / 黄604 件/h（底线 红900 / 绿660 / 黄450）· 整线 3.71 s/件 · 969 件/h';
    if(TAKT.lastAction && TAKT.lastAction.n>0){
      const a=TAKT.lastAction, per=a.sec/a.n, up=3600*a.n/a.sec;
      note+='<br>最近: '+a.label+' · '+a.n+'件 / '+a.sec.toFixed(1)+'s → '+per.toFixed(2)+' s/件 · '+up.toFixed(0)+' 件/h';
    }
    if(el('taktNote')) el('taktNote').innerHTML=note;
    const _now=(now!=null?now:performance.now());
    drawGantt(_now); drawUph(_now);
  }
  function freezePause(now){
    TAKT.paused=true; TAKT.pausePending=false; TAKT.frozenAt=now;
    const pbtn=document.getElementById('taktPause');
    if(pbtn){ pbtn.textContent='继续'; pbtn.classList.add('on'); }
    render(now);
    const st=document.getElementById('taktStage');
    if(st){ const el=document.getElementById('taktGanttMeta'); st.textContent='已暂停 · 完整节拍 '+((TAKT.cur&&TAKT.cur.start)?((now-TAKT.cur.start)/1000).toFixed(1)+'s':''); }
  }
  function tick(){
    if(TAKT.paused) return;                        // 暂停后冻结窗口刷新 (等完成后再暂停时冻结)
    const now=performance.now();
    const dt=TAKT._last?Math.min(1200,Math.max(0,now-TAKT._last)):0; TAKT._last=now;
    const s=snapTray(); let placedEvent=false;
    if(s){
      const total=s.tr+s.tl;
      if(!TAKT._init){ TAKT._init=true; TAKT.prevTray=total; TAKT.prevTrayR=s.tr; TAKT.prevTrayL=s.tl; }
      else{
        if(total>TAKT.prevTray){
          const d=total-TAKT.prevTray;
          TAKT.count+=d;
          TAKT.bySide.R+=Math.max(0,s.tr-TAKT.prevTrayR);
          TAKT.bySide.L+=Math.max(0,s.tl-TAKT.prevTrayL);
          placedEvent=true; TAKT.lastPlacedAt=now;      // 有光模块刚完成放置
        }
        TAKT.prevTray=total; TAKT.prevTrayR=s.tr; TAKT.prevTrayL=s.tl;
      }
    }
    const lbl=busyLabel();
    const _tOn=!!(window.__TEACHER_STATUS && window.__TEACHER_STATUS.on);
    if(lbl || (TAKT.count>0 && _tOn)) TAKT.activeMs+=dt;   // 教师整批口径: 含换盘/交接/换夹空档, 最终 210件/780s=969
    if(lbl){
      if(!TAKT.busy) startAction(lbl,now);
      else if(lbl!==TAKT.actionLabel){ closeAct(now); startAction(lbl,now); }
      if(!TAKT.paused && !TAKT.pausePending){ const st=document.getElementById('taktStage'); if(st) st.textContent=lbl+' · '+((now-TAKT.actionStart)/1000).toFixed(1)+'s'; }
    }else{
      if(TAKT.busy) closeAct(now);
      if(!TAKT.paused && !TAKT.pausePending){ const st=document.getElementById('taktStage'); if(st) st.textContent='空闲'; }
    }
    if(placedEvent) refreshShownTakt();           // 摆好一个光模块才更新 节拍/UPH
    if(TAKT.pausePending && (placedEvent || !lbl)){
      freezePause(now); return;
    }
    if(!TAKT.paused && now-TAKT._uiLast>180){ TAKT._uiLast=now; render(now); }
  }
  const btn=document.getElementById('taktReset');
  if(btn) btn.onclick=()=>{
    TAKT.count=0; TAKT.bySide={R:0,L:0}; TAKT.activeMs=0; TAKT.lastAction=null; TAKT.actions=[]; TAKT.modules=[];
    TAKT.cur=null; TAKT.last=null; TAKT.busy=false; TAKT.paused=false;
    TAKT.pausePending=false; TAKT.frozenAt=0; TAKT.lastPlacedAt=0;
    TAKT.shownAvg=0; TAKT.shownUph=0; TAKT.shownCount=0; TAKT.shownActiveMs=0;
    TAKT.uphSamples=[];
    const pbtn=document.getElementById('taktPause'); if(pbtn){ pbtn.textContent='暂停'; pbtn.classList.remove('on'); }
    const s=snapTray(); if(s){ TAKT._init=true; TAKT.prevTray=s.tr+s.tl; TAKT.prevTrayR=s.tr; TAKT.prevTrayL=s.tl; }
    render(performance.now());
  };
  const pbtn=document.getElementById('taktPause');
  if(pbtn) pbtn.onclick=()=>{
    if(TAKT.paused){                               // 继续刷新
      TAKT.paused=false; TAKT.pausePending=false;
      pbtn.textContent='暂停'; pbtn.classList.remove('on');
      render(performance.now());
      return;
    }
    if(TAKT.pausePending){                         // 再点一次取消等待暂停
      TAKT.pausePending=false;
      pbtn.textContent='暂停'; pbtn.classList.remove('on');
      const st=document.getElementById('taktStage'); if(st) st.textContent='继续运行';
      return;
    }
    const lbl=busyLabel();
    const act=TAKT.cur;
    const openMod=!!(act && (act.openMod.R || act.openMod.L));
    const justPlaced=TAKT.lastPlacedAt && (performance.now()-TAKT.lastPlacedAt<1500);
    if(lbl && act && openMod && !justPlaced){     // 正在取放: 等当前光模块完成放置再冻结
      TAKT.pausePending=true;
      pbtn.textContent='等本件…'; pbtn.classList.add('on');
      const st=document.getElementById('taktStage'); if(st) st.textContent='等待当前光模块放置完成后暂停…';
    }else{
      freezePause(performance.now());             // 空闲/无在制件: 立即按完整节拍点暂停
    }
  };
  document.body.classList.add('hasTakt');
  window.__TAKT_STATE=TAKT;
  window.__TAKT_STEP=onStep;
  setInterval(tick, 200);
  tick(); render();
})();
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

/* ─────────── YOLO 实时检测结果渲染 (/space/tray/scene/yolo_last) ─────────── */
let _yoloLastTs=null, _yoloPollBusy=false, _yoloPollTimer=null;
/* 右上角 YOLO 实时检测文字窗已按需求移除; 3D 检测框/感知渲染/YOLO 轮询保留 */
function yoloClear(){
  try{ while(YOLO_LAYER.children.length){ const o=YOLO_LAYER.children.pop(); YOLO_LAYER.remove(o); try{ if(o.geometry) o.geometry.dispose(); if(o.material) o.material.dispose(); }catch(e){} } }catch(e){}
}
function _yoloEsc(v){ return String(v==null?'':v).replace(/[&<>"]/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function yoloRenderResult(j){
  if(!PERCEP_ON) return;
  if(!j || !j.ok || !Array.isArray(j.boxes)) return;
  const boxes=j.boxes;
  yoloClear();
  const psp=(D&&D.pan&&D.pan.spec)||{}, tsp=(D&&D.tray&&D.tray.spec)||{};
  const bySide={R:0,L:0}, byCls={pan:0,tray:0};
  for(const b of boxes){
    const c=b.center_mm||[]; if(c.length<3) continue;
    const sideCam=String(b.side||'');
    const x0=Number(c[0]), y0=Number(c[1]);
    /* 只显示目标桌上的模块: ringF 前黄桌 x[230,830], ringB 后灰桌 x[-670,-70]; 红车 x>=880 不显示 */
    if(sideCam==='ringF' && (x0<230||x0>830||y0<-550||y0>1050)) continue;
    if(sideCam==='ringB' && (x0<-670||x0>-70||y0<-550||y0>1050)) continue;
    const topz=Number(b.top_z_mm!=null?b.top_z_mm:10);
    /* 单类模型 class_name=module: 按相机侧/顶面高度判断落在哪个区域 (不是方盘/料盘类型!)
       ringB → 后灰桌方盘区 z=36; ringF → 前黄桌 tray 区 z=10 */
    const isPan=(sideCam==='ringB') || (topz>=20);
    const sd=(Number(c[1])<250)?'R':'L'; bySide[sd]++; if(isPan) byCls.pan++; else byCls.tray++;
    const L=Number(psp.modL||149.7), W=Number(psp.modW||22.58), T=Number(psp.modH||10.0);
    const geo=new THREE.EdgesGeometry(new THREE.BoxGeometry(L,W,T));
    const col=isPan?0x22d3ee:0xf59e0b;
    const mat=new THREE.LineBasicMaterial({color:col,transparent:true,opacity:0.95,depthTest:false});
    const ln=new THREE.LineSegments(geo,mat);
    ln.position.set(Number(c[0]),Number(c[1]),Number(c[2]));
    ln.rotation.z=-(Number(b.yaw_deg||0)*Math.PI/180);
    ln.renderOrder=999;
    YOLO_LAYER.add(ln);
  }
  window.__YOLO_RENDER_LAST={ts:j.ts, n:boxes.length, pan:byCls.pan, tray:byCls.tray, R:bySide.R, L:bySide.L,
    frames:j.frames, ms:j.ms, server_ms:j.server_ms, engine:j.engine, weights:j.weights,
    built:YOLO_LAYER.children.length, at:Date.now()};
  try{ draw(true); }catch(e){}
}
async function yoloPoll(){
  if(!PERCEP_ON) return;
  if(_yoloPollBusy) return; _yoloPollBusy=true;
  try{
    const r=await fetch('/space/tray/scene/yolo_last?t='+Date.now(),{cache:'no-store'});
    if(r.ok){ const j=await r.json();
      if(j && j.ok && j.ts!==_yoloLastTs){ _yoloLastTs=j.ts; yoloRenderResult(j); }
    }
  }catch(e){}
  finally{ _yoloPollBusy=false; }
}
window.__YOLO_POLL=yoloPoll;
function _applyPercep(){
  try{ YOLO_LAYER.visible=PERCEP_ON; VIS_MARKS.visible=PERCEP_ON; }catch(e){}
  const b=document.getElementById('bPercep');
  if(b){ b.textContent='👁 感知渲染: '+(PERCEP_ON?'开':'关');
    b.style.borderColor=PERCEP_ON?'#0b7f8b':'#64748b'; b.style.color=PERCEP_ON?'#0b7f8b':'#64748b'; }
}
function setPercep(on){
  PERCEP_ON=!!on; try{ localStorage.setItem('zmax_percep_vis', PERCEP_ON?'1':'0'); }catch(e){}
  _applyPercep();
  if(PERCEP_ON){ _yoloLastTs=null; setTimeout(yoloPoll, 30); } else { try{ yoloClear(); }catch(e){} }
}
window.__PERCEP={get:()=>PERCEP_ON, set:setPercep};
(function(){ const b=document.getElementById('bPercep'); if(b) b.onclick=()=>setPercep(!PERCEP_ON); _applyPercep(); })();
window.__YOLO_DEBUG=()=>{ const out=YOLO_LAYER.children.slice(0,16).map(o=>{ const v=o.position.clone().project(cam); return {pos:o.position.toArray().map(x=>Math.round(x)), ndc:[+v.x.toFixed(2),+v.y.toFixed(2),+v.z.toFixed(2)], vis:o.visible, hex:o.material&&o.material.color&&o.material.color.getHexString()}; }); return {n:YOLO_LAYER.children.length, groupVisible:YOLO_LAYER.visible, cam:cam.position.toArray().map(x=>Math.round(x)), sample:out}; };
window.__YOLO_CLEAR=()=>{ yoloClear(); };
if(!_yoloPollTimer){ _yoloPollTimer=setInterval(yoloPoll, 700); setTimeout(yoloPoll, 800); }
window.__RIGID={
  count:()=>{ if(!RIGID.builtAt) refreshRigidColliders(); return RIGID.total; },
  list:()=>{ if(!RIGID.builtAt) refreshRigidColliders(); return RIGID.meta.slice(); },
  refresh:()=>refreshRigidColliders(),
  hits:()=>({n:RIGIDCOL.n, list:(RIGIDCOL.hits||[]).slice()}),
  checkArm:(side)=>{ const a=ARMS[side]; if(!a) return null; return _flipClear(a,a.q); }
};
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
/* 世界上坐标 → 会处理「件被挂在盘的组里」这种情况:
   件是 pan 的子物体(换盘时整盘一起走), 这时 position 是局部坐标, 直接写世界坐标会把它甩到盘外(+535/-297),
   表现就是「盘看着是空的, 件不见了」—— 实测就是这么消失的 */
function setWorldPos(mesh, p){
  const par=mesh.parent;
  if(par && par!==scene){
    const v=new THREE.Vector3(p[0],p[1],p[2]);
    par.updateMatrixWorld();
    par.worldToLocal(v);
    mesh.position.copy(v);
  } else {
    mesh.position.set(p[0],p[1],p[2]);
  }
}
/* ── 全局重力约束 (老倪要求的硬约束) ──
   件一旦脱离吸盘: ① 不许横向移动 (x/y 锁死) ② 只许下降不许上升 ③ 落到支撑面(方盘底/料盘面)即停。
   目的: 现场看到的"放下后自己横着飞到 r3"在物理上不可能发生。 */
/* 托住这只件的容器 (方盘/料盘): 命中足迹就返回 group + 件心的局部落位 z。
   件挂进容器后就是"有摩擦地跟着盘走" —— 盘被搬走/上车/换车, 件一个坐标都不用重写。 */
function supportOf(x,y,curZ){
  try{
    const mh=((D.module&&D.module.H)||10), T=((D.tray&&D.tray.spec&&D.tray.spec.T)||10);
    let best=null;
    TRAYS.forEach(function(t){ const g=t.group||t; if(!g||!g.visible) return;
      const w=g.getWorldPosition(g.position.clone());
      if(Math.abs(x-w.x)<=282 && Math.abs(y-w.y)<=198){
        const fl=T/2+mh/2;                                   // 件心相对盘心
        const wz=w.z+fl;
        if(wz<=curZ+1.2 && (!best||wz>best.wz)) best={g:g, floor:fl, wz:wz};
      } });
    Object.keys(PANBY_ID).forEach(function(k){ const g=PANBY_ID[k]; if(!g) return;
      const w=g.getWorldPosition(g.position.clone());
      const H=((D.pan&&D.pan.spec&&D.pan.spec.H)||40);
      if(Math.abs(x-w.x)<=165 && Math.abs(y-w.y)<=165){
        const fl=H/2-mh/2-4.0;
        const wz=w.z+fl;
        if(wz<=curZ+1.2 && (!best||wz>best.wz)) best={g:g, floor:fl, wz:wz};
      } });
    if(!best) best=planeSupport(x,y,curZ);
    return best;
  }catch(e){ return null; }
}
function releasedSet(m){
  if(!m) return;
  const p=wpos(m);
  const sup=supportOf(p[0],p[1],p[2]);
  if(!m.userData) m.userData={};
  if(sup && sup.g){
    /* 有容器: 记成"相对容器的锚" —— 盘怎么动件怎么动 (摩擦), 件在盘内不许横向滑, 只许落到盘面。
       注意不要 reparent: 件脱离盘后还要能回到场景坐标, 挂进盘会把后续写坐标的口径弄乱。 */
    const w=sup.g.getWorldPosition(sup.g.position.clone());
    m.userData._rel={g:sup.g, ox:p[0]-w.x, oy:p[1]-w.y, oz:Math.min(p[2]-w.z, sup.floor), floor:sup.floor};
  } else if(sup){
    /* 只有平面支撑 (台面 / 架子车层板): 锁 x/y, 竖直落到那个面 */
    m.userData._rel={x:p[0], y:p[1], z:Math.min(p[2], sup.wz)};
  } else {
    m.userData._rel={x:p[0], y:p[1], z:p[2]};
  }
}
function _panFloorZ(g){
  const w=g.getWorldPosition(g.position.clone());
  const H=((D.pan&&D.pan.spec&&D.pan.spec.H)||40), mh=((D.module&&D.module.H)||10);
  return {x:w.x, y:w.y, z:w.z + H/2 - mh/2 - 4.0, hx:165, hy:165};
}
/* 全平面支撑面: 台面与架子车层板 (没有这两片, 落到台面/架上的件会被判"无支撑"一直悬空) */
function planeSupport(x,y,curZ){
  let best=null;
  try{
    const mh=((D.module&&D.module.H)||10);
    const _tblx0=(D.table&&D.table.pos_mm?D.table.pos_mm[0]:650);
    const _tblx1=(D.table_gray&&D.table_gray.pos_mm?D.table_gray.pos_mm[0]:null);
    if(Math.abs(x-_tblx0)<=300 && Math.abs(y-250)<=800){ const wz=0+mh/2; if(wz<=curZ+1.2) best={floor:mh/2, wz:wz}; }
    if(_tblx1!==null && Math.abs(x-_tblx1)<=300 && Math.abs(y-250)<=800){ const wz=0+mh/2; if(wz<=curZ+1.2) best={floor:mh/2, wz:wz}; }
    const racks=(D.rack&&D.rack.inst?D.rack.inst:[]);
    racks.forEach(function(r){ const p=(r.pos||[0,0,0]);
      if(Math.abs(x-p[0])<=300 && Math.abs(y-p[1])<=225){
        [120,435,750].forEach(function(L){ const wz=(p[2]+L-750)+mh/2;   // 层板顶面世界 z
          if(wz<=curZ+1.2 && (!best||wz>best.wz)) best={floor:mh/2, wz:wz}; }); } });
  }catch(e){}
  return best;
}
function supportZAt(x,y,curZ){
  let z=null;
  try{
    TRAYS.forEach(function(t){ const g=t.group||t; if(!g) return;
      const w=g.getWorldPosition(g.position.clone());
      if(Math.abs(x-w.x)<=282 && Math.abs(y-w.y)<=198){
        const top=w.z+10;                                  // 料盘面 + 件高一半
        if(top<=curZ+0.8 && (z===null||top>z)) z=top; } });
    Object.keys(PANBY_ID).forEach(function(k){ const g=PANBY_ID[k]; if(!g) return;
      const f=_panFloorZ(g);
      if(Math.abs(x-f.x)<=f.hx && Math.abs(y-f.y)<=f.hy){
        if(f.z<=curZ+0.8 && (z===null||f.z>z)) z=f.z; } });
  }catch(e){}
  return z;
}
let GRAV_T=0;
setInterval(function(){
  const now=performance.now(); const dt=Math.min(0.1,(now-(GRAV_T||now))/1000); GRAV_T=now;
  modMeshes().forEach(function(m){
    if(!m||!m.visible) return;
    const r=m.userData&&m.userData._rel; if(!r) return;
    if(r.g){                                       // 在容器里: 跟着容器走 (摩擦), 只管竖直
      if(!r.g.parent){ delete m.userData._rel; return; }
      let oz=Math.min(r.oz, r.floor);
      if(oz > r.floor+0.4) oz=Math.max(r.floor, oz - Math.max(0.025, 1.2*dt));
      if(oz < r.floor-0.4) oz=r.floor;              // 穿模: 抬到盘面
      r.oz=oz;
      const w=r.g.getWorldPosition(r.g.position.clone());
      const tgt=[w.x+r.ox, w.y+r.oy, w.z+oz];
      const p2=wpos(m);
      if(Math.abs(p2[0]-tgt[0])>0.05 || Math.abs(p2[1]-tgt[1])>0.05 || Math.abs(p2[2]-tgt[2])>0.05)
        setWorldPos(m, tgt);                        // ox/oy 恒定 ⇒ 盘内绝不横向滑动
      return;
    }
    const p=wpos(m);
    let x=r.x, y=r.y, z=Math.min(p[2], r.z);        // 横向锁死 + 不许上升
    const sup=supportZAt(x,y,z);
    if(sup!==null && z > sup+0.4) z=Math.max(sup, z - Math.max(25, 1200*dt));   // 竖直下落
    /* 已经沉到支撑面以下 (放的目标比盘面还低): 这不是"上升", 是消除穿模 —— 直接抬到盘面并锁定,
       否则它会一直嵌在盘里, 每 250ms 报一次"碰撞重合", 永远缓不过来 (= 用户看到的"又碰撞了") */
    if(sup!==null && z < sup-0.4){ z=sup; r.z=sup; }
    if(sup!==null && Math.abs(z-sup)<=0.6){ z=sup; r.z=sup; }
    if(Math.abs(p[0]-x)>0.05 || Math.abs(p[1]-y)>0.05 || Math.abs(p[2]-z)>0.05)
      setWorldPos(m,[x,y,z]);
  });
}, 50);
function placeMods(sd, k, f, tcp){
  const kf=sd.kf; if(!kf) return;
  CARRY.clear();                                  // 每帧重算: 只有当前被抱着的件免碰撞
  const cur=kf[k], si=cur.step-1, idx=WPN.indexOf(cur.wp);
  sd.items.forEach(o=>{
    if(o.kind!=='mod' || !o.mesh) return;
    let p=null;
    if(o.i===si){                                  // 正在搬这一个
      CARRY.add(o.mesh); HOVT.delete(o.mesh);
      if(o.mesh.userData) delete o.mesh.userData._rel;   // 被吸盘接管 ⇒ 解除重力束缚
      o._relDone=0;
      p=wpsAt(o, idx, f, tcp, sd.toolLen) || o.from;
    } else if(o.i<si){                             // 已搬完 → 停在它被放下的地方 (不再按槽重算)
      /* 旧写法每帧按 traySlotWorld(o.rc) 重写: 一旦 rc 与机械臂实际放的位置不一致,
         件会被瞬间横向拽到另一行 (现场看到"放下后自己飞到 r3")。
         新口径: 放下即锁定, 只允许竖直下降 (见 gravityGuard)。 */
      o.mesh.visible=true;
      if(!o._relDone){ releasedSet(o.mesh); o._relDone=1; }
      return;
    } else {                                       // 还没轮到 → 就让它待在原处, 一个坐标都不写
      /* 旧写法按 (o.srcPanId,o.k) 重算源槽位: 一旦方盘被 ③换盘 搬过, id 指向的盘已不在原位,
         12 个件会被整组画到别处 ⇒ 桌面方盘看着"件没了"。⇒ 未轮到的件一律不动。 */
      o.mesh.visible = true;
      return;
    }
    setWorldPos(o.mesh, p);                        // 见 setWorldPos: 挂在盘里的件必须按局部坐标写
    o.mesh.visible = true;                         // 被「清空/下车」隐藏过的件, 一上料就要现身 (否则盘子里看不见)
  });
}
/* 盘里属于这只盘的光模块 (第一次调用时抓基线偏移, 之后每帧跟随) */
function panKids(o){
  /* 关键: 件可能是**盘的子物体**(mountTo 把 432 个件挂进各自方盘), 它们的 position 是局部坐标。
     旧代码拿局部 d=m.position 去减盘的世界坐标 p=o.mesh.position, off 变成 (局部−世界),
     再把 p+off 直接写回 position ⇒ 件被搬到"局部坐标当世界坐标"的位置(桌面方盘的件瞬间飞到原点附近看不见,
     看着就像"12 个只剩 1 个")。 ⇒ 一律走世界坐标 + setWorldPos(带父级变换)。 */
  const pw=o.mesh.getWorldPosition(o.mesh.position.clone());
  if(!o._kids){
    const isTray=(o.kind==='tray');                       // 料盘 545×380 里装 30 件; 方盘 315×230 里装 12 件
    const hx=isTray?290:170, hy=isTray?200:175;
    o._kids=[];
    scene.traverse(m=>{
      if(!(m.isGroup&&((m.userData&&m.userData.isModule)||m.children.filter(c=>c.isMesh).length===4))) return;
      if(m.userData._pclaim) return;
      const mw=m.getWorldPosition(m.position.clone()), dz=mw.z-pw.z;
      const inZ = isTray ? (dz>=0 && dz<=22) : (Math.abs(dz-11)<=8);    // 方盘: 盘心→件心 11mm (不抓上下层)
      if(Math.abs(mw.x-pw.x)<=hx && Math.abs(mw.y-pw.y)<=hy && inZ){
        m.userData._pclaim=1;
        o._kids.push({m:m, off:[mw.x-pw.x, mw.y-pw.y, mw.z-pw.z]});
      }
    });
  }
  o._kids.forEach(k=>{
    if(k.m.parent===o.mesh) return;          // 已经是这只盘的子物体: 盘动它就动, 再写一次反而会错位
    setWorldPos(k.m, [pw.x+k.off[0], pw.y+k.off[1], pw.z+k.off[2]]);
  });
}
let _CARRY_FRAME=0;
function setMods(sd, k, f, tcp){
  const kf=sd.kf, cur=kf[k], si=cur.step-1, idx=WPN.indexOf(cur.wp);
  /* 每帧(同一台架的两次 setMods)只清一次, 否则第二只臂会把第一只臂的"在吸盘上"冲掉 */
  const fn=(typeof PLAY!=='undefined'&&PLAY.frame)||0;
  if(fn!==_CARRY_FRAME){ CARRY.clear(); _CARRY_FRAME=fn; }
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
  const arm=ARMS[sd.arm]; if(arm){
    try{
      const _busy=(typeof REDLOAD!=='undefined'&&REDLOAD.on)||(typeof FLIPLOAD!=='undefined'&&FLIPLOAD.on)
        ||(typeof DRIVE_BUSY!=='undefined'&&(DRIVE_BUSY.R||DRIVE_BUSY.L))
        ||(typeof PLAY!=='undefined'&&PLAY.on)
        ||!!(window.__TEACHER_STATUS&&window.__TEACHER_STATUS.on);
      const _others=SIDES.filter(s=>s!==sd && !s.done && s.kf && s.kf.length>1);
      /* 只有「没有别的臂还在动作、也没有实时上料/教师流程/驱动在跑」时才回待机位;
         否则右臂单吸盘先做完就自回待机位, 低位 J1 大回旋穿过翻转电机/身体 (2026-12-28 实测 tcp 绕 z=167.6 画大圈 clr=-1mm) */
      if(!_busy && !_others.length) _smoothArmsHome(null);
    }catch(e){}
  }
}
function ageStamp(){ PLAY.lastDraw=performance.now(); }
function advance(dt){
  let allDone=true, txt=[];
  SIDES.forEach(sd=>{
    if(sd.done) return;
    const kf=sd.kf;
    const a=kf[sd.k], b=kf[Math.min(sd.k+1,kf.length-1)];
    const d=Math.hypot(a.xyz[0]-b.xyz[0],a.xyz[1]-b.xyz[1],a.xyz[2]-b.xyz[2]);
    // 时长不只按直线距离: 关节要转得多就多给时间(按 200°/s), 否则一帧内甩腕 = 画面上的「绕大回环」
    let dj=0; if(a.q&&b.q) for(let i=0;i<6;i++) dj=Math.max(dj, Math.abs(b.q[i]-a.q[i]));
    const dur=Math.max(240, (d/300)*1000, (dj*57.2958/200)*1000);   // 固定正常速度 (1x), 不再倍速
    sd.t+=dt;
    const f=Math.min(1, sd.t/dur);
    sd.f=f;
    const arm=ARMS[sd.arm];
    const stExec=sd.plan.steps[a.step-1]||null;
    if(!sd.exec || sd.exec.step!==a.step){ execResetSide(sd, stExec); }
    let activeExec=false;
    if(arm){
      const baseQ=a.q.map((v,i)=>v+(b.q[i]-v)*f);
      activeExec=_execActiveWp(a.wp) && !!(sd.exec && sd.exec.ready);
      if(activeExec && sd.exec && sd.exec.qBias && sd.exec.qBias.some(x=>Math.abs(x)>1e-7)){
        arm.q=baseQ.map((v,i)=>Math.max(-3.0, Math.min(3.0, v+sd.exec.qBias[i])));
      } else {
        if(sd.exec && !activeExec) sd.exec.qBias=[0,0,0,0,0,0];
        arm.q=baseQ;
      }
    }
    if(sd.exec && stExec && stExec.wps && stExec.wps.length>=5 && arm){
      const _wpn=['approach','pick','lift','over','place','retreat'];
      const _i=_wpn.indexOf(a.wp);
      if(_i>=0){
        let _tot=0, _cum=0, _seg=0;
        for(let _q=0;_q<stExec.wps.length-1;_q++){
          const _p=stExec.wps[_q].xyz, _r=stExec.wps[_q+1].xyz;
          const _l=Math.hypot(_p[0]-_r[0],_p[1]-_r[1],_p[2]-_r[2]);
          _tot+=_l;
          if(_q<_i) _cum+=_l;
          if(_q===_i) _seg=_l;
        }
        if(sd.exec.traj && sd.exec.wpIdx && sd.exec.wpIdx[_i]!=null && sd.exec.wpIdx[_i+1]!=null){
          const _tr=sd.exec.traj, _i0=sd.exec.wpIdx[_i], _i1=sd.exec.wpIdx[_i+1];
          const _pp=[a.xyz[0]+(b.xyz[0]-a.xyz[0])*f, a.xyz[1]+(b.xyz[1]-a.xyz[1])*f, a.xyz[2]+(b.xyz[2]-a.xyz[2])*f];
          let _bi=_i0, _be=1e18;
          for(let _q=_i0;_q<=_i1;_q++){ const _t=_tr[_q], _l=Math.hypot(_t.x-_pp[0],_t.y-_pp[1],_t.z-_pp[2]); if(_l<_be){_be=_l;_bi=_q;} }
          sd.exec.sHint=_tr[_bi]?_tr[_bi].s:null;
        } else {
          const _cLen=(sd.exec.metrics&&sd.exec.metrics.length_mm)||_tot;
          sd.exec.sHint = _tot>0 ? ((_cum + f*_seg) * (_cLen/_tot)) : null;
        }
      }
    }
    const tcp=arm?updateArm(arm):null;
    if(arm && tcp && activeExec){ execCorrectTick(sd, tcp, a); }
    setMods(sd, sd.k, f, tcp);
    const st=sd.plan.steps[a.step-1]||{};
    txt.push(sd.arm+' 步'+a.step+'/'+sd.plan.n+' '+((st.kind==='mod')?((st.phase==='unload')?'倒盘':'上料'):(st.what||a.wp)));
    if(f>=1){
      sd.k++; sd.t=0;
      if(sd.k>=kf.length-1){ sd.k=kf.length-1; sd.done=true; finishSide(sd); }
    }
    if(!sd.done) allDone=false;
  });
  statEl.textContent='▶ 播放 · '+txt.slice(0,2).join('  |  ')
    + (EXEC.on ? ' · 🛡correct '+EXEC.calls+' 拍' : '');
  if(SEQON) seqSync();
  draw();
  return allDone;
}
/* 播放看门狗: 帧不再前进 (异常/隐藏标签页/断线) 就自动停播, 否则 PLAY.on=true 会把按钮锁死 → 看起来"卡住" */
/* 播放看门狗: 前台 6s 没有新帧 (标签页被遮挡/浏览器节流/长卡顿) 就重启动画循环;
   后台标签页不判卡死. 用代数 gen 保证重启后旧 rAF 链自动失效, 不会双循环 */
function scheduleTick(){
  const g=PLAY.gen||0;
  requestAnimationFrame(function(ts){ if((PLAY.gen||0)!==g) return; tick(ts); });
}
function startTick(){
  PLAY.gen=(PLAY.gen||0)+1; PLAY.loop=true; PLAY.lastT=0;
  scheduleTick();
}
setInterval(function(){
  try{
    if(!PLAY.on) return;
    if(document.hidden) return;
    const t=performance.now();
    /* ⚠ 2026-12-16: 旧判据 `if(PLAY.lastT && t-PLAY.lastT>6000) startTick()` 有死锁:
       被遮挡/切标签时 startTick() 把 PLAY.lastT 置 0; 若当时 rAF 回调被浏览器丢弃,
       lastT 永远为 0 → 条件永久为假 → PLAY.on=true 一直挂着, 画面冻住(用户「又卡住了」).
       现在改用 draw() 真正刷新时写的 PLAY.lastDraw 判卡, 且强制直接推一帧(dt=60ms)+ 重挂 rAF,
       不依赖上一次 startTick 是否真被调度到. */
    const last=PLAY.lastDraw||0;
    if(!last) return;
    if((t-last)>6000){
      PLAY.lastT=t-60;
      try{ tick(t); }catch(e){ window.__ERR&&window.__ERR.push('watchdog tick: '+(e&&e.message||e)); }
    }
  }catch(e){}
}, 1500);
document.addEventListener('visibilitychange',()=>{
  if(!document.hidden && PLAY.on) startTick();
});
function tick(now){
  if(!PLAY.on){ PLAY.loop=false; return; }
  PLAY.loop=true;
  PLAY.frame=(PLAY.frame||0)+1;                 // 帧号: 每帧给 CARRY 一次"该清了"的信号
  if(!PLAY.lastT) PLAY.lastT=now;
  const dt=Math.min(90, now-PLAY.lastT); PLAY.lastT=now;
  const allDone=advance(dt);
  if(allDone){
    dropCarried();
    PLAY.on=false; PLAY.loop=false;
    statEl.textContent = (PLAN.task==='下车')
      ? '完成: 空 tray 盘已回到桌面原位 (每侧 1 盘)'
      : (PLAN.task==='上车')
      ? '完成: 满 tray 已上蓝色箱式小车 (落在车上 tray 上面, 叠放; 每侧 1 盘 30 件)'
      : (PLAN.task==='补满')
      ? '完成: tray 补满 · 每侧 6 件 → 第3排 6 个空槽 (双侧并行 · 每件抬 '+PLAN.up_mm+'mm)'
      : (PLAN.task==='换盘')
      ? '完成: 换盘 · 空方盘先上架子车中层(外侧绕入) · 架顶满盘再落桌面方盘位 (双侧并行 · 每步抬 '+PLAN.up_mm+'mm)'
      : (PLAN.n_mod_load==null)
      ? '完成: 上料 '+PLAN.n_mod+' 件 · 方盘→tray (双侧并行 · 每件抬 '+PLAN.up_mm+'mm · 不交叉)'
      : '完成: 双臂各上料 '+PLAN.n_mod_load/2+' 个 → 6 只 tray 满 → 倒盘 '+PLAN.n_mod_back/2
        +' 个回空方盘 (空盘取自架子车, 满盘回存货位) · 全程无漂浮';
    draw(); return;
  }
  scheduleTick();
}
function resetItems(){
  VISION_RESULT=null;
  SIDES.forEach(sd=>{
    sd.k=0; sd.t=0; sd.done=false; sd.exec=null; sd.corrMap=null; sd._pref=false;
    sd.items.forEach(o=>{ if(!o.mesh) return;
      if(o.kind==='mod') return;               // 模块由 placeMods 按状态摆回源盘
      o.mesh.position.set(...o.from);        // 盘的起点 = 这次规划里的真实起点 (不要回 home: 盘被搬过之后 home 就过时了)
      if(o.kind==='tray') o.mesh.visible=false;
    });
    if(sd.items.length && sd.kf){ try{ placeMods(sd, 0, 0, null); }catch(e){} }
  });
  /* 硬保证: 播放中任何"件"都不许被隐藏 —— 方盘里的件必须一直在画面上(老倪要求) */
  scene.traverse(o=>{ if(o.isGroup && ((o.userData&&o.userData.isModule) || (o.children && o.children.filter(c=>c.isMesh).length===4))) o.visible=true; });
  resetPanClaims();
  /* 只把「本步规划里的盘」摆好; 其它盘保持当前所在位置 (否则换盘搬过的盘会被全部拉回 home, 垛层就白算了) */
  const inPlan=new Set();
  SIDES.forEach(sd=>sd.items.forEach(o=>{ if(o.kind==='pan'||o.kind==='tray') inPlan.add(o.mesh); }));
  TRAYS.forEach(t=>{ const g=t.group||t; if(inPlan.has(g)||!g.userData||!g.userData.home) return;
    g.visible=((g.userData.lvl||0)===0); });
  ['R','L'].forEach(k=>{ const a=ARMS[k]; if(a){ a.q=a.q0.slice(); updateArm(a); } });
}
/* 就地解一臂的关键帧 (没有服务端 ik.json 时用; 上料实时计划走这条) */
function solveSideKf(sd){
  const arm=ARMS[sd.arm]||ARMS[sd.side]; if(!arm||!sd.plan) return;
  let q=arm.q.slice(); const out=[]; let worst=0;
  sd.plan.steps.forEach(function(st){
    (st.wps||[]).forEach(function(w){
      let best=ikSolve(q, w.xyz, 45), t=tcpOf(best, arm.base);
      let bestE=Math.hypot(t[0]-w.xyz[0], t[1]-w.xyz[1], t[2]-w.xyz[2]);
      if(bestE>3){ for(let r=0;r<2;r++){ const qq=ikSolve(best, w.xyz, 70); const t2=tcpOf(qq, arm.base);
        const e=Math.hypot(t2[0]-w.xyz[0], t2[1]-w.xyz[1], t2[2]-w.xyz[2]);
        if(e<bestE){ bestE=e; best=qq; } } }
      q=best.slice(); if(bestE>worst) worst=bestE;
      out.push({step:st.i, wp:w.n, grip:w.grip, q:q.slice(), xyz:w.xyz, err:+bestE.toFixed(1)});
    });
  });
  sd.kf=out; sd.errMax=+worst.toFixed(1);
}
function playPlan(){
  if(!PLAN){ statEl.textContent='还没有规划数据 (plan.json 没取到)'; return; }
  if(PLAY.on){ PLAY.on=false; return; }
  if(!SIDES.length){ statEl.textContent='没有可播的规划'; return; }
  if(SIDES.some(s=>!s.kf)){ statEl.textContent='IK 未就绪 (ik.json): 刷新一下, 服务端正在解'; return; }
  resetItems();
  execResetAll();
  PLAY.lastT=0; PLAY.on=true;
  statEl.textContent='▶ 双臂同时播放 ('+PLAN.n+' 步 · 🛡correct 每拍生效)';
  startTick();
}
if(QS.get('lite')==='1'){ statEl.textContent='只读画面 (lite) · 未加载 plan/ik'; }   // HMI 侧窗: 只要静态几何
else loadPlan();
/* ▶ 播放全流程 = ① 视觉引导(冻结计划) + ② 上料(原样执行) —— 同一条验证过的链路。
   旧的 432 步演示规划是早期生成的, 槽位与净空都已过期 (会在第 101 步冲进已满的方盘 →
   看起来像「多出来一个件」+ 碰撞急停), 不再让它跑。 */
const _bPlay=document.getElementById('bPlay'); if(_bPlay) _bPlay.onclick=async()=>{
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  if(ESTOP){ healOverlaps(); }
  if(ESTOP){ statEl.textContent='⛔ 处于碰撞急停状态 — 先点 ↺ 复位场景 解除, 再重来'; return; }
  /* 全流程 = 重新看一遍再规划: 必须清掉上一轮冻结计划, 否则下面的等待会被旧 PLAN_RUN 立即放行,
     带着旧计划抢跑新一轮扫描 ⇒ 把件叠到已占槽位上触发碰撞急停 */
  PLAN_RUN=null; PLAN_RUN_IK=null;
  const tok=++PLAY_TOK;
  await runVision();
  /* runVision 里的 await/setTimeout 不一定等得到 PLAN_RUN 落定 ⇒ 显式等计划真的冻结 (最多 12s) */
  for(let i=0;i<40 && !PLAN_RUN;i++) await new Promise(r=>setTimeout(r,300));
  if(tok!==PLAY_TOK) return;                  // 等待期间按过停止/复位/重新开始 ⇒ 本次作废, 不抢跑
  if(!PLAN_RUN){ statEl.textContent='① 没生成计划 (槽位/取件都不满足): '+(document.getElementById('stat').textContent||''); return; }
  await runTask();
};
document.getElementById('bTask').onclick=()=>{
  if(REDLOAD.on){ REDLOAD.tok++; REDLOAD.on=false; statEl.textContent='上料已停止'; return; }
  runRedLoad();
};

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
/* 🧠 ① 真实 YOLO 视觉引导: 用页面自己的 3D 场景离屏渲 2 帧 (近/远顶视) → 服务端跑
   models/yolo_tray_mod3d_pose.pt (YOLO11n-Pose 4 角点 + PnP/水平面约束) → 3D center/yaw.
   注意: 位姿/占用/取件清单全部来自检测结果, 不再读场景 truth; truth 只用于把检测
   center 对齐到已知槽位编号 (14mm 内) 以及相机几何。 */
function visionFromYolo(j){
  const psp=D.pan.spec, N=12, pt=psp.modW+2.0;
  /* 源方盘 = 后灰桌中间两盘(有 table_gray 时); 前面黄桌 tray 单独走 tSlots 映射 */
  const pans=sourcePanStacks();
  const pSlots=[], tSlots=[];
  pans.forEach(st=>{ for(let k=0;k<N;k++){
    const lx=-N*pt/2+psp.modW/2+k*pt;
    const x=st.xyz[0], y=st.xyz[1]+lx, z=st.xyz[2]+psp.H/2-psp.modH/2-4.0;
    pSlots.push({id:st.id,k:k,x:x,y:y,z:z,side:(st.xyz[1]<250?'R':'L')});
  }});
  const tsp=D.tray.spec;
  ['R_tray1','L_tray1'].forEach(tid=>{ if(!TRAYBY_ID[tid]) return;
    for(let rr=0;rr<tsp.nX;rr++) for(let cc=0;cc<tsp.nY;cc++){
      const p=traySlotWorld(tid,[rr,cc]);
      if(p) tSlots.push({tid:tid,r:rr,c:cc,x:p[0],y:p[1],z:p[2],bit:(1<<(rr*tsp.nY+cc))});
    }});
  const occ={R:{tid:'R_tray1',mask:0,busy:0,free:tsp.nX*tsp.nY},
             L:{tid:'L_tray1',mask:0,busy:0,free:tsp.nX*tsp.nY}};
  const src={R:[],L:[]}, dets=[], seenPan={}, seenTray={}, perSide={R:0,L:0};
  let confSum=0, nBox=0, nPan=0, nTray=0, nUnmapped=0;
  /* 单类光模块模型: 不再依赖 class_id=pan/tray; 用 3D 位置就近归到源方盘槽或 tray 槽 */
  (j.frames||[]).forEach(fr=>{
    (fr.boxes_3d||[]).forEach(b=>{
      nBox++; confSum+=(b.conf||0);
      const c=b.center_mm||[0,0,0], fside=String(fr.side||'');
      const cand=[];
      pSlots.forEach(q=>{ const dd=(c[0]-q.x)*(c[0]-q.x)+(c[1]-q.y)*(c[1]-q.y);
        if(dd<=196 && Math.abs(c[2]-q.z)<=8) cand.push({kind:'pan',dd:dd,q:q}); });
      tSlots.forEach(q=>{ const dd=(c[0]-q.x)*(c[0]-q.x)+(c[1]-q.y)*(c[1]-q.y);
        if(dd<=196 && Math.abs(c[2]-q.z)<=7) cand.push({kind:'tray',dd:dd,q:q}); });
      cand.sort((a,b2)=>a.dd-b2.dd);
      const hit=cand[0];
      if(!hit){ nUnmapped++; return; }
      if(hit.kind==='pan'){
        const best=hit.q; nPan++;
        const key=best.id+':'+best.k;
        if(!seenPan[key]){ seenPan[key]=1;
          const id='y_'+best.id.replace(/[^A-Za-z0-9_]/g,'_')+'_'+best.k+'_'+dets.length;
          src[best.side].push(id+'@'+best.id+':'+best.k+'@'
            +[c[0],c[1],c[2]].map(v=>Math.round(v*10)/10).join(','));
          dets.push({side:best.side,kind:'pan',slot:key,xyz:c,yaw:b.yaw_deg,conf:b.conf,cls:b.class_name,frame:fside});
          perSide[best.side]=(perSide[best.side]||0)+1;
        }
      } else {
        const best=hit.q; nTray++;
        const key=best.tid+':'+best.r+':'+best.c;
        if(!seenTray[key]){ seenTray[key]=1;
          const sd=best.tid.indexOf('R')===0?'R':'L', o=occ[sd];
          if(!(o.mask&best.bit)){ o.mask|=best.bit; o.busy++; o.free=tsp.nX*tsp.nY-o.busy; }
          dets.push({side:sd,kind:'tray',slot:key,xyz:c,yaw:b.yaw_deg,conf:b.conf,cls:b.class_name,frame:fside});
          perSide[sd]=(perSide[sd]||0)+1;
        }
      }
    });
  });
  return {src:src, occ:occ, dets:dets, stats:{nBox:nBox,nPan:nPan,nTray:nTray,nUnmapped:nUnmapped,
    conf:nBox?confSum/nBox:0, perSide:perSide, ms:j.ms, server_ms:j.server_ms, client_ms:j.client_ms,
    frames:(j.frames||[]).map(f=>({side:f.side,n:f.n})), weights:j.weights}};
}
async function visionYoloScan(){
  /* 现实口径: 只用环上两路相机 —— ringF(环前,看前面 tray) + ringB(环后,看后面灰桌中间两方盘),
     800x450 16:9, 与 tray_yolo_3d_synth_actual.py --cams ringF,ringB 训练输入完全同源。
     位置固定已知: 检测结果按 3D 位置归到固定槽位, 不再依赖 class_id 区分 pan/tray。
     ⚠ 绝不能再改主画布 renderer 的 size/pixelRatio 来拍这 2 帧: 那会让用户看到的 3D 画面
     瞬间缩成 800x450 再恢复 → 屏幕闪烁. 这里改用独立的离屏 renderer (_YR). */
  window.__VISION_RUNNING=true;
  const t0=performance.now(), FW=800, FH=450;
  if(!window.__YR){
    const _yr=new THREE.WebGLRenderer({antialias:false, alpha:false, preserveDrawingBuffer:true});
    _yr.setPixelRatio(1);
    try{ _yr.setClearColor(renderer.getClearColor(new THREE.Color()), renderer.getClearAlpha()); }catch(e){}
    window.__YR=_yr; window.__YR_SIZE=[0,0];
  }
  const _YR=window.__YR, cvs=_YR.domElement;
  if(window.__YR_SIZE[0]!==FW || window.__YR_SIZE[1]!==FH){ _YR.setSize(FW,FH,false); window.__YR_SIZE=[FW,FH]; }
  const wasV=VIS_MARKS.visible, wasC=CORR.visible, wasW=WP_GRP.visible, wasY=YOLO_LAYER.visible;
  VIS_MARKS.visible=false; CORR.visible=false; WP_GRP.visible=false; YOLO_LAYER.visible=false;
  /* 红车上的光模块不参与检测: 离屏渲染两路相机帧时临时隐藏红车 */
  const _cartV=(typeof CART3!=='undefined'&&CART3&&CART3.group)?CART3.group.visible:null;
  if(_cartV!=null) CART3.group.visible=false;
  const frames=[];
  const camKeys=['ringF','ringB'];
  for(const key of camKeys){
    const c2=new THREE.PerspectiveCamera(50, FW/FH, 5, 30000);
    if(!camPresetPose(key,c2)) continue;
    c2.aspect=FW/FH; c2.updateProjectionMatrix(); c2.updateMatrixWorld(true);
    _YR.render(scene,c2);
    const f=(FH/2)/Math.tan(c2.fov*Math.PI/360);
    frames.push({side:key, img:cvs.toDataURL('image/jpeg',0.92),
      cam:{K:[f,0,FW/2,0,f,FH/2,0,0,1], mat:Array.from(c2.matrixWorld.elements),
           pos:[c2.position.x,c2.position.y,c2.position.z], fov:c2.fov, w:FW, h:FH}});
  }
  if(_cartV!=null) CART3.group.visible=_cartV;
  VIS_MARKS.visible=wasV; CORR.visible=wasC; WP_GRP.visible=wasW; YOLO_LAYER.visible=wasY;
  draw(true);
  const r=await fetch('/space/tray/scene/yolo_vision',{method:'POST',
    headers:{'content-type':'application/json'}, body:JSON.stringify({frames:frames})});
  const j=await r.json();
  if(!r.ok || !j.ok) throw new Error((j&&(j.err||j.detail))||('HTTP '+r.status));
  j.client_ms=Math.round(performance.now()-t0);
  VISION_RESULT=visionFromYolo(j);
  window.__VISION_LAST=VISION_RESULT;
  window.__VISION_LAST_RAW=j;
  try{ yoloPoll(); }catch(e){}
  ROUNDQ=null; ROUNDTASK=null; ROUNDIKS=null;
  window.__VISION_RUNNING=false;
  return j;
}
/* 调试入口: 只跑环前环后两路 YOLO 扫描+槽位映射, 不触发 plan/IK (VSCode/Console 可直接 await) */
try{ window.__VISION_SCAN=visionYoloScan; window.__VISION_FROM_YOLO=visionFromYolo; }catch(e){}
function runVision(){
  _MIRROR_HOLD=performance.now();
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  const _healed=healOverlaps();
  const _hmsg=_healed? (' · 已自动归位 '+_healed+' 个重叠件'):'';
  // 只读: 不动任何件 (resetItems 会把全流程 432 件的 unload 项摆到 tray 位上 → 桌面被"多出来"的模块盖住)
  setView('iso');
  const nums=panNumWraps(); nums.forEach(o=>o.wrap.scale.setScalar(0.001));
  TAGS.forEach(s=>{ if(s.userData.kind==='tray') s.visible=false; });
  /* 真实调用 YOLO: 先同步离屏渲 2 帧并 POST 推理, 光束扫描动画同时跑 */
  const _yoloP=visionYoloScan();
  const beam=mkBeam(); beam.visible=true;
  seqEl.style.display='block'; SEQON=true; layoutLeft();
  if(!seqList.dataset.bound){ seqList.dataset.bound='1';
    seqList.addEventListener('click', ev=>{
      const li=ev.target.closest('li[data-step]'); if(!li) return;
      showStepPath(li.dataset.side||'R', +li.dataset.step, li);
    });
  }
  seqSub.textContent='· 只读感知: 渲染近/远 2 帧 → YOLO 3D bbox 检测, 不动机械臂 · 输出位姿给摆盘用';
  seqList.innerHTML='<li data-vis="1">真实 YOLO 视觉引导: 渲染 2 帧顶视图像 → POST /space/tray/scene/yolo_vision → 3D bounding box …</li>';
  // 数据源用场景里真实的盘对象 (不依赖 TASK 载荷的键名)
  const pans=[]; Object.keys(PANBY_ID).forEach(k=>{ const g=PANBY_ID[k], p=g.position;
    if(p.y>-600 && p.y<1000 && Math.abs(p.z)<120 && Math.abs(g.rotation.z)<3.2) pans.push({k, g, p}); });
  pans.sort((a,b)=>(a.p.y-b.p.y)||(a.p.x-b.p.x));
  const _seen={};
  const _tcx2=(D.table&&D.table.pos_mm?D.table.pos_mm[0]:650);
  const trays=TRAYS.filter(t=>t.pos[2]<50 && t.pos[1]>-250 && t.pos[1]<1000 && Math.abs(t.pos[0]-_tcx2)<80)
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
    statEl.textContent='扫描 x='+Math.round(x)+'mm · 方盘 '+seen+'/'+pans.length+' · 料盘 '+VI_SHOWN.size+'/'+trays.length;
    draw(true);
    if(k<1){ requestAnimationFrame(frame); return; }
    beam.visible=false;
    _yoloP.then(function(yj){
      const VR=VISION_RESULT, st=VR.stats;
      const rows=[];
      rows.push('<li data-vis="1" class="sep">—— 真实 YOLO 检测 (2 帧顶视图像 → 3D bounding box) ——</li>');
      rows.push('<li data-vis="1">模型 <b>'+String(st.weights||'yolo_tray_mod3d_pose.pt')+'</b> · 帧 '
        +st.frames.map(function(f){return f.side+' '+f.n;}).join(' / ')+' → 检出 <b>'+st.nBox+'</b> 个 3D box (pan '
        +st.nPan+' / tray '+st.nTray+' / 未归槽 '+st.nUnmapped+') · conf 均值 '+st.conf.toFixed(3)+'</li>');
      rows.push('<li data-vis="1">耗时 模型 '+Math.round(st.ms||0)+' ms · 服务端 '+Math.round(st.server_ms||0)
        +' ms · 页面 '+Math.round(st.client_ms||0)+' ms · 算法 = 4 角点 PnP + 已知水平面约束 Z</li>');
      ['R','L'].forEach(function(sd){
        const list=VR.dets.filter(function(d){return d.side===sd;});
        rows.push('<li data-vis="1"><b>'+sd+' 侧</b> 检出 '+list.length+' 件 · 方盘可取 '+VR.src[sd].length
          +' 件 · 料盘已占 '+VR.occ[sd].busy+'/30</li>');
        list.slice(0,4).forEach(function(d){
          rows.push('<li data-vis="1">  · '+d.kind+' '+d.slot+' ('
            +d.xyz.map(function(v){return Math.round(v*10)/10;}).join(', ')+') yaw '+d.yaw.toFixed(1)+'° conf '+d.conf+'</li>');
        });
        if(list.length>4) rows.push('<li data-vis="1">  · … 其余 '+(list.length-4)+' 件 (window.__VISION_LAST)</li>');
      });
      seqList.innerHTML=rows.join('');
      statEl.textContent='YOLO: '+st.nBox+' 框 · 归槽 R'+VR.src.R.length+'/L'+VR.src.L.length+' → 规划中…';
      layoutLeft(); draw(true);
      planRound().then(function(rd){
        if(!rd){ statEl.textContent+=' | 规划失败(看服务是否在线)'; return; }
        const rq=roundQuery();
        rows.push('<li data-vis="1" class="sep">—— 本轮计划 (按 YOLO 检测位姿) ——</li>');
        rows.push('<li data-vis="1">步数 <b>R '+rd.steps.R+' 步 / L '+rd.steps.L+' 步</b> · 取件 '
          +rd.n_mod+' 件 · 空槽 R'+rq.t1.free+'/L'+rq.t2.free+'</li>');
        rows.push('<li data-vis="1">路径 合计 '+(rd.travel_mm/1000).toFixed(2)+' m · 预计播放 '
          +rd.t_s.toFixed(1)+' s (300mm/s + 每点 240ms 口径)</li>');
        rows.push('<li data-vis="1">定位来源 实测 '+rd.n_measured+' 件 / 盘中推算 '+rd.n_assumed+' 件</li>');
        rows.push('<li data-vis="1">规划服务 <b>/space/plan/task_plan</b> (task_plan) · 轨迹 '+(ROUNDTASK&&ROUNDTASK.plan_ms!=null?ROUNDTASK.plan_ms+' ms':'?')+' · IK '+((window.__PLAN_LAST&&window.__PLAN_LAST.ik_ms!=null)?window.__PLAN_LAST.ik_ms+' ms':'?')+'</li>');
        { const _pp=(ROUNDTASK&&ROUNDTASK.round&&ROUNDTASK.round.precision_policy)||null;
          if(_pp) rows.push('<li data-vis="1">精准放置层 <b>'+String(_pp.model||'SE3_xyzyaw')+'</b> · xy±'+_pp.gate_xy_mm+' z±'+_pp.gate_z_mm+' yaw±'+_pp.gate_yaw_deg+'° · '+_pp.rate_cap_xy_mm+'mm/拍 · 禁软斥力 · 硬 veto '+_pp.hard_veto_mm+'mm</li>'); }
        const T=ROUNDTASK||{}, ss=(T.sides||[]);
        rows.push('<li data-vis="1" class="sep">—— 每件动作 (起点 → 终点) ——</li>');
        let n=0;
        ss.forEach(function(sp){
          (sp.steps||[]).forEach(function(st){
            n++;
            const m=(st.mod&&st.mod.xyz)||[0,0,0], sl=(st.slot&&st.slot.xyz)||[0,0,0];
            const rc=(st.slot&&st.slot.rc)||[0,0];
            const tag = st.mod_measured ? ' ✓实测'
              : (st.mod_delta ? ' Δ'+st.mod_delta.map(function(v){return v.toFixed(1);}).join('/') : '');
            rows.push('<li data-vis="1" data-side="'+sp.side+'" data-step="'+st.i+'" data-from="'+m.join(',')
              +'" data-to="'+sl.join(',')+'">'+String(n).padStart(2,'0')+' '+sp.side+' · '
              +(st.pan_label||'D?')+' 槽'+((st.k||0)+1)+' ('+m.map(Math.round).join(',')+') → '
              +(st.tray_label||'T?')+' [r'+((rc[0]||0)+1)+'c'+((rc[1]||0)+1)+'] ('+sl.map(Math.round).join(',')+')'+tag+'</li>');
          });
        });
        seqList.innerHTML=rows.join('');
        statEl.textContent='✓ YOLO 引导 R'+rd.steps.R+'/L'+rd.steps.L+' ('+n+'件) · '+rd.t_s.toFixed(1)+'s → 点 ② 上料';
        layoutLeft(); draw(true);
        const _sp=(ROUNDTASK&&ROUNDTASK.round&&ROUNDTASK.round.steps_per_side)||{};
        if(ROUNDTASK && ROUNDIKS && ((_sp.R||0)+(_sp.L||0))>0){
          PLAN_RUN=ROUNDTASK; PLAN_RUN_IK=ROUNDIKS;
          const sp=(ROUNDTASK.round&&ROUNDTASK.round.steps_per_side)||{};
          statEl.textContent='✓ 视觉引导(YOLO) · 计划冻结 R'+(sp.R||0)+'/L'+(sp.L||0)+' ('+((ROUNDTASK.round&&ROUNDTASK.round.n_mod)||0)+'件) → 点 ② 上料';
          draw(true);
        } else if(!ROUNDTASK || !ROUNDIKS){ statEl.textContent+=' | 计划不可用 (服务端 plan/IK 缺失)'; }
        else { PLAN_RUN=null; PLAN_RUN_IK=null;
               statEl.textContent='YOLO: 方盘已空 · 0 件可取 → 先 ③ 换盘'; }
      }).catch(function(e2){ statEl.textContent='规划失败: '+e2.message; });
    }).catch(function(e){
      window.__VISION_RUNNING=false;
      const msg=(e&&e.message)||String(e);
      seqList.innerHTML='<li data-vis="1">❌ YOLO 推理失败: '+msg+'</li>';
      statEl.textContent='① 失败: YOLO — '+msg;
      layoutLeft();
    });
  }
  requestAnimationFrame(frame);
}
document.getElementById('bVis').onclick=()=>runVision();
{ const _bSm=document.getElementById('bSmolvla');
  if(_bSm) _bSm.onclick=async()=>{
    const st=document.getElementById('stat');
    const say=(t)=>{ if(st) st.textContent=t; };
    if(window.__SMOLVLA_IS_RUNNING && window.__SMOLVLA_IS_RUNNING()){
      if(window.__SMOLVLA_STOP) window.__SMOLVLA_STOP();
      _bSm.textContent='停止中…'; say('SmolVLA 停止中…');
      return;
    }
    if(_bSm.dataset.busy==='1') return;
    const oldTxt=_bSm.textContent;
    _bSm.dataset.busy='1'; _bSm.disabled=false;
    _bSm.textContent='⏹ 停止 SmolVLA';
    try{
      const r=await window.__SMOLVLA_LOOP_DRIVE('R',{});
      window.__SMOLVLA_LAST=r;
      if(r && r.ok){
        say('SmolVLA 已停止 · 右臂累计 '+(r.steps||0)+' 步 · TCP '+JSON.stringify(r.tcp_before)+' → '+JSON.stringify(r.tcp_after));
      } else {
        say('SmolVLA 未启动: '+((r&&r.reason)||''));
      }
    }catch(e){ say('SmolVLA 失败: '+String((e&&e.message)||e)); }
    finally{ _bSm.dataset.busy='0'; _bSm.disabled=false; _bSm.textContent=oldTxt; }
  };
}
{ const _bIn=document.getElementById('bIntact');
  if(_bIn) _bIn.onclick=async()=>{
    /* 停止任何仍在跑的 J1~J6 关节动作闭环; 本按钮只开关 Bishop 6Δ 影子渲染, 不驱动机械臂 */
    if(window.__INTACT_IS_RUNNING && window.__INTACT_IS_RUNNING() && window.__INTACT_STOP) window.__INTACT_STOP();
    if(typeof window.__BISHOP_VIZ_TOGGLE==='function'){
      const on=window.__BISHOP_VIZ_TOGGLE();
      _bIn.textContent=on?'🛩 Bishop 渲染: 开':'🛩 Bishop 渲染: 关';
      const st=document.getElementById('stat');
      if(st) st.textContent=on?'Bishop 6Δ 影子渲染 已开 (只读, 不驱动机械臂)':'Bishop 6Δ 影子渲染 已关';
      return;
    }
    const st=document.getElementById('stat'); if(st) st.textContent='Bishop 渲染初始化中…';
  };
}
/* ── ⑦ 上料翻面: 后灰桌绿色拉环方盘 → 翻转电机(0°→180°, 绿环翻到上表面) → 前黄桌 tray 空槽 ──
   分区 (左右手互不干扰): 右臂只进 -Y 半区 (源 G_tab0 / 翻转电机 flipS / 目标 R_tray1),
                            左臂只进 +Y 半区 (源 G_tab1 / 翻转电机 flipN / 目标 L_tray1).
   物理动作: 电机叉轴水平 z=200mm, 叉指沿 +X 指向黄色桌子; 两指在 ±Y 对称, 旋转轴 X 与两指中心线重合,
   光模块长轴沿 X 夹在两指间 (gap 24 vs 宽 22.58, 单边 0.71mm), 模块中心在旋转轴上;
   整叉绕 X 轴自转 180° 翻正反面, 模块中心 (clampX, y_axis, 200) 不甩动/不扫桌面. */
const FLIPLOAD={on:false, tok:0, lastErr:[], done:{R:0,L:0}, total:{R:0,L:0}, note:''};
function _flipUnit(id){ return FLIP_UNITS.find(u=>u.id===id)||null; }
function _easeIO(t){ t=Math.max(0,Math.min(1,t)); return t*t*(3-2*t); }
/* 梯形速度曲线: 起止速度为 0 (有惯性, 不瞬间起停), 匀速段峰值 1/(1-a)≈1.22~1.28; a=加速段占比 */
function _easeTrap(t,a){
  t=Math.max(0,Math.min(1,t)); a=(a==null?0.20:a); if(t<=0) return 0; if(t>=1) return 1;
  const v=1/(1-a);
  if(t<a) return 0.5*v*t*t/a;
  if(t<1-a) return 0.5*v*a + v*(t-a);
  const r=1-t; return 1 - 0.5*v*r*r/a;
}
function _flipClampWorld(u, thetaDeg){        // 夹持中心在旋转轴上 (与两叉中心线重合), 翻转不改变位置
  const cx=u.clampX||120, cy=Math.cos(u.yawRad), sy=Math.sin(u.yawRad);
  return [u.axis[0]+cx*cy, u.axis[1]+cx*sy, u.axis[2]];
}
function _flipClampRearWorld(u){             // 双面翻转电机后叉 (−X) 夹持中心
  const cx=u.clampX||120, cy=Math.cos(u.yawRad), sy=Math.sin(u.yawRad);
  return [u.axis[0]-cx*cy, u.axis[1]-cx*sy, u.axis[2]];
}
async function _flipAnim(gen, dur, fn){
  const t0=performance.now(); dur=window.__FAST_MOTION?1:Math.max(1,dur);
  _setMotionPR(true);
  try{
    for(;;){
      if(!((gen===FLIPLOAD.tok && FLIPLOAD.on) || (gen===REDLOAD.tok && REDLOAD.on))) throw {cancel:true};
      const k=Math.min(1,(performance.now()-t0)/dur);
      fn(_easeIO(k), k);
      await new Promise(r=>requestAnimationFrame(r));
      if(k>=1) break;
    }
  } finally { _setMotionPR(false); try{ draw(true); }catch(e){} }
}
/* 双臂起手同步闸: 左右各自做完服务端规划/动作序返回后, 在第一次 _armAnim 处汇合,
   两边都就绪的同一微任务同时释放 ⇒ 两个臂同一帧开始动, 不再右手先动、左手后补. */
function _armSyncStart(want){
  want=Math.max(1, want|0);
  const S={want:want, seen:{}, released:false, waiters:[], timer:null};
  S.arrive=function(side){
    if(S.released || S.seen[side]) return Promise.resolve();
    S.seen[side]=true;
    const p=new Promise(function(res){ S.waiters.push(res); });
    if(Object.keys(S.seen).length>=S.want) S.release();
    else if(!S.timer) S.timer=setTimeout(function(){ S.release(); }, 4000);
    return p;
  };
  S.release=function(){
    if(S.released) return; S.released=true;
    try{ if(S.timer) clearTimeout(S.timer); }catch(e){}
    const ws=S.waiters; S.waiters=[];
    ws.forEach(function(r){ try{ r(); }catch(e){} });
  };
  window.__ARM_SYNC=S;
  return S;
}
window.__armSyncStart=_armSyncStart;
async function _armAnim(gen,dur,fn,side){
  /* 每帧推进最多 33ms (即使页面卡顿掉帧也不让机械臂/模块一帧跳过一大段), 杜绝“瞬移” */
  let t0=performance.now(); const durMs=Math.max(1,dur);
  /* 用真实墙钟推进: 原先每帧最多计 33ms, 页面帧率低于 30fps 时会把回放时长成倍拉长
     (表现为"每步等待很久", 实际在等动画放完). 防瞬间移动改由调用方的逐帧关节硬限幅
     _ARM_MAX_DQ_FRAME 和 _flipArmTo 的尾段平滑保证, 不再靠拖慢时钟. */
  _setMotionPR(true);
  try{
    try{
      const _sy=window.__ARM_SYNC;
      if(side && _sy && !_sy.released){ await _sy.arrive(side); t0=performance.now(); }
    }catch(e){}
    for(;;){
      if(!((gen===FLIPLOAD.tok && FLIPLOAD.on) || (gen===REDLOAD.tok && REDLOAD.on))) throw {cancel:true};
      const now=performance.now();
      const k=Math.min(1, Math.max(0, (now-t0)/durMs));
      /* 梯形速度曲线: 起止速度都为 0 (真实加减速惯性), 不再用"混合缓动"直接带初速度起跳.
         最小化/后台时 rAF 会被节流, 用 timer 按时钟走 (不直接跳到终点), 恢复窗口时位置与时间一致. */
      fn(_easeTrap(k,0.20), k);
      await new Promise(r=>requestAnimationFrame(r));
      if(k>=1) break;
    }
  } finally { _setMotionPR(false); try{ draw(true); }catch(e){} }
}
/* 页面硬约束: 任何一帧机械臂关节变化都不得超过该上限 (≈6.9°/帧), 与刷新率/帧间隔无关;
   30fps 下 2.8rad/s×1.25 峰值 ≈0.116rad/帧, 该上限覆盖 969 UPH 播放速度且仍禁止瞬移. */
const _ARM_MAX_DQ_FRAME=0.09;
const _ARM_GUARD={clamped:0, bridged:0, home:0, lastClamp:0};
window.__ARM_GUARD=_ARM_GUARD;
let _SMOOTH_ARMS_TOK=0;
function _armQMaxDiff(a, b){
  let mx=0; for(let j=0;j<6;j++){ const d=Math.abs(a[j]-b[j]); if(d>mx) mx=d; }
  return mx;
}
async function _homeSafeQPath(a, extraZ){
  if(typeof tcpOf!=='function' || typeof _flipEvalIk!=='function' || typeof _flipClear!=='function') return null;
  try{
    const base=a.base||[0,0,0];
    const ct=tcpOf(a.q.slice(),base), ht=tcpOf(a.q0.slice(),base);
    const sz=Math.max(ct[2], ht[2], 420)+(extraZ||0);
    const wps=[[ct[0],ct[1],sz],[ht[0],ht[1],sz],[ht[0],ht[1],ht[2]]];
    let qs=[a.q.slice()], prev=a.q.slice(), curT=ct;
    for(const wp of wps){
      const dist=Math.hypot(wp[0]-curT[0],wp[1]-curT[1],wp[2]-curT[2]);
      const n=Math.max(2,Math.ceil(dist/18));
      for(let i=1;i<=n;i++){
        const t=i/n;
        const tp=[curT[0]+(wp[0]-curT[0])*t, curT[1]+(wp[1]-curT[1])*t, curT[2]+(wp[2]-curT[2])*t];
        const r=_flipEvalIk(a,tp,prev);
        if(!r || !isFinite(r.err) || r.err>2.5 || r.clr<PHYS.CLEAR_MIN) return null;
        qs.push(r.q); prev=r.q;
      }
      curT=wp;
    }
    return qs;
  }catch(e){ return null; }
}
async function _smoothArmsHome(fromMap){
  /* 回待机位也必须有惯性: 梯形速度 0→0 加减速, 不再直接 q=q0 瞬移, 也不匀速硬拖 */
  const arms=['R','L'].filter(k=>ARMS[k]);
  if(!arms.length) return;
  const tok=++_SMOOTH_ARMS_TOK;
  /* 优先: 碰撞安全归位路径 (竖直抬到安全高度 → 高处平移到待机位上方 → 垂直落下); 逐点 IK 且 minClr>=PHYS.CLEAR_MIN, 失败才退回关节插值 */
  try{
    let allSafe=true; const plans={};
    for(const kk of arms){
      const a=ARMS[kk];
      if(_armQMaxDiff(a.q,a.q0)<=0.004) continue;
      let qp=null;
      for(const dz of [0,80,160,240]){ qp=_homeSafeQPath(a,dz); if(qp) break; }
      if(!qp){ allSafe=false; break; }
      plans[kk]=qp;
    }
    if(allSafe && Object.keys(plans).length){
      for(const kk of Object.keys(plans)){
        const a=ARMS[kk], qs=plans[kk];
        /* 沿密化关节序列走: 限速 2.4rad/s, 单帧硬限幅(不瞬移) */
        let tPrev=performance.now();
        for(let i=1;i<qs.length;i++){
          if(tok!==_SMOOTH_ARMS_TOK) return;
          const tg=qs[i];
          for(;;){
            if(tok!==_SMOOTH_ARMS_TOK) return;
            const now=performance.now(), dt=Math.min(0.05,Math.max(0.004,(now-tPrev)/1000)); tPrev=now;
            let dm=0; for(let j=0;j<6;j++) dm=Math.max(dm,Math.abs(tg[j]-a.q[j]));
            const step=Math.min(1, Math.min(dt*2.4, _ARM_MAX_DQ_FRAME)/Math.max(dm,1e-9));
            const q=a.q.slice(); for(let j=0;j<6;j++) q[j]+=(tg[j]-a.q[j])*step;
            a.q=q; updateArm(a); try{ draw(); }catch(e){}
            if(step>=0.999) break;
            await new Promise(r=>requestAnimationFrame(r));
          }
        }
        if(tok!==_SMOOTH_ARMS_TOK) return;
        if(_armQMaxDiff(a.q,a.q0)<0.12){ a.q=a.q0.slice(); updateArm(a); }
      }
      try{ draw(true); }catch(e){}
      _ARM_GUARD.home++; return;
    }
  }catch(e){}
  const start={}, from={}; let mx=0;
  arms.forEach(k=>{ const a=ARMS[k]; start[k]=a.q.slice();
    from[k]=(fromMap&&fromMap[k])?fromMap[k].slice():a.q.slice();
    mx=Math.max(mx,_armQMaxDiff(a.q0, from[k]));
  });
  if(mx<=0.002){
    arms.forEach(k=>{ const a=ARMS[k]; a.q=a.q0.slice(); updateArm(a); });
    try{ draw(); }catch(e){}
    return;
  }
  const durMs=Math.max(350, Math.min(7000, mx/1.3*1000));
  const t0=performance.now(); let prevT=performance.now();
  for(;;){
    if(tok!==_SMOOTH_ARMS_TOK) return;
    const now=performance.now();
    const k=Math.min(1,(now-t0)/durMs);
    const e=_easeTrap(k,0.22);
    let left=0;
    for(const kk of arms){
      const a=ARMS[kk], tgt=a.q0;
      const tq=new Array(6); for(let j=0;j<6;j++) tq[j]=start[kk][j]+(tgt[j]-start[kk][j])*e;
      const dm=_armQMaxDiff(tq,a.q);
      if(dm>left) left=dm;
      if(dm>1e-9){
        const s=Math.min(1,_ARM_MAX_DQ_FRAME/dm);  // 仍保留逐帧硬限幅
        const q=a.q.slice();
        for(let j=0;j<6;j++) q[j]=a.q[j]+(tq[j]-a.q[j])*s;
        a.q=q; updateArm(a);
      }
    }
    try{ draw(); }catch(e){}
    if(k>=1 && left<=0.002) break;
    await new Promise(r=>requestAnimationFrame(r));
  }
  if(tok!==_SMOOTH_ARMS_TOK) return;
  for(const kk of arms){ const a=ARMS[kk]; if(_armQMaxDiff(a.q,a.q0)>1e-4) { a.q=a.q0.slice(); updateArm(a); } }
  try{ draw(); }catch(e){}
  _ARM_GUARD.home++;
}
async function _flipTheta(u, a, b, dur, gen){
  const tok=(gen==null?FLIPLOAD.tok:gen);
  /* 翻转速度提高 3 倍: 原 500ms → ~167ms (420ms → 140ms) */
  dur=Math.max(60, Math.round((dur==null?500:dur)/3));
  try{ (PHYS.log=PHYS.log||[]).push({tag:'flipTheta', side:(u&&u.side)||'', samples:2, len:0, planMs:0, minClr:0, frameMinClr:0, maxDq:0, frameMaxStep:0, maxErr:0, dur:Math.round(dur), planDur:Math.round(dur), dir:'flip'}); }catch(e){}
  await _flipAnim(tok, dur, (e,t)=>{
    const th=a+(b-a)*t;
    u.theta=th; u.fork.rotation.x=th*Math.PI/180;
    draw();
  });
  u.theta=b; u.fork.rotation.x=b*Math.PI/180; draw();
}
/* ── 物理自检 & 安全轨迹规划 (桌面碰撞/关节连续性) ─────────────────────────
   桌面按 z=0 平面工作台; 机械臂连杆用球/线段近似 (ARM_RAD 为各段半径),
   计算连杆下缘距台面 z=0 的最小余量 (mm)。规划点若 余量<4mm 或 单步关节
   跳变>0.4rad 直接拒绝 ⇒ 不会穿桌/不会瞬间跳位。轨迹结构: 同 xy 垂直升降,
   或 抬到安全高度 Z → 绕基座圆弧 (避免穿过机器人底座正上方奇异区) → 垂直下降。 */
const LIFT5=50.0;   // 每步光模块抬升 5cm (相对取/放点高度)
const PHYS={Z_FLIP:430, Z_RED:380, ARC_R:350, AVOID_R:300, DS:10,
            CLEAR_MIN:3.0, MAX_DQ:0.4, log:[]};
const _PHYS_BR=[58,58,58,58,30,30];
/* ════════ 刚体碰撞属性 (桌面上的每个物体是刚体): 桌子/料盘/方盘/光模块/翻转电机 ════════
   collider 形状: AABB(box) 或 带绕Z偏航的 OBB(obb)，全部带 {collision:true, rigid:true, label, tag}。
   规划时 _flipClear 对「机械臂连杆 + 竖直吸盘」做胶囊/端点 vs 刚体求最小余量；
   运行/暂停时 checkCollisions 实时检查当前姿态，穿模即报警/急停。 */
const RIGID={boxes:[], obbs:[], meta:[], static:[], mods:[], total:0, builtAt:0, rebuilt:0, err:null};
let _MOD_OBB_TMP=[];
function _rigidBox(label, tag, cx,cy,cz, sx,sy,sz){
  const c={kind:'box', label:label, tag:tag, cx:+cx, cy:+cy, cz:+cz,
    hx:Math.abs(sx)/2, hy:Math.abs(sy)/2, hz:Math.abs(sz)/2, collision:true, rigid:true};
  RIGID.boxes.push(c);
  RIGID.meta.push({label:label, tag:tag, shape:'box', center:[+cx.toFixed(1),+cy.toFixed(1),+cz.toFixed(1)],
    size:[+Math.abs(sx).toFixed(1),+Math.abs(sy).toFixed(1),+Math.abs(sz).toFixed(1)], collision:true});
  return c;
}
function _rigidObb(label, tag, cx,cy,cz, sx,sy,sz, th){
  const c={kind:'obb', label:label, tag:tag, cx:+cx, cy:+cy, cz:+cz,
    hx:Math.abs(sx)/2, hy:Math.abs(sy)/2, hz:Math.abs(sz)/2, th:+th,
    collision:true, rigid:true};
  RIGID.obbs.push(c);
  RIGID.meta.push({label:label, tag:tag, shape:'obb', yaw_deg:+(th*180/Math.PI).toFixed(1),
    center:[+cx.toFixed(1),+cy.toFixed(1),+cz.toFixed(1)],
    size:[+Math.abs(sx).toFixed(1),+Math.abs(sy).toFixed(1),+Math.abs(sz).toFixed(1)], collision:true});
  return c;
}
function _markRigid(g, label, tag){
  if(!g||!g.userData) return;
  g.userData.collision=true; g.userData.rigid=true; g.userData.collisionLabel=label||g.name||'rigid';
  g.userData.collisionTag=tag||'object';
}
function _onTableXY(x, y){
  try{
    const s=D.table.spec, pos=D.table.pos_mm||[650,250,-15], siz=D.table.size_mm||[s.Dd,s.L,s.T];
    const dlo=Math.min(siz[0],siz[1]), L=Math.max(siz[0],siz[1]);
    const pad=25;
    if(Math.abs(x-pos[0])<=dlo/2+pad && Math.abs(y-pos[1])<=L/2+pad) return true;
    const cpos=D.cart.pos_mm||[0,250];
    const backX=(D.table_gray&&D.table_gray.pos_mm)?D.table_gray.pos_mm[0]
                 :(cpos[0]-Math.min(D.cart.spec.L,D.cart.spec.W)/2-60-dlo/2);
    return (Math.abs(x-backX)<=dlo/2+pad && Math.abs(y-pos[1])<=L/2+pad);
  }catch(e){ return false; }
}
function _box3Meshes(g, skipFork){
  const bb=new THREE.Box3(); let has=false;
  try{
    g.updateMatrixWorld(true);
    g.traverse(function(o){
      if(!o.isMesh) return;
      if(skipFork){
        let p=o, skip=false;
        while(p && p!==g){ if(p.name==='forkRot' || p.name==='fork'){ skip=true; break; } p=p.parent; }
        if(skip) return;
      }
      bb.expandByObject(o); has=true;
    });
  }catch(e){ return null; }
  return (has && !bb.isEmpty()) ? bb : null;
}
function refreshRigidColliders(){
  RIGID.boxes.length=0; RIGID.obbs.length=0; RIGID.meta.length=0;
  try{
    const s=D.table.spec, pos=D.table.pos_mm||[650,250,-15], siz=D.table.size_mm||[s.Dd,s.L,s.T];
    const dlo=Math.min(siz[0],siz[1]), L=Math.max(siz[0],siz[1]), T=siz[2];
    const cpos=D.cart.pos_mm||[0,250];
    const backX=(D.table_gray&&D.table_gray.pos_mm)?D.table_gray.pos_mm[0]
                 :(cpos[0]-Math.min(D.cart.spec.L,D.cart.spec.W)/2-60-dlo/2);
    /* 桌子本体: 台面板 (厚 T，顶面 z=0) + 四条腿 (两桌) */
    _rigidBox('桌子·黄桌台面','table', pos[0],pos[1],pos[2], dlo,L,T);
    _rigidBox('桌子·灰桌台面','table', backX,pos[1],pos[2], dlo,L,T);
    if(TABLE){ _markRigid(TABLE.group,'桌子·黄桌','table'); }
    if(TABLE_GRAY){ _markRigid(TABLE_GRAY.group,'桌子·灰桌','table'); }
    const spLeg=s.leg, ins=s.inset, H=s.H, legH=H-T, topZ=pos[2]+T/2;
    [[pos[0],'黄桌'],[backX,'灰桌']].forEach(function(pair){
      const cx=pair[0], nm=pair[1];
      [[-1,-1],[1,-1],[-1,1],[1,1]].forEach(function(q){
        _rigidBox('桌子·'+nm+'腿','table',
          cx+q[0]*(dlo/2-ins-spLeg/2), pos[1]+q[1]*(L/2-ins-spLeg/2), topZ-T-legH/2,
          spLeg, spLeg, legH);
      });
    });
    /* 桌面填充平板 (小车两侧, 顶面 z=0) */
    ((D.gap_plates&&D.gap_plates.plates)||[]).forEach(function(p,i){
      _rigidBox('桌面平板·'+(p.side||('#'+(i+1))),'plate', p.center[0],p.center[1],p.center[2],
        p.size[0],p.size[1],p.size[2]);
    });
    /* 料盘 (开槽盘; 取组网格世界 AABB, 不含其他父级变换问题) */
    TRAYS.forEach(function(tr,i){
      const g=tr.group; if(!g||!g.visible) return;
      const p=g.getWorldPosition(new THREE.Vector3());
      if(!_onTableXY(p.x,p.y)) return;
      const bb=_box3Meshes(g,false); if(!bb) return;
      const c=bb.getCenter(new THREE.Vector3()), sz=bb.getSize(new THREE.Vector3());
      if(sz.x<1||sz.y<1||sz.z<0.5) return;
      _rigidBox('料盘·'+(g.userData.side||('#'+(i+1))),'tray', c.x,c.y,c.z, sz.x,sz.y,sz.z);
      _markRigid(g,'料盘·'+(g.userData.side||('#'+(i+1))),'tray');
    });
    /* 方盘: 不是实心块 —— 盘底 + 四壁 (各自 OBB, 带盘旋转角), 盘内空腔可让吸嘴伸入取件 */
    const psp=(D.pan&&D.pan.spec)||{};
    const pWall=psp.wall||5, pBase=psp.floor||10;
    PANS.forEach(function(pn,i){
      const g=pn.group; if(!g||!g.visible||!pn.pos||!pn.size) return;
      const p=pn.pos;
      if(!_onTableXY(p[0],p[1])) return;
      const Lp=pn.size[0], Wp=pn.size[1], Hp=pn.size[2], th=g.rotation.z||0;
      const cs=Math.cos(th), sn=Math.sin(th);
      const piece=function(lx,ly,lz,sx,sy,sz,lab){
        const cx=p[0]+lx*cs-ly*sn, cy=p[1]+lx*sn+ly*cs, cz=p[2]+lz;
        _rigidObb(lab,'pan',cx,cy,cz,sx,sy,sz,th);
      };
      piece(0,0,-Hp/2+pBase/2, Lp,Wp,pBase, '方盘·底');
      piece(0,(Wp-pWall)/2,0, Lp,pWall,Hp, '方盘·壁');
      piece(0,-(Wp-pWall)/2,0, Lp,pWall,Hp, '方盘·壁');
      piece((Lp-pWall)/2,0,0, pWall,Wp-2*pWall,Hp, '方盘·壁');
      piece(-(Lp-pWall)/2,0,0, pWall,Wp-2*pWall,Hp, '方盘·壁');
      _markRigid(g,'方盘','pan');
    });
    /* 翻转电机: 分两块精确碰撞体 (不含开口长叉, 也不把整机包成一个大 AABB):
       低座 (底板+电机本体+低底块, z 0..151) + 轴毂 (φ84×26, z az±42, 仅 x=axis±13)。
       之前整机 AABB 高到 z=242 且 x 跨到 −90..107, 把后叉 (−X) 夹持位误判成撞电机,
       导致后叉上方没法从上面放/取模块; 拆分后后叉上方 (x=−29,y=980,z=200) 是净空。 */
    FLIP_UNITS.forEach(function(u){
      const g=u.group; if(!g||!g.visible) return;
      const ax=u.axis[0], ay=u.axis[1], az=u.axis[2];
      _rigidBox('翻转电机·'+u.id+'·低座','flipmotor',ax-82.5,ay,75.5,197,120,151);
      _rigidBox('翻转电机·'+u.id+'·轴毂','flipmotor',ax,ay,az,26,84,84);
      _markRigid(g,'翻转电机·'+u.id,'flipmotor');
    });
    /* Marvin Pro 机器人本体 (世界落位 [80,250,-750]): 中央立柱 / 颈 / 头。
       必须进刚体碰撞表, 否则左臂 J1 大回环会从躯干/头里穿过去 (用户现象: 绕大圈穿过身体)。
       仅放台面以上的真实实体; 立柱顶 z=540, 头 z=620..820, 与臂工作高度重叠。 */
    _rigidBox('机器人·中央立柱','robot',80,250,45,150,200,990);
    _rigidBox('机器人·颈','robot',80,250,580,90,90,80);
    _rigidBox('机器人·头部','robot',80,250,720,180,300,200);
    /* 光模块: 标记 collision 属性; 桌面上的模块缓存为动态 OBB (每次 refresh 更新位置, 已搬运的跳过) */
    RIGID.mods=[];
    const mh0=(D.module&&D.module.H)||10, ml0=(D.module&&D.module.L)||149.7, mw0=(D.module&&D.module.W)||22.58;
    MODALL.forEach(function(g){
      if(!g||g.userData===undefined) return;
      g.userData.collision=true; g.userData.rigid=true;
      if(g.visible===false) return;
      if(CARRY.has(g)) return;   // 已被吸盘吸起/搬运中的件不写进静态 OBB 缓存 (否则松手后残留幻影位置)
      const p=wpos(g);
      if(!_onTableXY(p[0],p[1])) return;
      g.updateMatrixWorld(true);
      const e=g.matrixWorld.elements;
      RIGID.mods.push({kind:'obb', label:'光模块', tag:'module', cx:p[0], cy:p[1], cz:p[2],
        hx:ml0/2, hy:mw0/2, hz:mh0/2, th:Math.atan2(e[1],e[0]), g:g, collision:true, rigid:true});
    });
    RIGID.static=RIGID.boxes.concat(RIGID.obbs);
    RIGID.total=RIGID.static.length+RIGID.mods.length;
    RIGID.builtAt=performance.now(); RIGID.rebuilt++;
    RIGID.err=null;
  }catch(e){ RIGID.err=String((e&&e.message)||e); }
  return RIGID.total;
}
function _rigidCollidersSnapshot(){
  /* 静态刚体 + 缓存的桌面光模块 OBB (已搬运/在吸盘上的排除) */
  if(window.__NO_RIGID) return [];
  const out=(RIGID.static||[]).slice();
  const mods=RIGID.mods||[];
  if(!mods.length) return out;
  for(const m of mods){ if(!CARRY.has(m.g)) out.push(m); }
  return out;
}
function _ptColClear(px,py,pz,c){
  let lx=px-c.cx, ly=py-c.cy, lz=pz-c.cz;
  if(c.kind==='obb'){
    const cs=Math.cos(c.th), sn=Math.sin(c.th);
    const rx=lx*cs+ly*sn, ry=-lx*sn+ly*cs; lx=rx; ly=ry;
  }
  const dx=Math.abs(lx)-c.hx, dy=Math.abs(ly)-c.hy, dz=Math.abs(lz)-c.hz;
  if(dx>0||dy>0||dz>0) return Math.hypot(Math.max(dx,0),Math.max(dy,0),Math.max(dz,0));
  return -Math.min(c.hx-Math.abs(lx), c.hy-Math.abs(ly), c.hz-Math.abs(lz));
}
function _segColClear(A,B,c,ns){
  ns=ns||3; let m=1e9;
  for(let i=0;i<=ns;i++){
    const t=i/ns;
    const v=_ptColClear(A.x+(B.x-A.x)*t, A.y+(B.y-A.y)*t, A.z+(B.z-A.z)*t, c);
    if(v<m) m=v;
  }
  return m;
}
function _flipClear(arm,q){
  const pts=armPoints(q,arm.base||[0,0,0]);
  let m=1e9, hits=[];
  /* 台面 z=0 平面兜底 (机器人区域外也不许低于台面) */
  for(let i=1;i<=6&&i<pts.length;i++){
    const c=pts[i].z-_PHYS_BR[i-1]; if(c<m) m=c;
  }
  for(let i=2;i<=6&&i+1<pts.length;i++){
    const r=ARM_RAD[i], A=pts[i], B=pts[i+1];
    for(const t of [0,0.5,1]){
      const z=A.z+(B.z-A.z)*t, c=z-r; if(c<m) m=c;
    }
  }
  /* 机械臂外接盒粗筛刚体 collider */
  let bx0=1e9,bx1=-1e9,by0=1e9,by1=-1e9,bz0=1e9,bz1=-1e9;
  for(const p of pts){
    if(p.x<bx0)bx0=p.x; if(p.x>bx1)bx1=p.x;
    if(p.y<by0)by0=p.y; if(p.y>by1)by1=p.y;
    if(p.z<bz0)bz0=p.z; if(p.z>bz1)bz1=p.z;
  }
  const pad=90;
  const all=_rigidCollidersSnapshot();
  const cols=[];
  for(const c of all){
    const ext=c.hx+c.hy; // 保守方盒半径
    if(c.cx+ext<bx0-pad||c.cx-ext>bx1+pad||c.cy+ext<by0-pad||c.cy-ext>by1+pad||c.cz+c.hz<bz0-pad||c.cz-c.hz>bz1+pad) continue;
    cols.push(c);
  }
  /* 连杆胶囊 (半径 ARM_RAD[i]) vs 刚体 (逐段外接盒粗筛) */
  for(let i=1;i<=7&&i+1<pts.length;i++){
    const r=ARM_RAD[i], A=pts[i], B=pts[i+1];
    const segLen=Math.hypot(B.x-A.x,B.y-A.y,B.z-A.z);
    const ns=Math.max(2,Math.min(6,Math.ceil(segLen/55)));
    const sx0=Math.min(A.x,B.x)-r, sx1=Math.max(A.x,B.x)+r;
    const sy0=Math.min(A.y,B.y)-r, sy1=Math.max(A.y,B.y)+r;
    const sz0=Math.min(A.z,B.z)-r, sz1=Math.max(A.z,B.z)+r;
    for(const c of cols){
      const ce=c.hx+c.hy;
      if(c.cx+ce<sx0||c.cx-ce>sx1||c.cy+ce<sy0||c.cy-ce>sy1||c.cz+c.hz<sz0||c.cz-c.hz>sz1) continue;
      const cc=_segColClear(A,B,c,ns)-r;
      if(cc<m) m=cc;
      if(cc < -0.5 && hits.length<24){
        hits.push({label:c.label, tag:c.tag, part:'连杆'+(i+1), depth:+(-cc).toFixed(1),
          at:[+A.x.toFixed(0),+A.y.toFixed(0),+A.z.toFixed(0)]});
      }
    }
  }
  /* 竖直吸盘末端: 吸嘴端面点不允许穿入刚体/台面; 本体只判穿透 (<-0.5mm) */
  const tcp=pts[pts.length-1];
  const mouth=Math.abs(arm.mouth||(arm.ee4?95.6:81.6));
  const tip=[tcp.x,tcp.y,tcp.z-mouth];
  if(tip[2] < -0.5){
    const d=-tip[2];
    if(-d<m) m=-d;
    hits.push({label:'台面·z=0 平面', tag:'table', part:'吸嘴端面', depth:+d.toFixed(1),
      at:[+tip[0].toFixed(0),+tip[1].toFixed(0),+tip[2].toFixed(0)]});
  }
  /* 薄片夹爪的中心线落在模块正中间 (两片刀片在 y±12.29 夹两侧), 中心点不是实体;
     所以薄片模式不做中心「吸嘴端面」点 vs 刚体碰撞检查 (只保留上面 z<-0.5 台面兜底 + 本体柱检查) */
  const _thinTip=!!(arm._tool && arm._tool.type==='thin');
  const tx0=tcp.x-2, tx1=tcp.x+2, ty0=tcp.y-2, ty1=tcp.y+2;
  const tz0=Math.min(tip[2],tcp.z)-2, tz1=Math.max(tip[2],tcp.z)+2;
  if(!_thinTip) for(const c of cols){
    const ce=c.hx+c.hy;
    if(c.cx+ce<tx0||c.cx-ce>tx1||c.cy+ce<ty0||c.cy-ce>ty1||c.cz+c.hz<tz0||c.cz-c.hz>tz1) continue;
    const cc=_ptColClear(tip[0],tip[1],tip[2],c);
    if(cc < -0.5){
      const d=-cc; if(-d<m) m=-d;
      hits.push({label:c.label, tag:c.tag, part:'吸嘴端面', depth:+d.toFixed(1),
        at:[+tip[0].toFixed(0),+tip[1].toFixed(0),+tip[2].toFixed(0)]});
    }
  }
  /* 薄片夹爪: 末端是两片 1mm 竖直薄片(插 2mm 槽缝夹模块两侧), 不是中间实心吸盘柱;
     碰撞体只按上方本体 (TCP 下方 24~32mm) 的小半径柱判, 薄片本身不按实心柱判 (否则必与模块/盘壁误冲突) */
  const _thinEE=!!(arm._tool && arm._tool.type==='thin');
  const bodyA={x:tcp.x, y:tcp.y, z:(_thinEE ? tcp.z-32 : tip[2]+20)};
  const bodyB={x:tcp.x, y:tcp.y, z:tcp.z};
  const bodyR=_thinEE?6:(arm.ee4?20:18);
  for(const c of cols){
    const ce=c.hx+c.hy;
    if(c.cx+ce<tcp.x-bodyR||c.cx-ce>tcp.x+bodyR||c.cy+ce<tcp.y-bodyR||c.cy-ce>tcp.y+bodyR||
       c.cz+c.hz<bodyA.z-bodyR||c.cz-c.hz>bodyB.z+bodyR) continue;
    const cc=_segColClear(bodyA,bodyB,c,3)-bodyR;
    if(cc < -0.5){
      if(cc<m) m=cc;
      if(hits.length<32) hits.push({label:c.label, tag:c.tag, part:'吸盘本体', depth:+(-cc).toFixed(1),
        at:[+tcp.x.toFixed(0),+tcp.y.toFixed(0),+tcp.z.toFixed(0)]});
    }
  }
  return {min:m, hits:hits};
}
/* 带关节权重的最小范数 IK: 位置只 3 自由度, 6 轴冗余; 标准 CCD 会让腕部 J4/J5/J6 先抢动作
   而在路径中途猛转 170° 再转回来 (净转角≈0 但过程像“突然大角度旋转”)。这里给腕部更大权重
   (权重越大越不愿动), 让 J1/J2/J3 承担搬运, 腕部只做必要的小角度补偿。 */
const _FLIP_JW=[1.0, 1.0, 1.0, 3.0, 5.0, 3.0];
/* 单次搬运每个关节允许的最大累计转角 (rad): J1 基座为前后搬运允许较大 (≈165°),
   J4/J5/J6 腕部限制更严, 禁止中途甩腕 150°~180° 再转回来. */
const _FLIP_TRAVEL_MAX=[4.4, 2.6, 2.6, 2.0, 2.0, 1.5];  // rad: J1 252° (基座可越对侧分支)/J2,J3 149°/J4,J5 115°/J6 86°
const _FLIP_JSPEED_MAX=(IS_M900 ? 3.1 : 2.0);   // rad/s: 原页 2.0(≈115°/s); marvin_900 提到 3.1(≈178°/s), 让平移段实测速度≈1.5 m/s (上限仍 1.7m/s)
function _flipIkWeighted(q0, target, iters, tol){
  const q=q0.slice(), T=target, eps=1e-3, lam=60.0;
  const inv3=function(A){
    const a=A[0][0],b=A[0][1],c=A[0][2],d=A[1][0],e=A[1][1],f=A[1][2],g=A[2][0],h=A[2][1],i=A[2][2];
    const det=a*(e*i-f*h)-b*(d*i-f*g)+c*(d*h-e*g);
    if(Math.abs(det)<1e-12) return null;
    return [[(e*i-f*h)/det,(c*h-b*i)/det,(b*f-c*e)/det],
            [(f*g-d*i)/det,(a*i-c*g)/det,(c*d-a*f)/det],
            [(d*h-e*g)/det,(b*g-a*h)/det,(a*e-b*d)/det]];
  };
  let best=q.slice(), bestE=1e9;
  for(let it=0; it<(iters||50); it++){
    const M0=urdfFK(q), t0=M0['tool1'].t;
    const p0=[t0[0]*1000,t0[1]*1000,t0[2]*1000];
    const e=[T[0]-p0[0],T[1]-p0[1],T[2]-p0[2]];
    const eN=Math.hypot(e[0],e[1],e[2]);
    if(eN<bestE){ bestE=eN; best=q.slice(); }
    if(eN<(tol==null?0.25:tol)) break;
    const J=[];
    for(let j=0;j<6;j++){
      const qp=q.slice(); qp[j]+=eps;
      const t1=urdfFK(qp)['tool1'].t;
      J.push([(t1[0]*1000-p0[0])/eps,(t1[1]*1000-p0[1])/eps,(t1[2]*1000-p0[2])/eps]);
    }
    const A=[[0,0,0],[0,0,0],[0,0,0]];
    for(let j=0;j<6;j++){
      const wi=1.0/_FLIP_JW[j], c=J[j];
      for(let r=0;r<3;r++) for(let c0=0;c0<3;c0++) A[r][c0]+=wi*c[r]*c[c0];
    }
    A[0][0]+=lam; A[1][1]+=lam; A[2][2]+=lam;
    const inv=inv3(A); if(!inv) break;
    const y=[inv[0][0]*e[0]+inv[0][1]*e[1]+inv[0][2]*e[2],
             inv[1][0]*e[0]+inv[1][1]*e[1]+inv[1][2]*e[2],
             inv[2][0]*e[0]+inv[2][1]*e[1]+inv[2][2]*e[2]];
    const dq=[]; let mx=0;
    for(let j=0;j<6;j++){
      const c=J[j], wi=1.0/_FLIP_JW[j];
      const d=wi*(c[0]*y[0]+c[1]*y[1]+c[2]*y[2]);
      dq.push(d); mx=Math.max(mx,Math.abs(d));
    }
    if(mx<1e-7) break;
    const sc=mx>0.06?0.06/mx:1;
    for(let j=0;j<6;j++) q[j]=Math.max(-3.25,Math.min(3.25,q[j]+dq[j]*sc));
  }
  const Mf=urdfFK(q)['tool1'].t, tf=[Mf[0]*1000,Mf[1]*1000,Mf[2]*1000];
  const ef=Math.hypot(tf[0]-T[0],tf[1]-T[1],tf[2]-T[2]);
  if(ef<bestE) return q;
  return best;
}
function _flipEvalIk(arm,target,s){
  const base=arm.base||[0,0,0];
  const loc=[target[0]-base[0],target[1]-base[1],target[2]-base[2]];
  let q=_flipIkWeighted(s.slice(),loc,50,0.25);
  let t=tcpOf(q,base), e=Math.hypot(t[0]-target[0],t[1]-target[1],t[2]-target[2]);
  if(e>1.2){
    q=ikSolve(q,loc,180,0.08); t=tcpOf(q,base);
    e=Math.hypot(t[0]-target[0],t[1]-target[1],t[2]-target[2]);
  }
  return {q:q, err:e, clr:_flipClear(arm,q).min};
}
function _flipSolveAt(arm,target,qprev,opts){
  opts=opts||{};
  const maxdq=(opts.maxdq==null)?PHYS.MAX_DQ:opts.maxdq;
  const keep=(opts.keepClear==null)?PHYS.CLEAR_MIN:opts.keepClear;
  const evalq=(seed)=>{
    const r=_flipEvalIk(arm,target,seed);
    let dq=0; for(let j=0;j<6;j++) dq=Math.max(dq,Math.abs(r.q[j]-qprev[j]));
    r.dq=dq; return r;
  };
  let r=evalq(qprev);
  const pref=(opts.prefClr==null)?60:opts.prefClr;
  if(r.err<1.2 && r.clr>=keep && r.dq<=maxdq && r.clr>=pref) return r;
  const base=arm.base||[0,0,0];
  const yaw=Math.atan2(target[1]-base[1],target[0]-base[0]);
  const yawC=Math.max(-3.25,Math.min(3.25,yaw));
  const seeds=[];
  let s=qprev.slice(); s[0]=yawC; seeds.push(s);
  s=(arm.q0||qprev).slice(); s[0]=yawC; seeds.push(s);
  seeds.push((arm.q0||qprev).slice());
  for(const j of [1,2,3,4,5]) for(const off of [0.5,-0.5]){
    const u=qprev.slice(); u[0]=yawC;
    u[j]=Math.max(-3,Math.min(3,u[j]+off)); seeds.push(u);
  }
  let best=null, bestScore=-1e9;
  const consider=(x)=>{
    if(x.err<1.2 && x.clr>=keep && x.dq<=maxdq){
      const sc=Math.min(x.clr,200)-250*(x.dq/Math.max(maxdq,1e-6));
      if(sc>bestScore){ bestScore=sc; best=x; }
    }
  };
  consider(r);
  for(const sd of seeds) consider(evalq(sd));
  return best||r;
}
/* 机器人本体避障矩形 (世界坐标, 中央立柱+前伸头 + 连杆半径余量): 规划路径穿过它时必须绕行,
   不能只看距臂基座的 AVOID_R 圆 (否则弧线会从立柱/头里穿过去). */
const _ROBOT_AVOID={x0:-85,x1:245,y0:45,y1:455};
function _segRectHit(ax,ay,bx,by,r){
  const dx=bx-ax, dy=by-ay; let t0=0, t1=1;
  const tests=[[-dx,ax-r.x0],[dx,r.x1-ax],[-dy,ay-r.y0],[dy,r.y1-ay]];
  for(const [p,q] of tests){
    if(Math.abs(p)<1e-9){ if(q<0) return false; }
    else { const t=q/p;
      if(p<0){ if(t>t1) return false; if(t>t0) t0=t; }
      else { if(t<t0) return false; if(t<t1) t1=t; }
    }
  }
  return true;
}
function _flipRoutePoints(arm,A,B,Z,dir,Rreq){
  const base=arm.base||[0,0,0];
  const ax=A[0]-base[0], ay=A[1]-base[1], bx=B[0]-base[0], by=B[1]-base[1];
  const vx=bx-ax, vy=by-ay, L2=vx*vx+vy*vy;
  let t=L2>1?(-(ax*vx+ay*vy))/L2:0; t=Math.max(0,Math.min(1,t));
  const dmin=Math.hypot(ax+vx*t, ay+vy*t);
  const hitBody=_segRectHit(A[0],A[1],B[0],B[1],_ROBOT_AVOID);
  if(dmin>=PHYS.AVOID_R && !hitBody) return [[B[0],B[1],Z]];
  const a0=Math.atan2(ay,ax), a1=Math.atan2(by,bx);
  let d=a1-a0;
  if(dir==='cw'){ while(d>0) d-=2*Math.PI; }
  else { while(d<0) d+=2*Math.PI; }
  const R=(Rreq!=null?Rreq:PHYS.ARC_R), out=[];
  const r0=Math.hypot(ax,ay);
  if(r0<R-1) out.push([base[0]+R*Math.cos(a0), base[1]+R*Math.sin(a0), Z]);
  const n=Math.max(1,Math.ceil(Math.abs(d)/(Math.PI/18)));
  for(let i=1;i<=n;i++){
    const a=a0+d*i/n;
    out.push([base[0]+R*Math.cos(a), base[1]+R*Math.sin(a), Z]);
  }
  out.push([B[0],B[1],Z]);
  return out;
}
function _flipDensePositions(start,pts,DS){
  const out=[]; let cur=start.slice();
  for(const pt of pts){
    const d=Math.hypot(pt[0]-cur[0],pt[1]-cur[1],pt[2]-cur[2]);
    if(d<1e-3){ cur=pt.slice(); continue; }
    const N=Math.max(1,Math.ceil(d/DS));
    for(let i=1;i<=N;i++){
      const t=i/N;
      out.push([cur[0]+(pt[0]-cur[0])*t, cur[1]+(pt[1]-cur[1])*t, cur[2]+(pt[2]-cur[2])*t]);
    }
    cur=pt.slice();
  }
  return out;
}
function _flipPlanFromQ(arm,qInit,positions,opts){
  opts=opts||{};
  const base=arm.base||[0,0,0];
  let q=qInit.slice();
  const qs=[q.slice()];
  const keep=(opts.keepClear==null)?PHYS.CLEAR_MIN:opts.keepClear;
  const maxdq=(opts.maxdq==null)?PHYS.MAX_DQ:opts.maxdq;
  let len=0,maxDq=0,minClr=_flipClear(arm,q).min,maxErr=0,n=0;
  let prev=null;
  for(const p of positions){
    if(prev) len+=Math.hypot(p[0]-prev[0],p[1]-prev[1],p[2]-prev[2]);
    prev=p;
    const r=_flipSolveAt(arm,p,q,{maxdq:maxdq,keepClear:keep});
    if(r.err>1.2 || r.clr<keep || r.dq>maxdq){
      return {ok:false, err:r.err, clr:r.clr, dq:r.dq, at:p, n:n, tag:opts.tag};
    }
    q=r.q; qs.push(q.slice());
    maxDq=Math.max(maxDq,r.dq); minClr=Math.min(minClr,r.clr); maxErr=Math.max(maxErr,r.err); n++;
  }
  return {ok:true,qs:qs,len:len,maxDq:maxDq,minClr:minClr,maxErr:maxErr,n:n,end:positions.length?positions[positions.length-1]:null};
}
function _flipTargetCandidates(arm,target,opts){
  opts=opts||{};
  const base=arm.base||[0,0,0];
  const keep=(opts.keepClear==null)?PHYS.CLEAR_MIN:opts.keepClear;
  const yaw=Math.atan2(target[1]-base[1],target[0]-base[0]);
  const yawC=Math.max(-3.25,Math.min(3.25,yaw));
  const seeds=[];
  seeds.push(arm.q.slice());
  seeds.push(arm.q0.slice());
  let s=arm.q.slice(); s[0]=yawC; seeds.push(s);
  s=arm.q0.slice(); s[0]=yawC; seeds.push(s);
  for(const off of [0.5,-0.5,1.0,-1.0]){
    for(const j of [1,2,3,4,5]){
      const u=arm.q0.slice(); u[0]=yawC;
      u[j]=Math.max(-3,Math.min(3,u[j]+off)); seeds.push(u);
    }
  }
  /* 肘/腕组合偏移: 远侧/低位目标常需同时改肩(2)+肘(3), 单关节抖动不够 */
  for(const o2 of [-1.5,-1.0,-0.5,0.5,1.0,1.5]){
    for(const o3 of [-1.5,-1.0,-0.5,0.5,1.0,1.5]){
      const u=arm.q0.slice(); u[0]=yawC;
      u[2]=Math.max(-3,Math.min(3,u[2]+o2));
      u[3]=Math.max(-3,Math.min(3,u[3]+o3));
      seeds.push(u);
    }
  }
  const out=[], seen=new Set();
  let minErr=1e9, maxClr=-1e9, nErr=0, nClr=0, best=null;
  for(const sd of seeds){
    const r=_flipEvalIk(arm,target,sd);
    if(r.err<minErr) minErr=r.err;
    if(r.clr>maxClr) maxClr=r.clr;
    if(r.err>1.2) nErr++;
    if(r.clr<keep) nClr++;
    if(r.err<=1.2 && r.clr>=keep && (!best || r.err<best.err)) best={err:r.err,clr:r.clr};
    if(r.err>1.2 || r.clr<keep) continue;
    let dq=0; for(let j=0;j<6;j++) dq=Math.max(dq,Math.abs(r.q[j]-arm.q[j]));
    const key=r.q.map(v=>Math.round(v*100)).join(',');
    if(seen.has(key)) continue; seen.add(key);
    out.push({q:r.q, err:r.err, clr:r.clr, dq:dq});
  }
  window.__CAND_DIAG={target:target.slice(), keep:keep, nSeeds:seeds.length,
    minErr:+Number(minErr===1e9?99:minErr).toFixed(2),
    maxClr:+Number(maxClr===-1e9?-99:maxClr).toFixed(2),
    nErr:nErr, nClr:nClr, nOk:out.length};
  out.sort((a,b)=> (Math.min(b.clr,220)-200*(b.dq/3.0)) - (Math.min(a.clr,220)-200*(a.dq/3.0)));
  return out;
}
function _flipJointTravel(qs){
  const tot=[0,0,0,0,0,0];
  for(let i=1;i<qs.length;i++) for(let j=0;j<6;j++) tot[j]+=Math.abs(qs[i][j]-qs[i-1][j]);
  return tot;
}
function _flipTravelOk(qs){
  const tot=_flipJointTravel(qs);
  for(let j=0;j<6;j++) if(tot[j]>_FLIP_TRAVEL_MAX[j]+1e-6)
    return {ok:false, j:j, deg:+(tot[j]*180/Math.PI).toFixed(1), maxDeg:+(_FLIP_TRAVEL_MAX[j]*180/Math.PI).toFixed(1)};
  return {ok:true, tot:tot};
}
function _flipPlanPath(arm,pts,opts){
  opts=opts||{};
  const base=arm.base||[0,0,0];
  let q=arm.q.slice();
  const qs=[q.slice()];
  const t0=tcpOf(q,base);
  let cur=[t0[0],t0[1],t0[2]];
  const keep=(opts.keepClear==null)?PHYS.CLEAR_MIN:opts.keepClear;
  const maxdq=(opts.maxdq==null)?PHYS.MAX_DQ:opts.maxdq;
  let len=0, maxDq=0, minClr=_flipClear(arm,q).min, maxErr=0, n=0;
  const DS=opts.ds||PHYS.DS;
  for(const pt of pts){
    const d=Math.hypot(pt[0]-cur[0],pt[1]-cur[1],pt[2]-cur[2]);
    if(d<1e-3) continue;
    const N=Math.max(1,Math.ceil(d/DS));
    for(let i=1;i<=N;i++){
      const t=i/N;
      const p=[cur[0]+(pt[0]-cur[0])*t, cur[1]+(pt[1]-cur[1])*t, cur[2]+(pt[2]-cur[2])*t];
      const r=_flipSolveAt(arm,p,q,{maxdq:maxdq, keepClear:keep});
      if(r.err>1.2 || r.clr<keep || r.dq>maxdq){
        return {ok:false, err:r.err, clr:r.clr, dq:r.dq, at:p, n:n, tag:opts.tag};
      }
      q=r.q; qs.push(q.slice());
      maxDq=Math.max(maxDq,r.dq);
      minClr=Math.min(minClr,r.clr);
      maxErr=Math.max(maxErr,r.err);
      len+=d/N; n++;
    }
    cur=[pt[0],pt[1],pt[2]];
  }
  const et=tcpOf(q,base);
  const endErr=Math.hypot(et[0]-cur[0], et[1]-cur[1], et[2]-cur[2]);
  maxErr=Math.max(maxErr,endErr);
  if(endErr>1.2) return {ok:false, err:endErr, clr:minClr, dq:maxDq, at:cur, n:n, tag:opts.tag};
  return {ok:true, qs:qs, len:len, maxDq:maxDq, minClr:minClr, maxErr:maxErr, n:n, end:cur};
}
/* 关节路径再采样: 相邻样本关节变化 ≤ 0.035rad, 防止某一轴在一帧内猛转一大角度;
   采样点同步做桌面余量检查, 插值后碰撞则整条路径拒绝. */
function _flipSmoothPlan(arm,plan,opts){
  opts=opts||{};
  const keep=(opts.keepClear==null)?PHYS.CLEAR_MIN:opts.keepClear;
  const STEP=0.035;
  const qs=plan.qs;
  if(!qs||qs.length<2) return {ok:false, reason:'empty'};
  const out=[qs[0].slice()];
  let minClr=_flipClear(arm,qs[0]).min, maxDq=0, maxErr=plan.maxErr||0;
  for(let i=1;i<qs.length;i++){
    const a=qs[i-1], b=qs[i];
    let d=0; for(let j=0;j<6;j++) d=Math.max(d,Math.abs(b[j]-a[j]));
    const n=Math.max(1,Math.ceil(d/STEP));
    const c0=_flipClear(arm,b).min;
    if(c0<keep) return {ok:false, reason:'smooth-clr', clr:c0, at:i};
    for(let k=1;k<=n;k++){
      const t=k/n; const q=new Array(6);
      for(let j=0;j<6;j++) q[j]=a[j]+(b[j]-a[j])*t;
      const c=_flipClear(arm,q).min;
      if(c<keep) return {ok:false, reason:'smooth-clr', clr:c, at:i};
      if(c<minClr) minClr=c;
      if(k>1) maxDq=Math.max(maxDq, d/n);
      out.push(q);
    }
    maxDq=Math.max(maxDq, d/n);
  }
  return {ok:true, qs:out, len:plan.len, maxDq:maxDq, minClr:minClr,
          maxErr:maxErr, n:out.length-1, end:plan.end, _smooth:true, _dqEnd:plan._dqEnd};
}
/* 垂直升降: 沿同一 xy 从 zA 到 zB, 局部 IK 连续跟踪 (不换臂分支). */
function _flipVerticalPath(arm,qStart,xy,zA,zB,opts){
  opts=opts||{};
  const base=arm.base||[0,0,0];
  const keep=(opts.keepClear==null)?PHYS.CLEAR_MIN:opts.keepClear;
  const maxdq=(opts.maxdq==null)?0.25:opts.maxdq;
  let q=qStart.slice();
  const qs=[q.slice()];
  let minClr=_flipClear(arm,q).min, maxErr=0, maxDq=0;
  const dz=(opts.dz==null)?2:opts.dz;
  const n=Math.max(1,Math.ceil(Math.abs(zB-zA)/dz));
  for(let i=1;i<=n;i++){
    const t=i/n, z=zA+(zB-zA)*t;
    const r=_flipSolveAt(arm,[xy[0],xy[1],z],q,{maxdq:maxdq,keepClear:keep,prefClr:0});
    if(r.err>1.2 || r.clr<keep || r.dq>maxdq) return {ok:false,err:r.err,clr:r.clr,dq:r.dq,at:[xy[0],xy[1],z],n:i-1};
    q=r.q; qs.push(q.slice());
    if(r.clr<minClr) minClr=r.clr;
    if(r.err>maxErr) maxErr=r.err;
    if(r.dq>maxDq) maxDq=r.dq;
  }
  return {ok:true,qs:qs,minClr:minClr,maxErr:maxErr,maxDq:maxDq,n:n};
}
function _flipPoseCands(arm,pos,qRef,opts){
  opts=opts||{};
  const base=arm.base||[0,0,0];
  const keep=(opts.keepClear==null)?PHYS.CLEAR_MIN:opts.keepClear;
  const yaw=Math.atan2(pos[1]-base[1],pos[0]-base[0]);
  const yawC=Math.max(-3.25,Math.min(3.25,yaw));
  const seeds=[qRef.slice(), arm.q.slice(), arm.q0.slice()];
  let s=qRef.slice(); s[0]=yawC; seeds.push(s);
  s=arm.q0.slice(); s[0]=yawC; seeds.push(s);
  for(const off of [0.5,-0.5,1.0,-1.0]) for(const j of [1,2,3,4,5]){
    const u=qRef.slice(); u[0]=yawC; u[j]=Math.max(-3,Math.min(3,u[j]+off)); seeds.push(u);
  }
  for(const o2 of [-1.5,-1,-0.5,0.5,1,1.5]) for(const o3 of [-1.5,-1,-0.5,0.5,1,1.5]){
    const u=qRef.slice(); u[0]=yawC;
    u[2]=Math.max(-3,Math.min(3,u[2]+o2)); u[3]=Math.max(-3,Math.min(3,u[3]+o3)); seeds.push(u);
  }
  const out=[], seen=new Set();
  for(const sd of seeds){
    const r=_flipEvalIk(arm,pos,sd);
    if(r.err>1.2 || r.clr<keep) continue;
    let dq=0; for(let j=0;j<6;j++) dq=Math.max(dq,Math.abs(r.q[j]-qRef[j]));
    const key=r.q.map(v=>Math.round(v*100)).join(',');
    if(seen.has(key)) continue; seen.add(key);
    out.push({q:r.q,err:r.err,clr:r.clr,dq:dq});
  }
  out.sort((a,b)=>a.dq-b.dq || b.clr-a.clr);
  return out;
}
function _flipJointBridge(arm,qa,qb,opts,high){
  opts=opts||{};
  const base=arm.base||[0,0,0];
  const keep=(opts.keepClear==null)?PHYS.CLEAR_MIN:opts.keepClear;
  const Z=(opts.Z!=null)?opts.Z:PHYS.Z_FLIP;
  let d=0; for(let j=0;j<6;j++) d=Math.max(d,Math.abs(qb[j]-qa[j]));
  const n=Math.max(1,Math.ceil(d/0.035));
  const qs=[]; let minClr=1e9,minZ=1e9,minBase=1e9;
  for(let k=1;k<=n;k++){
    const t=k/n, q=new Array(6);
    for(let j=0;j<6;j++) q[j]=qa[j]+(qb[j]-qa[j])*t;
    const cc=_flipClear(arm,q);
    const cl=cc.min;
    if(cl<keep) return {ok:false,err:0,clr:cl,dq:0,at:[],why:'bridge-clr',q:q.slice(),hits:(cc.hits||[]).slice(0,3)};
    if(cl<minClr) minClr=cl;
    if(high){
      const p=tcpOf(q,base);
      if(p[2]<Z-110) return {ok:false,err:0,clr:cl,dq:0,at:[],why:'bridge-low'};
      const db=Math.hypot(p[0]-base[0],p[1]-base[1]);
      if(db<minBase) minBase=db;
      if(p[2]<minZ) minZ=p[2];
    }
    qs.push(q);
  }
  return {ok:true,qs:qs,minClr:minClr,minZ:minZ,minBase:minBase,d:d,n:n};
}
/* 沿既有 VHV 高位路点 (抬升→绕基座圆弧→到目标正上方) 逐步选最近关节分支,
   每两点之间用关节线性桥接(0.035rad/步)并检查桌面余量; 到目标正上方后垂直下降.
   这样既不抄近路穿过底座, 也不会在某一帧把某个轴猛甩一个大角度. */
function _flipPlanViaRoute(arm,pts,opts){
  opts=opts||{};
  const base=arm.base||[0,0,0];
  const Z=(opts.Z!=null)?opts.Z:PHYS.Z_FLIP;
  const keep=(opts.keepClear==null)?PHYS.CLEAR_MIN:opts.keepClear;
  const tp=pts[pts.length-1];
  const highPts=pts.slice(0,-1);
  const q0=arm.q.slice();
  const t0v=tcpOf(q0,base), t0=[t0v[0],t0v[1],t0v[2]];
  if(highPts.length<1) return _flipPlanViaKeys(arm,tp,opts);
  const liftV=_flipVerticalPath(arm,q0,[highPts[0][0],highPts[0][1]],t0[2],Z,{keepClear:keep,maxdq:opts.maxdq});
  if(!liftV.ok) return {ok:false,err:liftV.err,clr:liftV.clr,dq:liftV.dq,at:liftV.at,tag:opts.tag,why:'lift'};
  let qs=liftV.qs.slice(), qCur=qs[qs.length-1];
  let minClr=liftV.minClr, maxErr=liftV.maxErr, len=Math.abs(t0[2]-Z);
  let lastF={ok:false,err:99,clr:-99,dq:99,at:tp,tag:opts.tag,why:'no-route'};
  for(let pi=1;pi<highPts.length;pi++){
    const pos=highPts[pi];
    const cands=_flipPoseCands(arm,pos,qCur,{keepClear:keep});
    const lim=Math.min(cands.length,16);
    let chosen=null, bestBr=null;
    const isLast=(pi===highPts.length-1);
    if(isLast){
      for(let ci=0;ci<lim;ci++){
        const c=cands[ci];
        const br=_flipJointBridge(arm,qCur,c.q,{keepClear:keep,Z:Z},true);
        if(!br.ok){ lastF={ok:false,err:0,clr:br.clr,dq:0,at:pos,tag:opts.tag,why:br.why}; continue; }
        const dv=_flipVerticalPath(arm,c.q,[tp[0],tp[1]],tp[2],Z,{keepClear:keep,maxdq:1.2,dz:1});
        if(!dv.ok){ lastF={ok:false,err:dv.err,clr:dv.clr,dq:dv.dq,at:dv.at,tag:opts.tag,why:'desc'}; continue; }
        chosen={c:c,br:br,dv:dv}; bestBr=br; break;
      }
    } else {
      for(let ci=0;ci<lim;ci++){
        const c=cands[ci];
        const br=_flipJointBridge(arm,qCur,c.q,{keepClear:keep,Z:Z},true);
        if(br.ok){ chosen={c:c,br:br}; bestBr=br; break; }
        lastF={ok:false,err:0,clr:br.clr,dq:0,at:pos,tag:opts.tag,why:br.why};
      }
    }
    if(!chosen) return lastF;
    qs=qs.concat(chosen.br.qs); qCur=qs[qs.length-1];
    minClr=Math.min(minClr,chosen.br.minClr,chosen.c.clr);
    maxErr=Math.max(maxErr,chosen.c.err);
    len+=Math.hypot(pos[0]-highPts[pi-1][0],pos[1]-highPts[pi-1][1]) + (isLast?0:0);
    if(isLast){
      qs=qs.concat(chosen.dv.qs.slice(1));
      minClr=Math.min(minClr,chosen.dv.minClr);
      maxErr=Math.max(maxErr,chosen.dv.maxErr);
      len+=Math.abs(Z-tp[2]);
    }
  }
  let maxDq=0;
  for(let i=1;i<qs.length;i++){ let d=0; for(let j=0;j<6;j++) d=Math.max(d,Math.abs(qs[i][j]-qs[i-1][j])); if(d>maxDq) maxDq=d; }
  return {ok:true,qs:qs,len:len,maxDq:maxDq,minClr:minClr,maxErr:maxErr,n:qs.length-1,end:tp,_route:true};
}
/* 关键姿态回退: 升到高位后在空中平滑换姿态(关节线性插值, 不走瞬间跳变), 再垂直下降.
   用于反向路径起点与当前臂分支差过大, 或前向局部 IK 在目标附近进入低余量分支的情况. */
function _flipPlanViaKeys(arm,tp,opts){
  opts=opts||{};
  const base=arm.base||[0,0,0];
  const Z=(opts.Z!=null)?opts.Z:PHYS.Z_FLIP;
  const keep=(opts.keepClear==null)?PHYS.CLEAR_MIN:opts.keepClear;
  const q0=arm.q.slice();
  const t0v=tcpOf(q0,base), t0=[t0v[0],t0v[1],t0v[2]];
  const liftV=_flipVerticalPath(arm,q0,[t0[0],t0[1]],t0[2],Z,{keepClear:keep,maxdq:opts.maxdq});
  if(!liftV.ok) return {ok:false,err:liftV.err,clr:liftV.clr,dq:liftV.dq,at:liftV.at,tag:opts.tag,why:'lift'};
  const cands=_flipTargetCandidates(arm,tp,{keepClear:keep});
  const _dg=window.__CAND_DIAG||{};
  let lastF={ok:false,err:(_dg.minErr!=null?_dg.minErr:99),clr:(_dg.maxClr!=null?_dg.maxClr:-99),dq:99,at:tp,tag:opts.tag,why:'no-target'};
  if(!cands.length && _dg.nSeeds){
    lastF.why='no-target(seed '+_dg.nSeeds+' err>1.2:'+_dg.nErr+' clr<'+_dg.keep+':'+_dg.nClr+' bestErr '+_dg.minErr+' bestClr '+_dg.maxClr+')';
  }
  const lim=Math.min(cands.length,18);
  for(let ci=0;ci<lim;ci++){
    const ct=cands[ci];
    const descV=_flipVerticalPath(arm,ct.q,[tp[0],tp[1]],tp[2],Z,{keepClear:keep,maxdq:Math.max(0.25,opts.maxdq||0.25)});
    if(!descV.ok){ lastF={ok:false,err:descV.err,clr:descV.clr,dq:descV.dq,at:descV.at,tag:opts.tag,why:'desc'}; continue; }
    /* 反向: 从 qT 向上到高位 → qOver, 播放时 qOver→qT 就是垂直下降 */
    const qOver=descV.qs[descV.qs.length-1];
    const qLift=liftV.qs[liftV.qs.length-1];
    let dHigh=0; for(let j=0;j<6;j++) dHigh=Math.max(dHigh,Math.abs(qOver[j]-qLift[j]));
    const nB=Math.max(1,Math.ceil(dHigh/0.035));
    let bMinClr=1e9, bMinZ=1e9, bMinBase=1e9;
    const bridge=[];
    for(let k=1;k<=nB;k++){
      const t=k/nB, q=new Array(6);
      for(let j=0;j<6;j++) q[j]=qLift[j]+(qOver[j]-qLift[j])*t;
      const cc=_flipClear(arm,q), cl=cc.min;
      if(cl<keep){ lastF={ok:false,err:0,clr:cl,dq:0,at:tp,tag:opts.tag,why:'bridge-clr',q:q.slice(),hits:(cc.hits||[]).slice(0,3)}; bridge.length=0; break; }
      const p=tcpOf(q,base);
      if(p[2]<Z-80){ lastF={ok:false,err:0,clr:cl,dq:0,at:tp,tag:opts.tag,why:'bridge-low'}; bridge.length=0; break; }
      if(p[2]<bMinZ) bMinZ=p[2];
      const db=Math.hypot(p[0]-base[0],p[1]-base[1]); if(db<bMinBase) bMinBase=db;
      bMinClr=Math.min(bMinClr,cl); bridge.push(q);
    }
    if(!bridge.length) continue;
    if(bMinZ<340 || bMinBase<120){ lastF={ok:false,err:0,clr:bMinClr,dq:0,at:tp,tag:opts.tag,why:'bridge-geom'}; continue; }
    /* 组装: 升 → 高位桥 → 垂直下降 */
    const qs=liftV.qs.concat(bridge, descV.qs.slice(0,-1).reverse());
    let minClr=Math.min(liftV.minClr,descV.minClr,bMinClr);
    let maxErr=Math.max(liftV.maxErr,descV.maxErr);
    let maxDq=0;
    for(let i=1;i<qs.length;i++){ let d=0; for(let j=0;j<6;j++) d=Math.max(d,Math.abs(qs[i][j]-qs[i-1][j])); if(d>maxDq) maxDq=d; }
    const len=Math.abs(t0[2]-Z)+Math.hypot(tp[0]-t0[0],tp[1]-t0[1])+Math.abs(tp[2]-Z);
    return {ok:true,qs:qs,len:len,maxDq:maxDq,minClr:minClr,maxErr:maxErr,n:qs.length-1,end:tp,_key:true,_dqEnd:dHigh};
  }
  return lastF;
}
function _carryApply(ctx, tcp, dzCarry, qt, e){
  const ee=ctx.arm||null;
  /* 杯距真源 = 当前工具实际杯距 (tool.pitch, 由 setPitch 同步给杯网格), 避免 arm.pitch 过期时模块与杯错位 */
  const p=(ee && ee._tool && ee._tool.pitch!=null)?ee._tool.pitch:((ee && ee.pitch!=null)?ee.pitch:35);
  const t=(e==null)?1:e;
  /* 显示臂(7轴Marvin)的工具由 IK 跟随并可能滞后/限幅: 被搬运的模块必须粘在“显示工具 TCP”(ee.dispTcp) 上,
     否则模块留在规划真值 TCP 而吸盘在别处 ⇒ 看起来模块脱离吸盘在空中飞。无 Marvin 的页面没有 dispTcp, 仍用 tcp。 */
  const tc=(ee && ee.dispTcp && ee.dispTcp.length===3)?ee.dispTcp:tcp;
  if(ctx.carryMany && ctx.carryMany.length){
    ctx.carryMany.forEach(cm=>{
      const m=cm.mesh; if(!m) return;
      const _px=(tc.x!=null?tc.x:tc[0]), _py=(tc.y!=null?tc.y:tc[1])+cm.k*p, _pz=(tc.z!=null?tc.z:tc[2])-dzCarry;
      m.position.set(_px,_py,_pz);
      try{ if(!window.__CE) window.__CE=new Map(); window.__CE.set(m.id,{m:m, e:[_px,_py,_pz]}); }catch(e){}
      if(qt) m.quaternion.slerpQuaternions(qt.from, qt.to, t);
    });
  } else if(ctx.carry){
    const m=ctx.carry;
    const k=(ctx.cupK||0);
    const _px=(tc.x!=null?tc.x:tc[0]), _py=(tc.y!=null?tc.y:tc[1])+k*p, _pz=(tc.z!=null?tc.z:tc[2])-dzCarry;
    m.position.set(_px,_py,_pz);
    try{ if(!window.__CE) window.__CE=new Map(); window.__CE.set(m.id,{m:m, e:[_px,_py,_pz]}); }catch(e){}
    if(qt) m.quaternion.slerpQuaternions(qt.from, qt.to, t);
  }
}
function _srvCollidersSnapshot(){
  try{
    const all=_rigidCollidersSnapshot()||[];
    return all.map(c=>({kind:c.kind||'box', cx:c.cx, cy:c.cy, cz:c.cz,
      hx:c.hx, hy:c.hy, hz:c.hz, th:c.th||0, label:c.label||'', tag:c.tag||''}));
  }catch(e){ return []; }
}
/* ── 飞行诊断 (只读, 不改任何状态): 逐帧只盯被搬运件/刚放手件, 记录单帧大跳与偏离吸盘锚点; 顺带统计帧率/录制耗时 ── */
(function(){
  const W=window.__FLY_W={n:0, ev:[], last:new Map(), t:0, prev:0, fps:0, maxGap:0, gapT:0, frames:0};
  function push(ev){
    W.n++; W.ev.push(ev); if(W.ev.length>30) W.ev.shift();
  }
  function tick(){
    requestAnimationFrame(tick);
    try{
      const now=performance.now();
      const dt=Math.max(0.004, Math.min(0.4, (now-(W.prev||now))/1000)); W.prev=now;
      W.frames++;
      if(now-W.gapT>1000){
        W.fps=+((W.frames*1000/(now-W.gapT)).toFixed(1)); W.frames=0; W.gapT=now;
        const p=(window.__REC||null), pv=(window.__PERF_REC||(window.__PERF_REC={}));
        W.recOn=!!(window.__REC && window.__REC.mr);
        W.recMs=(window.__REC&&window.__REC.capMs)||0; W.recN=(window.__REC&&window.__REC.frames)||0;
      }
      if(now-W.t<16) return; W.t=now;
      const CE=window.__CE;
      const items=[]; const seen=new Set();
      try{ CARRY.forEach(m=>{ if(m && !seen.has(m.id)){ seen.add(m.id); items.push(m); } }); }catch(e){}
      if(CE) CE.forEach(ce=>{ const m=ce&&ce.m; if(m && !seen.has(m.id)){ seen.add(m.id); items.push(m); } });
      if(!items.length){ if(W.last.size) W.last.clear(); return; }
      const act=(window.__STAT_GET?String(window.__STAT_GET()):'')||'';
      const busyMove=/换盘|handover|tray_swap|换 tray|换盘后重新视觉/i.test(act) || window.__HANDOVER_BUSY || window.__TRAY_MOVE_BUSY;
      if(busyMove){ W.last.clear(); try{ if(CE) CE.clear(); }catch(e){} return; }
      const thr=Math.max(26, 1900*dt);
      for(const m of items){
        const p=wpos(m), id=m.id, prev=W.last.get(id);
        if(prev){
          const d=Math.hypot(p[0]-prev[0],p[1]-prev[1],p[2]-prev[2]);
          if(d>thr && W.ev.length<60){
            push({k:'jump', t:Math.round(now), dt:+dt.toFixed(3), d:Math.round(d), ring:(m.userData&&m.userData.ring)||'?',
              carry:CARRY.has(m), par:(m.parent&&m.parent.name)||'', p:p.map(v=>+v.toFixed(1)), q:prev.map(v=>+v.toFixed(1)),
              act:String(act).slice(0,30), red:!!(typeof REDLOAD!=='undefined'&&REDLOAD.on), flip:!!(typeof FLIPLOAD!=='undefined'&&FLIPLOAD.on),
              mvR:(window.__MVS2&&window.__MVS2.right)||null, mvL:(window.__MVS2&&window.__MVS2.left)||null});
          }
        }
        W.last.set(id,p);
        if(CE && CE.has(id)){
          const ce=CE.get(id), e=ce.e;
          const g=Math.hypot(p[0]-e[0],p[1]-e[1],p[2]-e[2]);
          if(g>4.0 && W.ev.length<60){
            push({k:'gap', t:Math.round(now), g:+g.toFixed(1), ring:(m.userData&&m.userData.ring)||'?',
              carry:CARRY.has(m), par:(m.parent&&m.parent.name)||'', p:p.map(v=>+v.toFixed(1)), e:e.map(v=>+v.toFixed(1)),
              act:String(act).slice(0,30), red:!!(typeof REDLOAD!=='undefined'&&REDLOAD.on), flip:!!(typeof FLIPLOAD!=='undefined'&&FLIPLOAD.on),
              mvR:(window.__MVS2&&window.__MVS2.right)||null, mvL:(window.__MVS2&&window.__MVS2.left)||null});
            CE.delete(id);
          }
        }
      }
      try{ if(CE) CE.forEach((ce,id)=>{ if(!seen.has(id)) CE.delete(id); }); }catch(e){}
    }catch(e){}
  }
  requestAnimationFrame(tick);
})();
/* ── 轮次预规划缓存: 服务端一次算完当前轮次(单件/4件批次)全部航点的 qs, 页面只拿 qs 回放.
   彻底去掉动作中间每航点一次 HTTP + 超时 → 本地重规划阻塞主线程 造成的卡顿/瞬跳/闪烁. ── */
const _ROUND_CACHE={R:[], L:[]};
const _ROUND_GEN={R:0, L:0};
function _roundClear(side){ _ROUND_GEN[side]=(_ROUND_GEN[side]||0)+1; _ROUND_CACHE[side]=[]; }
function _roundTake(side, tp, Z, tag){
  const arr=_ROUND_CACHE[side]||[];
  for(let i=0;i<arr.length;i++){
    const e=arr[i]; if(e.used) continue;
    if(String(e.tag)!==String(tag||'')) continue;
    const dx=e.target[0]-tp[0], dy=e.target[1]-tp[1], dz=e.target[2]-tp[2];
    if(Math.sqrt(dx*dx+dy*dy+dz*dz)>0.8) continue;
    if(Math.abs((e.Z==null?e.target[2]:e.Z)-(Z==null?tp[2]:Z))>0.8) continue;
    e.used=true; return e.plan;
  }
  return null;
}
function _srvCollidersExcluding(meshes){
  const added=[];
  try{
    for(const g of (meshes||[])){ if(g && !CARRY.has(g)){ CARRY.add(g); added.push(g); } }
    return _srvCollidersSnapshot();
  }catch(e){ return _srvCollidersSnapshot(); }
  finally{ for(const g of added){ try{ CARRY.delete(g); }catch(e){} } }
}
async function _preplanRound(arm, ctx, gen, steps, carriedMeshes, timeoutMs, q0Override){
  const side=ctx.side;
  _roundClear(side);
  const _rgen=_ROUND_GEN[side];
  if(window.__SERVER_TRAJ===false || !steps || !steps.length) return 0;
  let cols0=[], colsC=[];
  try{ refreshRigidColliders(); }catch(e){}
  cols0=_srvCollidersSnapshot();
  colsC=_srvCollidersExcluding(carriedMeshes);
  const _totS=Math.max(90.0, steps.length*12.0);
  const body={mode:'arm_batch', side:side, q0:(q0Override||arm.q).slice(), steps:steps,
    mouth:Math.abs(arm.mouth||0), thin:!!(arm._tool&&arm._tool.type==='thin'),
    ee4:!!arm.ee4, keep_clear:PHYS.CLEAR_MIN, maxdq:PHYS.MAX_DQ,
    step_timeout_s:10.0, total_timeout_s:_totS, colliders:cols0, colliders_carry:colsC};
  const _ac=(typeof AbortController!=='undefined')?new AbortController():null;
  const _tm=setTimeout(()=>{try{_ac&&_ac.abort();}catch(e){}},(timeoutMs||45000));
  const t0=performance.now();
  try{
    const _r=await fetch('/space/plan/task_ik',{method:'POST',
      headers:{'content-type':'application/json'}, signal:(_ac?_ac.signal:undefined),
      body:JSON.stringify(body)});
    const _j=await _r.json();
    if(!_j || !Array.isArray(_j.plans)) throw new Error((_j&&_j.err)||('HTTP '+_r.status));
    if(_rgen!==_ROUND_GEN[side]) return 0;   /* 已被下一拍清空: 旧批次结果作废 */
    let okn=0;
    _j.plans.forEach((pl, idx)=>{
      const st=steps[idx];
      if(!st || !pl || !pl.ok || !Array.isArray(pl.qs) || pl.qs.length<2) return;
      const tp=(st.target||[0,0,0]).slice();
      const Z=(st.Z!=null)?st.Z:tp[2];
      _ROUND_CACHE[side].push({tag:st.tag||'', target:tp, Z:Z, used:false,
        plan:{ok:true, qs:pl.qs, len:pl.len, maxDq:pl.maxDq, minClr:pl.minClr,
              maxErr:pl.maxErr, n:pl.n, end:tp, _key:true, _srv:pl}});
      okn++;
    });
    window.__SRV_TRAJ_LAST={ok:okn>0, side:side, tag:'batch', batch:true, n:okn,
      total:steps.length, ms:Math.round(performance.now()-t0), err:_j.err||null};
    try{ const h=window.__SRV_TRAJ_HIST||[]; h.push(window.__SRV_TRAJ_LAST); window.__SRV_TRAJ_HIST=h.slice(-40); }catch(e){}
    return okn;
  }catch(e){
    window.__SRV_TRAJ_LAST={ok:false, side:side, tag:'batch', batch:true, err:String((e&&e.message)||e)};
    try{ const h=window.__SRV_TRAJ_HIST||[]; h.push(window.__SRV_TRAJ_LAST); window.__SRV_TRAJ_HIST=h.slice(-40); }catch(_e){}
    return 0;
  } finally { clearTimeout(_tm); }
}
async function _flipArmTo(arm, target, ctx, gen, opts){
  const _tPlan0=performance.now();
  _SMOOTH_ARMS_TOK++;   // 新动作开始: 取消任何还在进行的平滑回待机动画, 避免两股动画抢 arm.q
  opts=opts||{};
  try{ window.__SCENE_GRIP=window.__SCENE_GRIP||{R:0,L:0};
       window.__SCENE_GRIP[ctx.side]=(ctx.carry||(ctx.carryMany&&ctx.carryMany.length))?1:0; }catch(e){}
  try{ refreshRigidColliders(); }catch(e){}      // 每次动作前按当前桌面物体刷新刚体碰撞属性
  const base=arm.base||[0,0,0];
  const Z=(opts.Z!=null)?opts.Z:PHYS.Z_FLIP;
  const q0=arm.q.slice();
  const t0v=tcpOf(q0,base), t0=[t0v[0],t0v[1],t0v[2]];
  const tp=[target[0],target[1],target[2]];
  /* 服务端 arm_traj 逐函数对应页面原有成功算法; 默认走服务端, 失败/超时自动回退页面本地算法。
     window.__SERVER_TRAJ=false 可强制只用页面本地规划。 */
  let _srvPlan=null;
  /* ① 先用本轮预规划缓存 (服务端整轮算好的 qs), 命中就直接回放, 不再请求/不再超时 */
  try{
    const _hit=_roundTake(ctx.side, tp, Z, opts.tag||'');
    const _hitMis=_hit?_armQMaxDiff(q0, (_hit.qs&&_hit.qs[0])||q0):0;
    if(_hit && _hitMis>0.35){
      /* 缓存计划的首点离当前真实臂位太远 (通常来自旧拍/旧起点): 宁可丢弃改成从当前 q0 重规划,
         也不要为了接缓存把手臂先甩回去. */
      try{ window.__SRV_TRAJ_LAST={ok:false, side:ctx.side, tag:opts.tag||'', err:'stale_cache_start '+_hitMis.toFixed(2)}; }catch(e){}
    } else if(_hit){
      _srvPlan=_hit;
      const _sj=(_hit._srv||{});
      window.__SRV_TRAJ_LAST={ok:true, side:ctx.side, tag:opts.tag||'', ms:0, cached:true,
        n:Math.max(0,(_hit.qs||[]).length-1), minClr:_hit.minClr, maxErr:_hit.maxErr,
        dir:_sj.dir, dur_ms:_sj.dur_ms};
      try{ const h=window.__SRV_TRAJ_HIST||[]; h.push(window.__SRV_TRAJ_LAST); window.__SRV_TRAJ_HIST=h.slice(-40); }catch(e){}
    }
  }catch(e){}
  if(!_srvPlan && window.__SERVER_TRAJ!==false){
    const _ac=(typeof AbortController!=='undefined')?new AbortController():null;
    const _tm=setTimeout(()=>{try{_ac&&_ac.abort();}catch(_e){}},12000);
    try{
      const _r=await fetch('/space/plan/task_ik',{method:'POST',
        headers:{'content-type':'application/json'}, signal:(_ac?_ac.signal:undefined),
        body:JSON.stringify({mode:'arm_traj', side:ctx.side, q0:q0, target:tp, Z:Z,
          dir:opts.dir||null, tag:opts.tag||'', mouth:Math.abs(arm.mouth||0),
          thin:!!(arm._tool&&arm._tool.type==='thin'), ee4:!!arm.ee4,
          keep_clear:(opts.keepClear==null?PHYS.CLEAR_MIN:opts.keepClear),
          maxdq:(opts.maxdq==null?PHYS.MAX_DQ:opts.maxdq),
          timeout_s:10.0, colliders:_srvCollidersSnapshot()})});
      const _j=await _r.json();
      if(!_j || !_j.ok || !Array.isArray(_j.qs) || _j.qs.length<2)
        throw new Error((_j&&_j.err)||('HTTP '+_r.status));
      _srvPlan={ok:true, qs:_j.qs, len:_j.len, maxDq:_j.maxDq, minClr:_j.minClr,
        maxErr:_j.maxErr, n:_j.n, end:tp, _key:true, _srv:_j};
      window.__SRV_TRAJ_LAST={ok:true, side:ctx.side, tag:opts.tag||'', ms:_j.ms,
        n:_j.n, minClr:_j.minClr, maxErr:_j.maxErr, dir:_j.dir, stats:_j.stats};
      try{ const h=window.__SRV_TRAJ_HIST||[]; h.push(window.__SRV_TRAJ_LAST); window.__SRV_TRAJ_HIST=h.slice(-40); }catch(e){}
    }catch(e){
      window.__SRV_TRAJ_LAST={ok:false, side:ctx.side, tag:opts.tag||'', err:String((e&&e.message)||e)};
      try{ const h=window.__SRV_TRAJ_HIST||[]; h.push(window.__SRV_TRAJ_LAST); window.__SRV_TRAJ_HIST=h.slice(-40); }catch(_e){}
      _srvPlan=null;   /* 服务端规划失败/超时 → 回退页面本地已验证轨迹规划，不再卡死整个流程 */
    }finally{ clearTimeout(_tm); }
  }
  /* 实时动作状态: 供安全通道/引力坑以流形引擎实时跟随当前臂位→当前目标 */
  const _live={on:true, side:ctx.side, tag:opts.tag||'', target:tp.slice(), tcp:t0.slice(),
               goal:(ctx.piece && Array.isArray(ctx.piece.dst))?ctx.piece.dst.slice():null,
               goalKind:'piece.dst',
               cupOff:(ctx.cupOff||0), movingId:ctx.movingId||null, piece:ctx.piece||null,
               t:performance.now(),
               id:((window.__LIVE_SEQ=((window.__LIVE_SEQ||0)+1)))};
  (window.__LIVE_ARMS=window.__LIVE_ARMS||{})[ctx.side]=_live;
  /* 记录给界面的目标点用「吸取点」(吸嘴端面 = TCP 沿 -Z 退 mouth), 控制/IK 仍用 TCP tp */
  const _mouth=Math.abs(arm.mouth||0);
  const suction=[tp[0],tp[1],tp[2]-_mouth];
  if(window.__WP_NOTE_TARGET){ try{ window.__WP_NOTE_TARGET(ctx.side, suction, opts.tag||'', tp.slice()); }catch(e){} }
  const horiz=Math.hypot(tp[0]-t0[0], tp[1]-t0[1]);
  const makePts=(dir,R)=>{
    if(horiz<2.0) return [tp];
    const pts=[[t0[0],t0[1],Z]];
    const route=_flipRoutePoints(arm, [t0[0],t0[1],Z], [tp[0],tp[1],Z], Z, dir||'ccw', R);
    for(const p of route) pts.push(p);
    pts.push(tp);
    return pts;
  };
  const dirs=[];
  if(horiz<2.0) dirs.push(null);
  else if(opts.dir) dirs.push(opts.dir);
  else {
    /* 未指定绕行方向时先走短弧: 按当前 tcp→目标相对基座的角度差选 ccw/cw, 另一方向作失败兜底;
       之前固定先 ccw 会在左臂 +Y 侧产生绕整圈的大回环 */
    const a0=Math.atan2(t0[1]-base[1], t0[0]-base[0]), a1=Math.atan2(tp[1]-base[1], tp[0]-base[0]);
    let da=a1-a0; while(da>Math.PI) da-=2*Math.PI; while(da<-Math.PI) da+=2*Math.PI;
    dirs.push(da>=0?'ccw':'cw');
    dirs.push(da>=0?'cw':'ccw');
  }
  let plan=null, usedDir=null, lastFail=null;
  if(_srvPlan){ plan=_srvPlan; usedDir=(_srvPlan._srv&&_srvPlan._srv.dir)||'server'; }
  else {
  /* 左臂 +Y 侧围绕机身的短弧常被立柱/头部挡住: 先把大半径 R580 试一遍,
     避免先做 24 路倒推候选 (L pick4 1.0s / L over4 3.2s 同步规划卡顿). 失败仍走原回退链. */
  if(arm.name==='L' && horiz>=2.0){
    for(const dir of dirs){
      const pts=makePts(dir,580);
      const pl=_flipPlanPath(arm, pts, {tag:opts.tag, maxdq:opts.maxdq, keepClear:opts.keepClear});
      if(pl.ok){
        const sm=_flipSmoothPlan(arm,pl,{keepClear:opts.keepClear});
        const trv=sm.ok?_flipTravelOk(sm.qs):null;
        if(sm.ok && trv.ok){ plan=sm; usedDir=dir+'+R580'; lastFail=null; break; }
      }
    }
  }
  for(const dir of dirs){
    if(plan) break;
    const pts=makePts(dir);
    const pl=_flipPlanPath(arm, pts, {tag:opts.tag, maxdq:opts.maxdq, keepClear:opts.keepClear});
    if(pl.ok){
      const sm=_flipSmoothPlan(arm,pl,{keepClear:opts.keepClear});
      const trv=sm.ok?_flipTravelOk(sm.qs):null;
      if(sm.ok && trv.ok){ plan=sm; usedDir=dir; break; }
      lastFail = sm.ok ? {ok:false,err:pl.maxErr,clr:sm.minClr,dq:0,at:tp,n:pl.n,tag:opts.tag,why:'jtravel',j:trv.j,deg:trv.deg,maxDeg:trv.maxDeg}
        : {ok:false,err:pl.maxErr,clr:(sm.clr==null?pl.minClr:sm.clr),dq:0,at:tp,n:pl.n,tag:opts.tag};
    } else lastFail=pl;
    /* 前向规划失败 (例如 tray 远角低位): 反向从目标位姿簇(多分支避障)沿原路退回当前位姿,
       选能连续接回当前关节的末端姿态, 再反过来播放 ⇒ 同一条无碰撞/无瞬移轨迹. */
    if(horiz>=2.0){
      const dense=_flipDensePositions(t0, pts, PHYS.DS);
      if(dense.length){
        const revPos=dense.slice(0,-1).reverse().concat([t0]);
        const cands=_flipTargetCandidates(arm, tp, {keepClear:opts.keepClear});
        const lim=Math.min(cands.length, 24);
        let bestRev=null;
        const rv={tag:opts.tag, cands:cands.length, tried:0, ok:0, rejDq:0, minDqEnd:99, fails:0, lastFail:null};
        for(let ci=0; ci<lim; ci++){
          const c=cands[ci]; rv.tried++;
          const rp=_flipPlanFromQ(arm, c.q, revPos, {tag:opts.tag, maxdq:opts.maxdq, keepClear:opts.keepClear});
          if(!rp.ok){ rv.fails++; rv.lastFail={err:+rp.err.toFixed(1),clr:+rp.clr.toFixed(1),dq:+rp.dq.toFixed(2),at:rp.at.map(v=>Math.round(v))}; continue; }
          rv.ok++;
          const qNear=rp.qs[rp.qs.length-1];
          let dqEnd=0; for(let j=0;j<6;j++) dqEnd=Math.max(dqEnd,Math.abs(qNear[j]-q0[j]));
          rv.minDqEnd=Math.min(rv.minDqEnd,dqEnd);
          const limDq=(opts.maxdq==null?PHYS.MAX_DQ:opts.maxdq)*0.8;
          if(dqEnd>limDq){ rv.rejDq++; continue; }
          const qf=rp.qs.slice().reverse();
          qf[0]=q0.slice();
          /* 检查首段替换后的实际关节步长/余量 */
          let mD=0, mC=_flipClear(arm,q0).min;
          for(let i=1;i<qf.length;i++){
            let d=0; for(let j=0;j<6;j++) d=Math.max(d,Math.abs(qf[i][j]-qf[i-1][j]));
            mD=Math.max(mD,d);
            const cc=_flipClear(arm,qf[i]).min; if(cc<mC) mC=cc;
          }
          const candPlan={ok:true, qs:qf, len:rp.len, maxDq:Math.max(rp.maxDq,mD),
                minClr:Math.min(rp.minClr,mC), maxErr:rp.maxErr, n:rp.n, end:tp, _dqEnd:dqEnd};
          const sm=_flipSmoothPlan(arm,candPlan,{keepClear:opts.keepClear});
          if(!sm.ok){ rv.rejDq++; continue; }
          const trv=_flipTravelOk(sm.qs);
          if(!trv.ok){ rv.rejDq++; continue; }
          if(!bestRev || sm.maxDq<bestRev.maxDq || (sm.maxDq===bestRev.maxDq && sm.minClr>bestRev.minClr)) bestRev=sm;
        }
        if(bestRev){ plan=bestRev; usedDir=dir; lastFail=null; }
        PHYS.revDbg=rv;
      }
    }
    if(plan) break;
  }
  if(!plan && horiz>=2.0){
    /* 回退1a: 默认圆弧被机器人本体/立柱碰撞挡住 → 扩大绕行半径再试 (不穿身体, 也不硬卡住),
       顺序: 430 → 500 → 580mm; 方向仍按短弧优先. */
    for(const RR of [430,500,580]){
      for(const dir of dirs){
        const pts=makePts(dir,RR);
        const pl=_flipPlanPath(arm, pts, {tag:opts.tag, maxdq:opts.maxdq, keepClear:opts.keepClear});
        if(pl.ok){
          const sm=_flipSmoothPlan(arm,pl,{keepClear:opts.keepClear});
          const trv=sm.ok?_flipTravelOk(sm.qs):null;
          if(sm.ok && trv.ok){ plan=sm; usedDir=dir+'+R'+RR; lastFail=null; break; }
          lastFail=sm.ok?{ok:false,err:pl.maxErr,clr:sm.minClr,dq:0,at:tp,n:pl.n,tag:opts.tag,why:'jtravel',j:trv.j,deg:trv.deg,maxDeg:trv.maxDeg}
            :{ok:false,err:pl.maxErr,clr:(sm.clr==null?pl.minClr:sm.clr),dq:0,at:tp,n:pl.n,tag:opts.tag};
        } else lastFail=pl;
      }
      if(plan) break;
    }
  }
  if(!plan){
    /* 回退1: 沿原 VHV 圆弧路点逐步换姿态(关节平滑桥接), 再垂直下降. */
    if(horiz>=2.0){
      for(const dir of dirs){
        const pts=makePts(dir);
        const rp=_flipPlanViaRoute(arm,pts,{tag:opts.tag,Z:Z,keepClear:opts.keepClear,maxdq:opts.maxdq});
        PHYS.routeDbg=rp;
        if(!rp.ok){ (PHYS.routeFails=PHYS.routeFails||[]).push({tag:opts.tag,dir:dir,why:rp.why,at:rp.at,err:+Number(rp.err||0).toFixed(1),clr:+Number(rp.clr||0).toFixed(1),dq:+Number(rp.dq||0).toFixed(2)}); }
        if(rp.ok){
          const sm=_flipSmoothPlan(arm,rp,{keepClear:opts.keepClear});
          const trv=sm.ok?_flipTravelOk(sm.qs):null;
          if(sm.ok && trv.ok){ plan=sm; usedDir='route'; lastFail=null; break; }
          lastFail=sm.ok?{ok:false,err:rp.maxErr,clr:sm.minClr,dq:0,at:tp,n:rp.n,tag:opts.tag,why:'jtravel',j:trv.j,deg:trv.deg,maxDeg:trv.maxDeg}
            :{ok:false,err:rp.maxErr,clr:sm.clr,dq:0,at:tp,n:rp.n,tag:opts.tag};
        } else lastFail=rp;
      }
    }
    /* 回退2: 升到高位 → 空中平滑换姿态 → 垂直下降 (不瞬间甩轴).
       高位桥接若在地面安全高度擦到托盘/工件 (bridge-clr 如 -0.3mm), 依次抬高桥接高度再试,
       垂直下降段仍逐点查碰撞 ⇒ 不穿障碍也不停循环. */
    if(!plan){
      for(const dZ of [0,80,160]){
        const kp=_flipPlanViaKeys(arm,tp,{tag:opts.tag,Z:Z+dZ,keepClear:opts.keepClear,maxdq:opts.maxdq});
        if(kp.ok){
          const sm=_flipSmoothPlan(arm,kp,{keepClear:opts.keepClear});
          const trv=sm.ok?_flipTravelOk(sm.qs):null;
          if(sm.ok && trv.ok){ plan=sm; usedDir=(dZ?'key+'+dZ:'key'); lastFail=null; break; }
          lastFail=sm.ok?{ok:false,err:kp.maxErr,clr:sm.minClr,dq:0,at:tp,n:kp.n,tag:opts.tag,why:'jtravel',j:trv.j,deg:trv.deg,maxDeg:trv.maxDeg}
            :{ok:false,err:kp.maxErr,clr:sm.clr,dq:0,at:tp,n:kp.n,tag:opts.tag};
        } else lastFail=kp;
      }
    }
  }
  if(!plan){
    /* 回退3 (最后兜底): 软安全余量 3mm 偶尔差一点 (实测 clr 2.2mm bridge-clr, 实际无穿透),
       在最终兜底把余量降到 1.8mm 重试 key 桥接; 仍为正值、绝不接受负穿透. */
    const keep0=(opts.keepClear==null?PHYS.CLEAR_MIN:opts.keepClear);
    if(keep0>1.8){   /* 包括垂直 place4 (horiz<2): 失败点在 key 桥接而非水平圆弧 */
      for(const dZ of [0,80,160,240]){
        const kp=_flipPlanViaKeys(arm,tp,{tag:opts.tag,Z:Z+dZ,keepClear:1.8,maxdq:opts.maxdq});
        if(kp.ok){
          const sm=_flipSmoothPlan(arm,kp,{keepClear:1.8});
          const trv=sm.ok?_flipTravelOk(sm.qs):null;
          if(sm.ok && trv.ok){ plan=sm; usedDir='key-margin'+dZ; lastFail=null; break; }
        }
      }
    }
  }
  }
  if(!plan){
    _live.on=false;
    throw new Error(ctx.side+' 臂轨迹不可行 ['+tp.map(v=>Math.round(v)).join(',')+'] '
      +(lastFail?('err '+Number(lastFail.err||0).toFixed(1)+'mm clr '+Number(lastFail.clr||0).toFixed(1)+' dq '+Number(lastFail.dq||0).toFixed(2)+(lastFail.why?' '+lastFail.why:'')
        +(lastFail.why==='jtravel'?(' J'+(lastFail.j+1)+' '+lastFail.deg+'°>'+lastFail.maxDeg+'°'):'')
        +((lastFail.hits&&lastFail.hits[0])?(' ['+lastFail.hits[0].label+']'):'')):'无解'));
  }
  plan._key=plan._key||(usedDir==='key');
  const planMs=Math.round(performance.now()-_tPlan0);
  try{ if(opts.onPlan) opts.onPlan(); }catch(e){}   /* 首段 plan 已拿到: 此时再后台预规划其余航点 */
  let qs=plan.qs, N=qs.length;
  /* 页面约束①: 回放起点必须接上当前真实 q; 若缓存/重规划导致首点不一致, 先在关节空间
     生成一小段过渡样本插到最前面, 绝不把 arm.q 直接跳到 qs[0]。 */
  const _curQ=arm.q.slice();
  const _mism=_armQMaxDiff(_curQ, qs[0]);
  let _bridgeN=0;
  if(_mism>0.35){ try{ window.__QJ_REC&&window.__QJ_REC(ctx.side==='R'?0:1,_mism,1,_curQ,qs[0],'BRIDGE_MISM '+(opts.tag||'')); }catch(e){} }
  if(_mism>0.0015){
    const _n=Math.min(100, Math.max(4, Math.ceil(_mism/0.012)));
    const _pre=[];
    for(let k=0;k<_n;k++){
      const f=k/_n, q=new Array(6);
      for(let j=0;j<6;j++) q[j]=_curQ[j]+(qs[0][j]-_curQ[j])*f;
      _pre.push(q);
    }
    qs=_pre.concat(qs); N=qs.length; _bridgeN=_pre.length;
    plan=Object.assign({}, plan, {qs:qs, len:(plan.len||0)+_mism*700});
    _ARM_GUARD.bridged++;
  }
  if(N<2){ _live.on=false; return {q:arm.q.slice(), plan:plan}; }
  try{
    if(window.__WP_NOTE_TARGET_POSE){
      const p6=tcpPose6d(qs[N-1], arm.base||[0,0,0]);
      window.__WP_NOTE_TARGET_POSE(ctx.side, tp, opts.tag||'', p6.rpy_deg, p6.quat_wxyz, p6.tool_axis);
    }
  }catch(e){}
  let mjSum=0;
  for(let i=1;i<N;i++){ let m=0; for(let j=0;j<6;j++) m=Math.max(m,Math.abs(qs[i][j]-qs[i-1][j])); mjSum+=m; }
  const speed=opts.speed||MAX_SPEED_MM_S;   // 平移线速度上限: 原页 1.5 m/s；scene_marvin_900 为 1.7 m/s；关节限速不变
  /* 播放端速度: 原 900mm/s + 1.8rad/s 把整条线压到 ~870 UPH (实测红盘 124s/盘 vs 969 目标 111s/盘).
     按操作员要求放稳: 1300mm/s + 2.4rad/s (低于规划上限 1700/3.1), 配合下方逐帧硬限幅防瞬移;
     969 UPH 的节拍预算由实际墙钟验收, 不靠压慢动画. */
  const _spd=Math.min(speed, 1200.0), _jsp=Math.min(_FLIP_JSPEED_MAX, 2.0);
  const segW=[]; let totMs=0, peakSpeed=0;
  const segLen=plan.len/(N-1);
  /* 过渡段 (若 qs[0] 与当前真实 q 有差) 单独按最小时长平滑走完, 不和主轨迹混在一起被秒放 */
  const _bridgeMs=(_bridgeN>0)?Math.max(300, Math.min(2500, _mism*700)):0;
  for(let i=1;i<N;i++){
    let dq=0; for(let j=0;j<6;j++) dq=Math.max(dq,Math.abs(qs[i][j]-qs[i-1][j]));
    let wMs=(i<=_bridgeN && _bridgeMs>0)
      ? Math.max(2.0, _bridgeMs/_bridgeN)
      : Math.max(2.0, Math.max(dq/_jsp, segLen/_spd)*1000);
    segW.push(wMs); totMs+=wMs;
    peakSpeed=Math.max(peakSpeed, dq/(wMs/1000));
  }
  let dur=opts.dur || Math.max(160, totMs);
  dur=Math.min(Math.max(dur,120), 12000);
  if(opts.slow && opts.slow>1){ dur=Math.round(dur*opts.slow); }   // 黄拉环紧凑取件: 接近时间×N (不放宽关节限速, 整体时间拉长)
  const planDur=Math.round(dur);   // 正常速度下的规划时长 (ms), 供节拍/UPH 统计与快测对照
  if(dur<totMs) peakSpeed*=totMs/dur;
  const segCum=[0];
  for(const w of segW) segCum.push(segCum[segCum.length-1]+w/totMs);
  segCum[segCum.length-1]=1;
  const qt=opts.quat||null;
  const dzCarry=ctx.cupOff||0;
  let frameMinClr=1e9, frameMaxStep=0, prevQ=q0.slice();
  /* 每关节累计转角/最大单步/净转 (度): 用于约束“某轴突然大角度旋转” */
  const jTot=[0,0,0,0,0,0], jMax=[0,0,0,0,0,0];
  for(let i=1;i<N;i++){
    for(let j=0;j<6;j++){
      const d=Math.abs(qs[i][j]-qs[i-1][j]);
      jTot[j]+=d; if(d>jMax[j]) jMax[j]=d;
    }
  }
  /* 每次真实臂动作前, 按本次实际 qs 预生成这一拍单向安全通道 (含本地回退/左侧旧序列, 保证左臂也有) */
  try{ if(ctx.side==='L' && _opBlockingNow() && window.__OPERATOR_PROOF){
    const _P=window.__OPERATOR_PROOF;
    _P.plan_started_at=Date.now(); _P.plan_tag=opts.tag||''; _P.plan_start_tcp=t0.slice();
  } }catch(e){}
  /* 安全通道预生成: 服务端 /space/manifold plan 纯 Python 对上千点逐点算, 实测 1000 点≈1.8s;
     以前每次动作前 await, 绿色翻面 4吸盘 20 多个动作串行等 10~20s ⇒ 画面中间长时间停顿。
     只有「操作女工正在阻挡左臂」时才必须同步拿到截断通道; 其它情况后台算, 不阻塞动作。 */
  try{
    if(ctx.side==='L' && _opBlockingNow()){
      await _pregenFutureCorridorQs(ctx.side, qs, ctx, arm, opts.tag||'');
    } else {
      _pregenFutureCorridorQs(ctx.side, qs, ctx, arm, opts.tag||'').catch(function(){});
    }
  }catch(e){}
  if(window.__SAFETY_GATE && window.__SAFETY_GATE.blocked) throw {cancel:true, safety:true};
  /* 操作女工接近时: 左臂只按截断后的短安全通道走, 到达截断尽头后等待;
     女工离开 -> 恢复完整安全通道 -> 从断点继续走到原目标. 右臂不截断. */
  const _truncTkOf=(tr)=>{
    if(!tr || !tr.truncated) return 1;
    let _f=null;
    if(tr.cutQIndex!=null && isFinite(+tr.cutQIndex) && qs.length>1){
      const _qi=Math.max(0, Math.min(qs.length-1, +tr.cutQIndex));
      const _i0=Math.floor(_qi), _fr=_qi-_i0;
      if(_i0>=qs.length-1) _f=1;
      else _f=segCum[_i0]+(segCum[_i0+1]-segCum[_i0])*_fr;
    }
    if(_f==null) _f=(tr.cutArmFrac!=null)?+tr.cutArmFrac:+tr.cutFrac;
    return (isFinite(_f) && _f>0 && _f<0.999) ? Math.max(0.002, Math.min(1, _f)) : 1;
  };
  let _opTruncArmFrac=1;
  try{
    const _tr=(ctx.side==='L' && window.__FUTURE_CORR_TRUNC) ? window.__FUTURE_CORR_TRUNC.L : null;
    _opTruncArmFrac=_truncTkOf(_tr);
  }catch(e){}
  try{ const _tr0=updateArm(arm); if(window.__TRACE_ADD) window.__TRACE_ADD(ctx.side,[_tr0.x,_tr0.y,_tr0.z]); if(window.__FUTURE_CORR_TRIM) window.__FUTURE_CORR_TRIM(ctx.side,[_tr0.x,_tr0.y,_tr0.z]); }catch(e){}
  if(window.__FAST_MOTION && !(ctx.side==='L' && _opTruncArmFrac<0.999)){
    arm.q=qs[N-1].slice(); const tcp=updateArm(arm);
    try{ if(window.__TRACE_ADD) window.__TRACE_ADD(ctx.side,[tcp.x,tcp.y,tcp.z]); if(window.__FUTURE_CORR_TRIM) window.__FUTURE_CORR_TRIM(ctx.side,[tcp.x,tcp.y,tcp.z]); }catch(e){}
    _live.tcp=[tcp.x,tcp.y,tcp.z]; _live.q=arm.q.slice(); _live.t=performance.now();
    _carryApply(ctx, tcp, dzCarry, qt, 1);
    if(ctx.carry) ctx.carry.updateMatrixWorld(true);
    if(ctx.carryMany) ctx.carryMany.forEach(cm=>cm.mesh&&cm.mesh.updateMatrixWorld(true));
    frameMinClr=plan.minClr; frameMaxStep=plan.maxDq; dur=1;
  } else {
  let _prog0=0, _lastTk=0, _lastPrevTk=0;
  while(_prog0 < 1 - 1e-9){
    let _tr=null;
    try{ _tr=(ctx.side==='L' && window.__FUTURE_CORR_TRUNC) ? window.__FUTURE_CORR_TRUNC.L : null; }catch(e){}
    let _lim=1;
    if(_tr && _tr.truncated){
      _lim=_truncTkOf(_tr);
    }
    if(_lim <= _prog0 + 1e-6){
      if(_tr && _tr.truncated){
        await _waitOperatorCorridorClear(ctx.side, gen, ctx, arm);
        continue;
      }
      _lim=1;
    }
    const _segDur=(_prog0<=1e-9 && _lim>=0.999) ? dur : Math.max(80, Math.round(dur*(_lim-_prog0)));
    _lastPrevTk=_prog0; _lastTk=_prog0;
    let _lastFrameMs=0;
    try{
      await _armAnim(gen, _segDur, (e,k)=>{
        const tk=_prog0 + e*(_lim - _prog0);
        /* 动作途中女工突然接近 -> 立即停在当前帧, 等女工离开/完整通道恢复再继续 */
        if(ctx.side==='L' && _lim>=0.999 && _opBlockingNow() &&
           !(window.__FUTURE_CORR_TRUNC && window.__FUTURE_CORR_TRUNC.L && window.__FUTURE_CORR_TRUNC.L.truncated)){
          throw {opPauseNow:true, tk:_lastPrevTk};
        }
        _lastTk=tk;
        /* 用缓动后的进度 tk 查逐段时间表 (启动/停止都有平滑加减速, 不是瞬间起停);
           k 只用于调试/进度显示, 不再直接驱动关节 ⇒ 消除每段起止的顿挫感 */
        let lo=0, hi=N-1;
        while(hi-lo>1){ const mid=(lo+hi)>>1; if(segCum[mid]<=tk) lo=mid; else hi=mid; }
        const wseg=(segCum[lo+1]-segCum[lo])||1;
        const sp=lo+(tk-segCum[lo])/wseg;
        const i=Math.min(N-2, Math.floor(sp)), f=sp-i;
        const q=new Array(6);
        for(let j=0;j<6;j++) q[j]=qs[i][j]+(qs[i+1][j]-qs[i][j])*f;
        /* 页面约束②: 逐帧关节增量仍硬限幅, 但上限随真实帧间隔放大 (0.12~0.18rad/帧):
           60fps 不再被限幅; 掉到 8~10fps 时按规划速度走而不是爬行; 单帧上限 0.16rad(≈9°)仍禁止瞬移. */
        const _jd=_armQMaxDiff(q, arm.q);
        const _nowMs=performance.now();
        const _dtF=_lastFrameMs? Math.max(0.004, Math.min(0.30, (_nowMs-_lastFrameMs)/1000)):0.016;
        _lastFrameMs=_nowMs;
        const _capStep=Math.min(0.10, Math.max(_ARM_MAX_DQ_FRAME, peakSpeed*1.25*_dtF*1.25));
        if(_jd>_capStep){
          const _s=_capStep/_jd;
          for(let j=0;j<6;j++) q[j]=arm.q[j]+(q[j]-arm.q[j])*_s;
          _ARM_GUARD.clamped++; _ARM_GUARD.lastClamp=performance.now();
        }
        let dq=0; for(let j=0;j<6;j++) dq=Math.max(dq,Math.abs(q[j]-prevQ[j]));
        frameMaxStep=Math.max(frameMaxStep,dq); prevQ=q.slice();
        if(!_srvPlan){ const cc=_flipClear(arm,q).min; if(cc<frameMinClr) frameMinClr=cc; }
        arm.q=q; const tcp=updateArm(arm);
        try{ if(window.__TRACE_ADD) window.__TRACE_ADD(ctx.side,[tcp.x,tcp.y,tcp.z]); if(window.__FUTURE_CORR_TRIM) window.__FUTURE_CORR_TRIM(ctx.side,[tcp.x,tcp.y,tcp.z]); }catch(e){}
        _live.tcp=[tcp.x,tcp.y,tcp.z]; _live.q=arm.q.slice(); _live.t=performance.now();
        _carryApply(ctx, tcp, dzCarry, qt, e);
        draw();
        _lastPrevTk=tk;
      }, ctx.side);
      _prog0=_lim;
    }catch(err2){
      if(err2 && err2.opPauseNow){
        _prog0=Math.max(_prog0, Math.min(_lim, _lastPrevTk||_prog0));
        await _waitOperatorCorridorClear(ctx.side, gen, ctx, arm);
        continue;
      }
      throw err2;
    }
    if(_prog0 < 1 - 1e-9){
      /* 到达截断安全通道的尽头: 原地停住, 直到女工离开且完整安全通道恢复 */
      await _waitOperatorCorridorClear(ctx.side, gen, ctx, arm);
    }
  }
  /* 若播放末帧被硬限幅留在目标前 (极少见): 继续按每帧上限平滑补齐, 绝不直接跳到 qs[N-1] */
  let _tail=0;
  let _tailPrev=performance.now();
  while(_tail++<900){
    if(!((gen===FLIPLOAD.tok && FLIPLOAD.on) || (gen===REDLOAD.tok && REDLOAD.on))) throw {cancel:true};
    const _qend=qs[N-1];
    const _dm=_armQMaxDiff(_qend, arm.q);
    if(_dm<=1e-3) break;
    const _tn=performance.now(), _tdt=Math.max(0.004, Math.min(0.30, (_tn-_tailPrev)/1000)); _tailPrev=_tn;
    const _tcap=Math.min(0.10, Math.max(_ARM_MAX_DQ_FRAME, peakSpeed*1.25*_tdt*1.25));
    const _s=Math.min(1,_tcap/_dm);
    const _q=arm.q.slice();
    for(let j=0;j<6;j++) _q[j]=arm.q[j]+(_qend[j]-arm.q[j])*_s;
    arm.q=_q; const _tcp=updateArm(arm);
    try{ if(window.__TRACE_ADD) window.__TRACE_ADD(ctx.side,[_tcp.x,_tcp.y,_tcp.z]); if(window.__FUTURE_CORR_TRIM) window.__FUTURE_CORR_TRIM(ctx.side,[_tcp.x,_tcp.y,_tcp.z]); }catch(e){}
    _live.tcp=[_tcp.x,_tcp.y,_tcp.z]; _live.q=arm.q.slice(); _live.t=performance.now();
    _carryApply(ctx, _tcp, dzCarry, qt, 1);
    draw();
    await new Promise(r=>requestAnimationFrame(r));
  }
  const _endJump=_armQMaxDiff(qs[N-1], arm.q);
  if(_endJump>_ARM_MAX_DQ_FRAME){ _ARM_GUARD.clamped++; _ARM_GUARD.lastClamp=performance.now(); }
  arm.q=qs[N-1].slice(); const tcp=updateArm(arm);
  try{ if(window.__TRACE_ADD) window.__TRACE_ADD(ctx.side,[tcp.x,tcp.y,tcp.z]); if(window.__FUTURE_CORR_TRIM) window.__FUTURE_CORR_TRIM(ctx.side,[tcp.x,tcp.y,tcp.z]); }catch(e){}
  _live.tcp=[tcp.x,tcp.y,tcp.z]; _live.q=arm.q.slice(); _live.t=performance.now();
  _carryApply(ctx, tcp, dzCarry, qt, 1);
  if(ctx.carry) ctx.carry.updateMatrixWorld(true);
  if(ctx.carryMany) ctx.carryMany.forEach(cm=>cm.mesh&&cm.mesh.updateMatrixWorld(true));
  }
  PHYS.log.push({tag:opts.tag||'', side:ctx.side, samples:plan.n, len:Math.round(plan.len),
    planMs:planMs,
    minClr:+plan.minClr.toFixed(1), frameMinClr:+frameMinClr.toFixed(1),
    maxDq:+plan.maxDq.toFixed(3), frameMaxStep:+frameMaxStep.toFixed(3),
    maxErr:+plan.maxErr.toFixed(2), dur:Math.round(dur), planDur:planDur, dir:usedDir||'vertical',
    jTot:jTot.map(v=>+(v*180/Math.PI).toFixed(1)),
    jMax:jMax.map(v=>+(v*180/Math.PI).toFixed(2)),
    jSpeed:+peakSpeed.toFixed(3),   // rad/s 逐段峰值关节角速度 (≤_FLIP_JSPEED_MAX)
    net:qs[N-1].map((v,j)=>+((v-qs[0][j])*180/Math.PI).toFixed(1))});
  if(PHYS.log.length>600) PHYS.log.shift();
  if((window.__LIVE_ARMS||{})[ctx.side]===_live) _live.on=false;
  if(window.__WP_ON_ARRIVE){ try{ await window.__WP_ON_ARRIVE(ctx.side, opts.tag||''); }catch(e){} }
  return {q:arm.q, plan:plan};
}
/* ── YOLO 检测结果直连规则上料: 源方盘可取件 / tray 占用只认 VISION_RESULT ──
   VISION_RESULT 由 visionYoloScan() 通过 /space/tray/scene/yolo_vision 真实推理产生;
   dets 里的 slot 是检测框 3D 中心归到已知固定槽位 (±14mm) 的结果, 这里再映射回场景里的实体 mesh 执行动画。 */
function _visionPanDets(side, panId){
  const vr=VISION_RESULT; if(!vr) return null;
  const out=[], seen={};
  ((vr.dets)||[]).forEach(d=>{
    if(!d || d.side!==side || d.kind!=='pan') return;
    const key=String(d.slot||''), i=key.lastIndexOf(':');
    if(i<0 || key.slice(0,i)!==panId) return;
    const k=+key.slice(i+1);
    if(!isFinite(k) || k<0 || k>=12 || seen[k]) return;
    seen[k]=1; out.push({k:k, det:d});
  });
  return out;
}
function _visionPanSrc(side, ring, cfg){
  const vr=VISION_RESULT; if(!vr) return null;
  const dets=_visionPanDets(side, cfg.panId);
  if(dets==null) return null;
  const sp=D.pan.spec, N=12, pt=sp.modW+2.0;
  const st=(D.pan.stack_pos||[]).find(s=>s.id===cfg.panId);
  if(!st) return [];
  const out=[], used=new Set();
  for(const o of dets){
    const lx=-N*pt/2+sp.modW/2+o.k*pt;
    const x=st.xyz[0], y=st.xyz[1]+lx, z=st.xyz[2]+sp.H/2-sp.modH/2-4.0;
    let g=null, bd=1e9;
    for(const m of modMeshes()){
      if(!m.visible || used.has(m)) continue;
      if(ring && moduleRingOf(m)!==ring) continue;   /* 只认同色件: 防异色件混进当前托盘 */
      const p=wpos(m);
      if(Math.abs(p[0]-x)>22 || Math.abs(p[1]-y)>22 || Math.abs(p[2]-z)>14) continue;
      const d=(p[0]-x)*(p[0]-x)+(p[1]-y)*(p[1]-y)+(p[2]-z)*(p[2]-z);
      if(d<bd){ bd=d; g=m; }
    }
    if(!g){ const c=MODBY_ID['gr_'+cfg.panId+'_'+o.k]; if(c&&c.visible&&(!ring||moduleRingOf(c)===ring)) g=c; }
    if(!g){ window.__VISION_MISSING=(window.__VISION_MISSING||0)+1; continue; }
    used.add(g);
    /* 目标坐标用「被 YOLO 命中的这只件」的真实世界落位: 换盘后新满盘从架子车飞入,
       与固定槽位可能有毫米级偏移; 用固定公式会把 4 吸盘中心算偏并导致轨迹候选全被拒。 */
    const wp=wpos(g);
    let meta=null;
    for(const mm of ((D.pan&&D.pan.mods)||[])){ if(MODBY_ID[mm.id]===g){ meta=mm; break; } }
    if(!meta) meta={id:'v_'+cfg.panId+'_'+o.k, ring:ring, k:o.k, xyz:wp.slice()};
    out.push({m:meta, mesh:g, xyz:wp.slice(), vision_slot:cfg.panId+':'+o.k,
              conf:o.det.conf, yaw:o.det.yaw, det_xyz:o.det.xyz});
  }
  out.sort((a,b)=>a.xyz[1]-b.xyz[1]);
  return out;
}
/* 找某侧后方灰桌绿色方盘里还在盘上的绿色拉环模块 + 前面 tray 空槽 */
function _flipSrcSlots(side){
  const single=!!(D.tray && D.tray.single);
  const cfg = side==='R'
    ? {panId:'GR_tab0', trayId:'R_tray1', unitId:'flipS', y0:50}
    : {panId:'GR_tab1', trayId:'L_tray1', unitId:'flipN', y0:450};
  let src=_visionPanSrc(side, 'green', cfg);
  const _visionUsed=(src!==null);
  if(src===null){
    src=[];
    const mods=(D.pan&&D.pan.mods?D.pan.mods:[]).filter(m=>m.ring==='green');
    mods.forEach(m=>{
      const g=MODBY_ID[m.id]; if(!g || !g.visible) return;
      const p=wpos(g);
      // 换盘后可取的是「当前世界位置落在灰桌该盘位上的绿环件」, 不能用静态 pan_xyz (盘子换了 id 会变)
      const _gcx=(D.table_gray&&D.table_gray.pos_mm?D.table_gray.pos_mm[0]:-660);
      if(Math.abs(p[0]-_gcx)>25 || Math.abs(p[1]-cfg.y0)>175 || p[2]<12 || p[2]>75) return;
      src.push({m:m, mesh:g, xyz:p.slice()});
    });
    src.sort((a,b)=>a.xyz[1]-b.xyz[1]);
  }
  const sp=D.tray.spec;
  const vo=(_visionUsed && VISION_RESULT && VISION_RESULT.occ && VISION_RESULT.occ[side]) || null;
  const o=vo||trayOccupancy()[side];
  const slots=[];
  if(o && TRAYBY_ID[cfg.trayId]){
    for(let r=0;r<sp.nX;r++) for(let c=0;c<sp.nY;c++){
      const bit=(1<<(r*sp.nY+c));
      if(singleTraySlotOk(side,[r,c])===false) continue;
      if(o.mask & bit) continue;
      const p=traySlotWorld(cfg.trayId,[r,c]); if(!p || p[0]>(single?860:700)) continue;
      slots.push({rc:[r,c], xyz:p});
    }
  }
  /* 左右手分侧取槽: 右手只用 tray 靠 -Y 侧的低 y 槽, 左手只用靠 +Y 侧的高 y 槽 ⇒ 两臂在 y 向拉开, 互不干扰 */
  slots.sort((a,b)=> side==='R'
    ? (a.xyz[1]-b.xyz[1] || a.xyz[0]-b.xyz[0])
    : (b.xyz[1]-a.xyz[1] || b.xyz[0]-a.xyz[0]));
  return {cfg:cfg, src:src, slots:slots, unit:_flipUnit(cfg.unitId), trayId:cfg.trayId,
          vision:!!(_visionUsed && VISION_RESULT), vision_stats:(VISION_RESULT&&VISION_RESULT.stats)||null};
}

async function _tryActionSeq(seq, payload, ctx, arm, gen, items, slots, carriedMeshes){
  if(window.__SERVER_ACTIONS===false) return false;
  items=items||[]; slots=slots||[];
  const body=Object.assign({mode:'action_seq', seq:seq, side:ctx.side}, payload||{});
  body.items=items.map((it,i)=>({idx:i, xyz:it.xyz.slice(), mid:(it.m&&it.m.id)||null}));
  body.slots=slots.map((sl,i)=>({idx:i, xyz:sl.xyz.slice(), rc:sl.rc||null, id:(sl.m&&sl.m.id)||sl.id||null}));
  let j=null;
  const _ac=(typeof AbortController!=='undefined')?new AbortController():null;
  const _tm=setTimeout(()=>{try{_ac&&_ac.abort();}catch(e){}},4000);
  try{
    const _r=await fetch('/space/plan/task_plan',{method:'POST',
      headers:{'content-type':'application/json'}, signal:(_ac?_ac.signal:undefined),
      body:JSON.stringify(body)});
    j=await _r.json();
  }catch(e){
    window.__ACTION_PLAN_LAST={ok:false, seq:seq, side:ctx.side, err:String((e&&e.message)||e)};
    return false;
  }finally{ clearTimeout(_tm); }
  if(!j || !j.ok || !Array.isArray(j.actions) || !j.actions.length){
    window.__ACTION_PLAN_LAST={ok:false, seq:seq, side:ctx.side,
      err:(j&&j.err)||'invalid action_seq response'};
    return false;
  }
  window.__ACTION_PLAN_LAST={ok:true, seq:seq, side:ctx.side, n_actions:j.n_actions,
    ms:j.plan_ms, service:j.service, service_path:j.service_path};
  ctx._savedQ={}; ctx._qCurrent={}; ctx._lastAttachQ=null;
  await _execActionSeq(j.actions, ctx, arm, gen, items, slots, carriedMeshes||[]);
  return true;
}

/* ── 动作前预生成「即将发生的真实轨迹」安全通道 ──
   从 arm_batch 返回的真实 qs 经 FK 取 TCP 轨迹点 → 调 /space/manifold plan(waypoints)
   固定中心线安全通道 → 在执行第一拍之前画成紫色安全通道管。 */
function _peekRoundPlan(side, tp, Z, tag){
  const arr=_ROUND_CACHE[side]||[];
  for(let i=0;i<arr.length;i++){
    const e=arr[i];
    if(String(e.tag)!==String(tag||'')) continue;
    const dx=e.target[0]-tp[0], dy=e.target[1]-tp[1], dz=e.target[2]-tp[2];
    if(Math.sqrt(dx*dx+dy*dy+dz*dz)>0.8) continue;
    if(Math.abs((e.Z==null?e.target[2]:e.Z)-(Z==null?tp[2]:Z))>0.8) continue;
    return e.plan||null;
  }
  return null;
}
function _sampleFuturePath(raw, minD, maxN){
  const out=[];
  for(const p of raw){
    if(!p || p.length<3) continue;
    const x=+p[0], y=+p[1], z=+p[2];
    if(!isFinite(x)||!isFinite(y)||!isFinite(z)) continue;
    if(out.length){
      const q=out[out.length-1];
      if(Math.hypot(x-q[0],y-q[1],z-q[2]) < minD) continue;
    }
    out.push([x,y,z]);
  }
  if(out.length>maxN){
    const slim=[]; const step=(out.length-1)/(maxN-1);
    for(let i=0;i<maxN;i++) slim.push(out[Math.round(i*step)]);
    return slim;
  }
  return out;
}
function _opBlockingNow(){
  try{ const b=window.__OPERATOR_GET_BLOCKER?window.__OPERATOR_GET_BLOCKER():null; return !!(b&&b.active); }catch(e){ return false; }
}
function _futureCorrArc(pts){
  const a=[0];
  for(let i=1;i<pts.length;i++){
    const p=pts[i-1], q=pts[i];
    a.push(a[a.length-1]+Math.hypot(q[0]-p[0],q[1]-p[1],q[2]-p[2]));
  }
  return a;
}
function _futureTruncateForOperator(side, path, d, raw){
  if(side!=='L') return null;
  let blk=null; try{ blk=window.__OPERATOR_GET_BLOCKER?window.__OPERATOR_GET_BLOCKER():null; }catch(e){}
  if(!blk || !blk.active) return null;
  if(!Array.isArray(path)||path.length<3) return null;
  const arcs=_futureCorrArc(path), total=arcs[arcs.length-1]||0;
  if(total<=1) return null;
  let cutS=total;
  const maxSeg=Math.max(1, +blk.max_seg_mm||160);
  cutS=Math.min(cutS, maxSeg);
  const rad=Math.max(1, +blk.radius||420);
  for(let i=1;i<path.length;i++){
    const p=path[i];
    if(Math.hypot(p[0]-blk.x, p[1]-blk.y) <= rad){ cutS=Math.min(cutS, arcs[i-1]); break; }
  }
  if(cutS >= total-0.5 || cutS <= 1.0) return null;
  const tp=[];
  for(let i=0;i<path.length;i++){
    if(arcs[i] <= cutS+1e-6){ tp.push([path[i][0],path[i][1],path[i][2]]); }
    else {
      const a0=arcs[i-1], a1=arcs[i], t=(a1>a0)?((cutS-a0)/(a1-a0)):0;
      const p0=path[i-1], p1=path[i];
      tp.push([p0[0]+(p1[0]-p0[0])*t, p0[1]+(p1[1]-p0[1])*t, p0[2]+(p1[2]-p0[2])*t]);
      break;
    }
  }
  if(tp.length<2) return null;
  const cutEnd=tp[tp.length-1];
  let cutArmFrac=cutS/total, cutQIndex=null;
  if(Array.isArray(raw) && raw.length>1){
    const ra=_futureCorrArc(raw), rtot=ra[ra.length-1]||0;
    let best=1e18, bestS=0;
    for(let i=1;i<raw.length;i++){
      const a=raw[i-1], b=raw[i];
      const dx=b[0]-a[0], dy=b[1]-a[1], dz=b[2]-a[2];
      const L2=dx*dx+dy*dy+dz*dz;
      let t=L2>0?((cutEnd[0]-a[0])*dx+(cutEnd[1]-a[1])*dy+(cutEnd[2]-a[2])*dz)/L2:0;
      t=Math.max(0,Math.min(1,t));
      const px=a[0]+dx*t, py=a[1]+dy*t, pz=a[2]+dz*t;
      const d2=(cutEnd[0]-px)*(cutEnd[0]-px)+(cutEnd[1]-py)*(cutEnd[1]-py)+(cutEnd[2]-pz)*(cutEnd[2]-pz);
      if(d2<best){ best=d2; bestS=ra[i-1]+Math.sqrt(L2)*t; }
    }
    if(rtot>0){
      let bi=0; while(bi<raw.length-2 && ra[bi+1]<bestS) bi++;
      const segL=ra[bi+1]-ra[bi];
      const bf=segL>0?Math.max(0,Math.min(1,(bestS-ra[bi])/segL)):0;
      cutQIndex=bi+bf;
      cutArmFrac=Math.max(0,Math.min(1,bestS/rtot));
    }
  }
  const fullPath=path.map(p=>[p[0],p[1],p[2]]);
  const info={side:'L', truncated:true, cutS:cutS, total:total, cutFrac:cutS/total,
    cutArmFrac:cutArmFrac, cutQIndex:cutQIndex, reason:'operator_near', phase:blk.phase||'',
    at:Date.now(), full_path:fullPath, full_len:total};
  window.__FUTURE_CORR_TRUNC=window.__FUTURE_CORR_TRUNC||{R:null,L:null};
  window.__FUTURE_CORR_FULL=window.__FUTURE_CORR_FULL||{R:null,L:null};
  const fullD=Object.assign({}, d, {path:fullPath.map(p=>p.slice()), goal:fullPath[fullPath.length-1].slice(), truncated:false});
  window.__FUTURE_CORR_FULL.L={d:fullD, path:fullPath, goal:fullD.goal, at:Date.now()};
  window.__FUTURE_CORR_TRUNC.L=info;
  try{
    const _P=window.__OPERATOR_PROOF;
    if(_P){
      _P.trunc_at=Date.now(); _P.cut_mm=+Number(cutS).toFixed(1); _P.full_mm=+Number(total).toFixed(1);
      _P.cut_frac=+Number(cutS/total).toFixed(3); _P.cut_arm_frac=+Number(cutArmFrac).toFixed(4);
      _P.corridor_id=(d&&d.corridor_id)||null; _P.truncated=true;
    }
  }catch(e){}
  return {path:tp, goal:cutEnd, cutS:cutS, total:total, cutFrac:cutS/total, cutArmFrac:cutArmFrac, cutQIndex:cutQIndex, fullPath:fullPath, info:info};
}
async function _waitOperatorCorridorClear(side, gen, ctx, arm){
  let guard=0;
  const _blocked0=_opBlockingNow();
  if(_blocked0 && side==='L'){
    try{
      const tr=(window.__FUTURE_CORR_TRUNC&&window.__FUTURE_CORR_TRUNC.L)||null;
      const st=(window.__FUTURE_CORR_STATES&&window.__FUTURE_CORR_STATES.L)||null;
      let tp=null;
      try{ tp=arm&&arm.tcp?(Array.isArray(arm.tcp)?arm.tcp.slice():[arm.tcp.x,arm.tcp.y,arm.tcp.z]):null; }catch(e){}
      /* 动作途中女工突然接近(未截断规划): 在左臂当前停住的位置插一堵安全墙, 禁止通行 */
      try{
        if(tp && !(st && st.wall)){
          const grpW=(typeof FUTURE_CORR_GRP!=='undefined')?FUTURE_CORR_GRP.L:null;
          if(grpW){
            const _pe=new THREE.Vector3(tp[0],tp[1],tp[2]);
            let _d=new THREE.Vector3(0,-1,0);
            try{
              const ps=(st&&st.pts)||[]; let bi=0, bd=1e18;
              for(let i=0;i<ps.length;i++){
                const dd=Math.hypot(ps[i][0]-tp[0],ps[i][1]-tp[1],ps[i][2]-tp[2]);
                if(dd<bd){ bd=dd; bi=i; }
              }
              const j2=Math.min(ps.length-1, bi+1), j1=Math.max(0, bi-1);
              if(ps.length>1 && j2!==j1){ _d.set(ps[j2][0]-ps[j1][0], ps[j2][1]-ps[j1][1], ps[j2][2]-ps[j1][2]); }
              if(_d.lengthSq()<1e-9) _d.set(0,-1,0);
              _d.normalize();
            }catch(e){}
            const wg=_opSafetyWallMesh('L', _pe, _d, (st&&st.total)||0);
            grpW.add(wg); if(st) st.wall=wg;
            try{ window.__SAFETY_WALL={side:'L', at:Date.now(), mid_motion:true,
              point:[+tp[0].toFixed(1),+tp[1].toFixed(1),+tp[2].toFixed(1)],
              dir:[+_d.x.toFixed(3),+_d.y.toFixed(3),+_d.z.toFixed(3)],
              size_mm:+wg.userData.wall_mm.toFixed(0), cutoff_by_arm:true,
              text:'⛔ 安全墙 · 禁止通行'}; }catch(e){}
            try{ if(typeof draw==='function') draw(true); }catch(e){}
          }
        }
      }catch(e){}
      const _P=(window.__OPERATOR_PROOF||null);
      const _truncOk=!!((tr&&tr.truncated)||(st&&st.truncated));
      const _cut=(tr&&tr.cutS!=null)?+Number(tr.cutS).toFixed(1):((st&&st.truncated_cut_mm!=null)?+Number(st.truncated_cut_mm).toFixed(1):null);
      const _full=(tr&&tr.total!=null)?+Number(tr.total).toFixed(1):(_P&&_P.full_mm!=null?_P.full_mm:null);
      let _moved=null;
      try{ if(tp && _P && _P.plan_start_tcp){ _moved=Math.hypot(tp[0]-_P.plan_start_tcp[0],tp[1]-_P.plan_start_tcp[1],tp[2]-_P.plan_start_tcp[2]); } }catch(e){}
      window.__OPERATOR_LEFT_SAFE_STOP={
        waiting:true, at:Date.now(), stopped_at:Date.now(), side:'L',
        corridor_truncated:_truncOk,
        cut_mm:_cut,
        full_mm:_full,
        cut_frac:(_cut!=null && _full)?+Number(_cut/_full).toFixed(3):((tr&&tr.cutFrac!=null)?+Number(tr.cutFrac).toFixed(3):null),
        moved_mm:(_moved!=null)?+_moved.toFixed(1):null,
        plan_started_at:(_P&&_P.plan_started_at)||null,
        plan_tag:(_P&&_P.plan_tag)||null,
        tcp:tp?tp.map(v=>+Number(v).toFixed(1)):null,
        corridor_id:(st&&st.corridor_id)||(_P&&_P.corridor_id)||null,
        note:'左臂停在截断后的安全通道尽头, 等待女工离开后恢复完整通道再继续'
      };
    }catch(e){}
  }
  for(;;){
    try{
      if(gen!==undefined && typeof FLIPLOAD!=='undefined' && typeof REDLOAD!=='undefined'){
        if(!((gen===FLIPLOAD.tok && FLIPLOAD.on) || (gen===REDLOAD.tok && REDLOAD.on))) throw {cancel:true};
      }
    }catch(e){ throw e; }
    if(!_opBlockingNow()) break;
    await new Promise(r=>setTimeout(r,100));
    if(++guard>600) break;
  }
  try{
    if(side==='L' && window.__OPERATOR_LEFT_SAFE_STOP && window.__OPERATOR_LEFT_SAFE_STOP.waiting){
      const _st=Object.assign({}, window.__OPERATOR_LEFT_SAFE_STOP);
      _st.waiting=false; _st.released_at=Date.now();
      window.__OPERATOR_LEFT_SAFE_STOP=Object.assign({}, window.__OPERATOR_LEFT_SAFE_STOP, {waiting:false, released_at:_st.released_at});
      window.__OPERATOR_LEFT_SAFE_STOP_LAST=_st;
    }
  }catch(e){}
  try{ if(window.__FUTURE_CORR_RESTORE_FULL) window.__FUTURE_CORR_RESTORE_FULL(side, arm&&arm.tcp?arm.tcp:null); }catch(e){}
  try{ if(typeof draw==='function') draw(true); }catch(e){}
  return true;
}
async function _pregenFutureCorridorSubmit(side, raw, ctx, arm, tag, nMoves){
  try{
    const _seq=(window.__FC_SEQ=window.__FC_SEQ||{R:0,L:0}); const _my=++_seq[side];
    const pts=_sampleFuturePath(raw, 8.0, 500);
    if(pts.length<2) return null;
    const fixed=pts.map(p=>[+p[0].toFixed(2),+p[1].toFixed(2),+p[2].toFixed(2)]);
    const body={task_id:'TRAY_SCENE_FUTURE', side:side,
      waypoints:fixed,
      start_pose:{x:fixed[0][0], y:fixed[0][1], z:fixed[0][2]},
      goal_pose:{x:fixed[fixed.length-1][0], y:fixed[fixed.length-1][1], z:fixed[fixed.length-1][2]},
      env_mm:20.0, up_mm:50.0, source:'scene_actual_move_plan'};
    const _ac=(typeof AbortController!=='undefined')?new AbortController():null;
    const _tm=setTimeout(()=>{ try{ _ac&&_ac.abort(); }catch(e){} }, 8000);
    let j=null;
    try{
      const r=await fetch('/space/manifold/api/v1/manifold/plan',{method:'POST',
        headers:{'content-type':'application/json'}, signal:(_ac?_ac.signal:undefined),
        body:JSON.stringify(body)});
      j=await r.json();
    } finally { clearTimeout(_tm); }
    if(_seq[side]!==_my) return null;   /* 已有更新一次的通道/动作, 丢弃这次迟到的结果, 不乱画/不覆盖 */
    if(!j || !j.corridor_id || !Array.isArray(j.trajectory) || j.trajectory.length<2) return null;
    const path=j.trajectory.map(t=>[t.x,t.y,t.z]);
    const d={ok:true, unit:'mm', mode:'future_actual_trajectory', side:side,
      engine:'space_manifold_service.fixed_future', engine_service:'/space/manifold',
      path:path, goal:path[path.length-1], metrics:j.metrics||{}, near_obstacles:[],
      future:true, corridor_id:j.corridor_id,
      n_steps:1, step_index:0,
      step:{kind:'future', what:'即将发生的真实轨迹 · 单向安全通道', moving:(tag||'')}};
    /* 操作女工接近左桌时: 左臂安全通道只能规划一小段 (被女工截断), 右臂不受影响 */
    let _truncInfo=null;
    try{
      const _fullPathSnap=path.map(p=>[p[0],p[1],p[2]]);
      const _fullDSnap=Object.assign({}, d, {path:_fullPathSnap.map(p=>p.slice()),
        goal:_fullPathSnap[_fullPathSnap.length-1].slice(), truncated:false});
      if(side==='L' && _opBlockingNow()){
        _truncInfo=_futureTruncateForOperator('L', path, d, raw);
      }
      if(_truncInfo){
        d.path=_truncInfo.path; d.goal=_truncInfo.goal; d.truncated=true;
        d.metrics=Object.assign({}, d.metrics, {
          operator_truncated:true,
          operator_cut_mm:+_truncInfo.cutS.toFixed(1),
          operator_full_len_mm:+_truncInfo.total.toFixed(1),
          operator_cut_frac:+_truncInfo.cutFrac.toFixed(3),
          operator_cut_arm_frac:+_truncInfo.cutArmFrac.toFixed(4),
          operator_cut_q_index:(_truncInfo.cutQIndex!=null)?+_truncInfo.cutQIndex.toFixed(3):null});
      } else if(side==='L'){
        window.__FUTURE_CORR_TRUNC=window.__FUTURE_CORR_TRUNC||{R:null,L:null};
        window.__FUTURE_CORR_FULL=window.__FUTURE_CORR_FULL||{R:null,L:null};
        window.__FUTURE_CORR_TRUNC.L=null;
        window.__FUTURE_CORR_FULL.L={d:_fullDSnap, path:_fullPathSnap, goal:_fullDSnap.goal, at:Date.now()};
      }
    }catch(e){}
    try{ _drawFutureCorridor(d); draw(true); }catch(e){}
    /* 初始裁剪线从本次通道起点开始(避免 arm.tcp 陈旧把左臂通道瞬间整条裁掉) */
    try{ if(window.__FUTURE_CORR_TRIM && path.length) window.__FUTURE_CORR_TRIM(side, path[0]); }catch(e){}
    /* 动态新增障碍预检: 若前方通道与已登记障碍冲突, 立即关闭通道并急停 */
    try{
      const states=window.__FUTURE_CORR_STATES||{};
      const st=states[side];
      const ex=window.__SAFETY_OBSTACLES||[];
      if(st && ex.some(o=>_safetyPathBlocked(st,o))){
        const o=ex.find(o=>_safetyPathBlocked(st,o));
        const why='预测通道前方存在障碍 '+o.id+' ('+side+'臂)';
        window.__SAFETY_GATE={blocked:true, id:o.id, reason:why, at:Date.now(), sides:[side], active:_safetyIsActive()};
        if(window.__FUTURE_CORR_CLEAR) window.__FUTURE_CORR_CLEAR();
        _safetyStopNow(why);
        return null;
      }
    }catch(e){}
    window.__FUTURE_CORR_LAST={ok:true, side:side, tag:tag||'',
      corridor_id:j.corridor_id,
      points:path.length, moves:nMoves||1, solve_ms:j.solve_ms,
      pass:!!(j.metrics&&j.metrics.pass), min_clearance_mm:j.metrics&&j.metrics.min_clearance_mm,
      truncated:!!(d&&d.truncated),
      operator_cut_mm:(d&&d.metrics&&d.metrics.operator_cut_mm)||null,
      operator_full_len_mm:(d&&d.metrics&&d.metrics.operator_full_len_mm)||null,
      at:Date.now()};
    return j;
  }catch(e){
    window.__FUTURE_CORR_LAST={ok:false, side:side, tag:tag||'', err:String((e&&e.message)||e), at:Date.now()};
    return null;
  }
}
async function _pregenFutureCorridor(side, moves, ctx, arm){
  try{
    const raw=[], base=(arm&&arm.base)||[0,0,0];
    for(const a of moves||[]){
      const tp=(a.target||[0,0,0]).slice(0,3);
      const Z=(a.Z!=null)?a.Z:tp[2];
      const pl=_peekRoundPlan(side, tp, Z, a.tag||'');
      if(pl && Array.isArray(pl.qs) && pl.qs.length>1){
        for(const q of pl.qs){
          let t; try{ t=tcpOf(q, base); }catch(e){ continue; }
          raw.push(t);
        }
      } else {
        if(!raw.length){ const t0=tcpOf(arm.q.slice(),base); raw.push(t0); }
        raw.push(tp);
      }
    }
    if(raw.length<2){
      try{ const t0=tcpOf(arm.q.slice(),base); raw.push(t0); }catch(e){}
      for(const a of (moves||[])) raw.push((a.target||[0,0,0]).slice(0,3));
    }
    return await _pregenFutureCorridorSubmit(side, raw, ctx, arm,
      (moves&&moves[0]&&moves[0].tag)||'', (moves||[]).length);
  }catch(e){
    window.__FUTURE_CORR_LAST={ok:false, side:side, err:String((e&&e.message)||e), at:Date.now()};
    return null;
  }
}
async function _pregenFutureCorridorQs(side, qs, ctx, arm, tag){
  try{
    if(!Array.isArray(qs) || qs.length<2) return null;
    const raw=[], base=(arm&&arm.base)||[0,0,0];
    for(const q of qs){
      let t; try{ t=tcpOf(q, base); }catch(e){ continue; }
      raw.push(t);
    }
    if(raw.length<2) return null;
    return await _pregenFutureCorridorSubmit(side, raw, ctx, arm, tag||'', 1);
  }catch(e){
    window.__FUTURE_CORR_LAST={ok:false, side:side, tag:tag||'', err:String((e&&e.message)||e), at:Date.now()};
    return null;
  }
}

async function _execActionSeq(actions, ctx, arm, gen, items, slots, carriedMeshes){
  const moves=actions.filter(a=>a && a.op==='move');
  /* 每条动作序列开始时清空该侧实际路径轨迹; 执行期间逐帧采样真实 TCP 落点 */
  try{ if(window.__TRACE_RESET) window.__TRACE_RESET(ctx.side); }catch(e){}
  let _preplanKicked=false;
  const _q0Beat=arm.q.slice();
  const _stepsBeat=(moves.length?moves.map(a=>({tag:a.tag, target:a.target.slice(), Z:a.Z,
      dir:(a.dir==null?null:a.dir), carry:!!a.carry})):[]);
  /* 整批规划不抢在首段单段规划之前发: 否则 arm_batch 在服务端 GIL 里把单段 arm_traj 堵住,
     首段要等 10~20s 才起臂 (实测左手 0.3→3.2rad 拖到 20s 后才动). 改为首段 plan 一拿到
     (_flipArmTo onPlan 回调) 再后台起 arm_batch; q0 用本拍起点的快照, 防止旧起点导致回桥. */
  const _kickPreplan=function(){
    /* 不再后台整批 arm_batch: 服务端纯 Python 单进稈 GIL, 一条批量规划会把另一侧/下一步的单段
       arm_traj 堵 10~20s → 一侧先回前位、另一侧后跳后段 (老倪看到的"回初始位再跳后面").
       改为每个 move 到点再单段规划 (0.3~1s), 两臂自然交替推进; 批量不再抢 GIL. */
    _preplanKicked=true;
  };
  const unitOf=(id)=>{
    try{ if(id) return _flipUnit(id); }catch(e){}
    return ctx._unit || ctx.unit || null;
  };
  const checkCancel=()=>{
    const a=(gen===REDLOAD.tok && REDLOAD.on), b=(gen===FLIPLOAD.tok && FLIPLOAD.on);
    if(!a && !b) throw {cancel:true};
  };
  for(let ai=0; ai<actions.length; ai++){
    const a=actions[ai]; if(!a || !a.op) continue;
    checkCancel();
    if(a.op==='move'){
      const opts={tag:a.tag, Z:a.Z, dir:(a.dir==null?undefined:a.dir)};
      if(!_preplanKicked) opts.onPlan=_kickPreplan;
      if(a.slow && a.slow>1) opts.slow=a.slow;
      if(a.speed) opts.speed=a.speed;
      if(a.quat==='src_to_unit_yaw'){
        const unit=unitOf(a.unit);
        const qf=ctx._lastAttachQ;
        if(unit && qf){
          const qto=new THREE.Quaternion().setFromEuler(new THREE.Euler(0,0,unit.yawRad||0));
          opts.quat={from:qf, to:qto};
        }
      }
      await _flipArmTo(arm, a.target, ctx, gen, opts);
    } else if(a.op==='pitch'){
      await _ee4PitchTo(arm, a.value, ctx, gen, a.dur||250);
    } else if(a.op==='flip_theta'){
      const unit=unitOf(a.unit);
      if(unit) await _flipTheta(unit, a.from, a.to, a.dur||500, gen);
    } else if(a.op==='takt_step'){
      try{ if(window.__TAKT_STEP) window.__TAKT_STEP(ctx.side, a.value||'flip'); }catch(e){}
    } else if(a.op==='status'){
      try{ statEl.textContent=a.text; }catch(e){}
    } else if(a.op==='unit_prep'){
      const unit=unitOf(a.unit);
      if(unit){
        if(a.hide_clamp && unit.clamp) unit.clamp.visible=false;
        if(a.hide_clamp_rear && unit.clampRear) unit.clampRear.visible=false;
      }
    } else if(a.op==='piece'){
      const it=(a.item_idx!=null?items[a.item_idx]:null);
      ctx.movingId=(a.moving===true && it && it.m && it.m.id)||null;
      ctx.piece={side:ctx.side, ring:a.ring||'green',
        src:(a.src||[0,0,0]).slice(), dst:(a.dst||[0,0,0]).slice(),
        movingId:ctx.movingId};
      try{ _corrPieceStart(ctx.piece); }catch(e){}
    } else if(a.op==='attach_carry'){
      ctx._savedQ=ctx._savedQ||{}; ctx._qCurrent=ctx._qCurrent||{};
      if(a.mode==='ee4'){
        ctx.carry=null; ctx.carryMany=[];
        (a.items||[]).forEach(idx=>{
          const it=items[idx], g=it&&it.mesh; if(!g) return;
          if(g.parent!==scene) scene.attach(g);
          if(g.userData) delete g.userData._rel;
          CARRY.add(g);
          ctx._savedQ[idx]=g.getWorldQuaternion(new THREE.Quaternion());
          const k=(a.k!=null?a.k:((typeof _EE4_KS!=='undefined' && _EE4_KS[idx]!=null)?_EE4_KS[idx]:0));
          ctx.carryMany.push({mesh:g, k:k});
        });
        const tc=arm.tcp||[0,0,0];
        try{ _carryApply(ctx,{x:tc[0],y:tc[1],z:tc[2]}, ctx.cupOff||0, null, 1); }catch(e){}
        ctx.carryMany.forEach(cm=>{ try{ cm.mesh&&cm.mesh.updateMatrixWorld(true); }catch(e){} });
      } else {
        const idx=(a.item_idx!=null?a.item_idx:(a.items&&a.items[0]));
        const it=items[idx], g=it&&it.mesh; if(!g) continue;
        if(g.parent!==scene) scene.attach(g);
        if(g.userData) delete g.userData._rel;
        CARRY.add(g); ctx.carry=g;
        ctx._savedQ[idx]=g.getWorldQuaternion(new THREE.Quaternion());
        ctx._lastAttachQ=ctx._savedQ[idx];
      }
    } else if(a.op==='to_unit_clamp'){
      const idx=a.item_idx, it=items[idx], g=it&&it.mesh;
      const unit=unitOf(a.unit);
      if(!g || !unit || !unit.fork) throw new Error('to_unit_clamp missing item/unit');
      if(a.remove_carry){
        ctx.carryMany=(ctx.carryMany||[]).filter(cm=>cm.mesh!==g);
        CARRY.delete(g);
      }
      if(a.clear_single_carry || a.mode==='green_single') ctx.carry=null;
      unit.fork.attach(g);
      const lx=(a.local_x!=null?a.local_x:unit.clampX);
      g.position.set(lx,0,0); g.quaternion.identity(); g.updateMatrixWorld(true);
      if(a.mode==='green_single') unit._held=g;
      if(a.hide_clamp && unit.clamp) unit.clamp.visible=false;
      if(a.hide_clamp_rear && unit.clampRear) unit.clampRear.visible=false;
    } else if(a.op==='from_unit_pick'){
      const idx=a.item_idx, it=items[idx], g=it&&it.mesh;
      const unit=unitOf(a.unit);
      if(!g) throw new Error('from_unit_pick missing item');
      if(g.parent!==scene) scene.attach(g);
      if(g.userData) delete g.userData._rel;
      CARRY.add(g);
      ctx.carryMany=ctx.carryMany||[];
      if(a.mode==='ee4'){
        ctx.carryMany.push({mesh:g, k:(a.k!=null?a.k:0)});
      } else {
        ctx.carry=g;
        if(unit) unit._held=null;
      }
      ctx._qCurrent=ctx._qCurrent||{};
      ctx._qCurrent[idx]=g.getWorldQuaternion(new THREE.Quaternion());
    } else if(a.op==='release_slot'){
      const idx=a.item_idx, si=(a.slot_idx!=null?a.slot_idx:idx);
      const it=items[idx], sl=slots[si], g=it&&it.mesh;
      if(!g || !sl) throw new Error('release_slot missing item/slot');
      if(ctx.carry===g) ctx.carry=null;
      ctx.carryMany=(ctx.carryMany||[]).filter(cm=>cm.mesh!==g);
      const q=(a.quat==='current_at_take')?((ctx._qCurrent||{})[idx]):((ctx._savedQ||{})[idx]);
      if(q) g.quaternion.copy(q);
      g.position.set(sl.xyz[0], sl.xyz[1], sl.xyz[2]);
      g.updateMatrixWorld(true);
      CARRY.delete(g);
      if(g.userData) delete g.userData._rel;
    } else if(a.op==='release_batch_slots'){
      const pairs=a.pairs||[];
      const qEnds=(a.quat==='current_at_release')?pairs.map(pr=>{
        const it=items[pr[0]], g=it&&it.mesh;
        return g?g.getWorldQuaternion(new THREE.Quaternion()):null;
      }):null;
      pairs.forEach((pr,j)=>{
        const idx=pr[0], si=pr[1];
        const it=items[idx], sl=slots[si], g=it&&it.mesh;
        if(!g || !sl) return;
        ctx.carryMany=(ctx.carryMany||[]).filter(cm=>cm.mesh!==g);
        CARRY.delete(g);
        const q=qEnds?qEnds[j]:((ctx._savedQ||{})[idx]);
        if(q) g.quaternion.copy(q);
        g.position.set(sl.xyz[0], sl.xyz[1], sl.xyz[2]);
        g.updateMatrixWorld(true);
        if(g.userData) delete g.userData._rel;
      });
      ctx.carryMany=[]; ctx.carry=null;
    } else if(a.op==='progress'){
      const P=(a.load==='FLIPLOAD')?FLIPLOAD:REDLOAD;
      P.done[ctx.side]=a.done;
      try{ refreshCnt(); }catch(e){}
      draw();
    }
  }
  try{ refreshCnt(); }catch(e){}
  draw();
}
async function _flipSideRun(side, gen, limit, infoArg, srvSide){
  const info=infoArg||_flipSrcSlots(side);
  let src=info.src, slots=info.slots.slice();
  if(srvSide){
    const sp=_srvPieces(info, srvSide);
    if(sp!=null){ src=sp.map(p=>p.item); slots=sp.map(p=>p.slot); }
  }
  const n=Math.min(src.length, slots.length, (limit!=null&&limit>0)?limit:1e9);
  FLIPLOAD.total[side]=n; FLIPLOAD.done[side]=0;
  if(!n) return;
  const arm=ARMS[side], unit=info.unit;
  if(!arm || !unit) throw new Error(side+' 缺少机械臂或翻转电机');
  const ctx={side:side, arm:arm, unit:unit, carry:null};
  const dir=(side==='R')?'cw':'ccw';   // 绕基座避开底座正上方, 右手 -Y 侧 / 左手 +Y 侧
  /* 机械臂末端是竖直吸盘: 吸嘴端面在 TCP 下方 MOUTH; 吸住模块时模块上表面贴吸嘴端面,
     模块中心比 TCP 低 MOUTH + H/2. 因此所有取放目标点都用 tcpAt(模块中心) 换算. */
  const H=(D.module&&D.module.H)||10, MOUTH=Math.abs(arm.mouth||81.6);
  const CUP=MOUTH+H/2;
  /* 左手 ee4 四吸盘没有中心杯 (杯位 ±0.5p/±1.5p): 单件翻转上料时用 +0.5 内侧杯对位,
     TCP 按 -0.5p 偏置, 件随该杯一起搬运; 右手单吸盘 k=0 不变. */
  const CUPK=arm.ee4?0.5:0;
  const tcpAt=(p)=>[p[0], p[1]-(arm.ee4?CUPK*(arm.pitch!=null?arm.pitch:35):0), p[2]+CUP];
  ctx.cupOff=CUP; ctx.cupK=CUPK;
  ctx._unit=unit;
  /* 动作序列规划已服务化: /space/plan/task_plan mode=action_seq (seq=green_single)。
     服务不可用/返回非法时才回退下面的页面本地旧序列。 */
  try{
    const _useSlots=[];
    for(let i=0;i<n;i++) _useSlots.push((slots[i]||(info.slots&&info.slots[i])));
    const _ap={cup:CUP, cupK:CUPK, use_ee4:!!arm.ee4,
      pitch:(arm.pitch!=null?arm.pitch:35), dir:dir,
      clamp0:_flipClampWorld(unit,0), clamp180:_flipClampWorld(unit,180),
      unit_id:((info.cfg&&info.cfg.unitId)||unit.id||''),
      unit_theta:unit.theta, default_theta:unit.defaultTheta, clamp_x:unit.clampX};
    if(await _tryActionSeq('green_single', _ap, ctx, arm, gen,
        src.slice(0,n), _useSlots, src.slice(0,n).map(it=>it.mesh))) return;
  }catch(e){ throw e; }
  let lastSlot=null, lastPark=null;
  /* 本轮整段翻面动作先在服务端一次规划好 (R 绿环每拍 1 件共 8 航点), 页面只回放 qs */
  try{
    const _steps=[];
    for(let i=0;i<n;i++){
      const _it=src[i], _sl=((info.slots&&info.slots[i])||slots[i]), _p=_it.xyz, _s=_sl.xyz;
      const _c0=_flipClampWorld(unit,0), _t0=tcpAt(_c0), _z0=_t0[2]+LIFT5;
      const _c1=_flipClampWorld(unit,180), _t1=tcpAt(_c1), _z1=_t1[2]+LIFT5;
      const _tp=tcpAt(_p), _ts=tcpAt(_s), _zs=_ts[2], _zo=_zs+LIFT5;
      _steps.push({tag:side+' pick', target:_tp, Z:_tp[2]+LIFT5, dir:dir, carry:false});
      _steps.push({tag:side+' toClamp', target:_t0, Z:_z0, dir:dir, carry:true});
      _steps.push({tag:side+' retract', target:[_t0[0],_t0[1],_z0], Z:_z0, dir:dir, carry:true});
      _steps.push({tag:side+' pickFlipped', target:_t1, Z:_z1, dir:dir, carry:true});
      _steps.push({tag:side+' liftFlipped', target:[_t1[0],_t1[1],_z1], Z:_z1, dir:dir, carry:true});
      _steps.push({tag:side+' overTray', target:[_ts[0],_ts[1],_zo], Z:Math.max(_z1,_zo), dir:dir, carry:true});
      _steps.push({tag:side+' place', target:_ts, Z:_zo, dir:dir, carry:true});
    }
    const _slLast=((info.slots&&info.slots[n-1])||slots[n-1]), _sL=_slLast.xyz, _tsL=tcpAt(_sL), _zoL=_tsL[2]+LIFT5;
    _steps.push({tag:side+' park', target:[_tsL[0],_tsL[1],_zoL], Z:_zoL, dir:dir, carry:true});
    await _preplanRound(arm, ctx, gen, _steps, src.slice(0,n).map(it=>it.mesh));
  }catch(e){}
  for(let i=0;i<n;i++){
    if(gen!==FLIPLOAD.tok || !FLIPLOAD.on) throw {cancel:true};
    const item=src[i], slot=info.slots[i], g=item.mesh;
    ctx.movingId=(item.m&&item.m.id)||null;
    const p=item.xyz;
    ctx.piece={side:side, ring:'green', src:p.slice(), dst:slot.xyz.slice(), movingId:ctx.movingId};
    _corrPieceStart(ctx.piece);       // 每件只规划一次完整通道 (后灰桌→翻转电机→前 tray)
    const qStart=g.getWorldQuaternion(new THREE.Quaternion());
    const yawQ=new THREE.Quaternion().setFromEuler(new THREE.Euler(0,0,unit.yawRad));
    // ① 翻转电机回 0° (空叉; 叉指始终沿 +X 朝黄色桌子, 夹持中心在旋转轴上 z=200)
    if(Math.abs(unit.theta)>0.5) await _flipTheta(unit, unit.theta, 0, 500, gen);
    const c0=_flipClampWorld(unit, 0), t0=tcpAt(c0), zC0h=t0[2]+LIFT5;
    // ② 吸盘下降到后灰桌方盘模块上方(先抬 5cm), 吸嘴端面贴模块上表面取件
    const tp=tcpAt(p);
    await _flipArmTo(arm, tp, ctx, gen, {tag:side+' pick', Z:tp[2]+LIFT5, dir:dir});
    // 取件后必须先脱离方盘挂到 scene (保持世界坐标): 方盘组有位置+90°旋转, 若件仍挂在盘下,
    // 下面 ctx.carry.position.set(tcp) 写的是盘局部坐标 → 件被盘变换甩到场景另一侧 (看起来乱飞)。
    if(g.parent!==scene) scene.attach(g);
    ctx.carry=g; CARRY.add(g);
    // ③ 吸盘带着模块平移到翻转电机上方(夹持位上方 5cm) → 平行下放, 模块贴到 θ=0° 两叉间 (模块中心在转轴 z=200)
    await _flipArmTo(arm, t0, ctx, gen, {tag:side+' toClamp', Z:zC0h, dir:dir, quat:{from:qStart, to:yawQ}});
    ctx.carry=null;                        // 吸盘松开, 模块留在翻转电机 0° 叉位
    unit.fork.attach(g);
    g.position.set(unit.clampX,0,0);
    g.quaternion.identity();
    g.updateMatrixWorld(true);
    unit._held=g;
    unit.clamp.visible=false;              // 真件占叉位, 隐藏示意假件 (防重叠幻影)
    // ④ 空吸盘先垂直抬开 5cm → 翻转电机 ~167ms 绕转轴 (两叉中心线) 翻 180° (速度×3)
    await _flipArmTo(arm, [t0[0],t0[1],zC0h], ctx, gen, {tag:side+' retract', Z:zC0h, dir:dir});
    try{ if(window.__TAKT_STEP) window.__TAKT_STEP(side,'flip'); }catch(e){}
    await _flipTheta(unit, 0, 180, 500, gen);
    // ⑤ 吸盘再次下降到翻转后的模块上方(上方 5cm), 吸嘴端面贴模块上表面重新吸起来
    const c1=_flipClampWorld(unit, 180), t1=tcpAt(c1), zC1h=t1[2]+LIFT5;
    await _flipArmTo(arm, t1, ctx, gen, {tag:side+' pickFlipped', Z:zC1h, dir:dir});
    scene.attach(g);
    ctx.carry=g;
    unit._held=null;
    const qFlip=g.getWorldQuaternion(new THREE.Quaternion());
    // 抬升 5cm 后带着翻转后的模块移到前黄桌 tray 空槽上方(槽位上方 5cm) → 垂直下放
    const s=slot.xyz, ts=tcpAt(s), zS=ts[2], zO=zS+LIFT5;
    await _flipArmTo(arm, [t1[0],t1[1],zC1h], ctx, gen, {tag:side+' liftFlipped', Z:zC1h, dir:dir});
    await _flipArmTo(arm, [ts[0],ts[1],zO], ctx, gen, {tag:side+' overTray', Z:Math.max(zC1h,zO), dir:dir});
    await _flipArmTo(arm, ts, ctx, gen, {tag:side+' place', Z:zO, dir:dir});
    ctx.carry=null;
    g.position.set(s[0],s[1],s[2]); g.quaternion.copy(qFlip);
    g.updateMatrixWorld(true);
    CARRY.delete(g);
    if(g.userData) delete g.userData._rel;
    lastSlot=s; lastPark=[ts[0],ts[1],zO];
    FLIPLOAD.done[side]=i+1;
    if(gen!==FLIPLOAD.tok || !FLIPLOAD.on) throw {cancel:true};
    statEl.textContent='上料翻面 · R '+FLIPLOAD.done.R+'/'+FLIPLOAD.total.R
      +' · L '+FLIPLOAD.done.L+'/'+FLIPLOAD.total.L
      +' · 吸盘放上翻转电机(θ0) → 翻180°(167ms) → 吸盘再吸起 → 前 tray · 每步抬'+LIFT5+'mm';
    try{ refreshCnt(); }catch(e){}
    draw();
  }
  // 空手停在 tray 上方 5cm
  if(lastPark) await _flipArmTo(arm, lastPark, ctx, gen, {tag:side+' park', Z:lastPark[2], dir:dir});
}
/* ── ② 上料: 后灰桌红色拉环方盘 → 前黄桌 tray 空槽 (不翻转, 直入; 全轨迹物理避障) ──
   分区: 右臂用 GR_tab0(y=50) → R_tray1 低 y 槽; 左臂用 GR_tab1(y=450) → L_tray1 高 y 槽.
   轨迹: 当前位 → 垂直抬到 Z_RED → 绕基座圆弧水平 → 垂直下降到件/槽; 不穿桌、不瞬移. */
const REDLOAD={on:false, tok:0, done:{R:0,L:0}, total:{R:0,L:0}, note:''};
let LAST_LOAD_KIND='red';   // 最近一次上料类型: red=②红环直入 / green=⑦绿环翻转; 安全通道/引力坑跟随它显示前后运动
let CORR_SIDE=null;         // 安全通道跟随的机械臂侧: 每件开始时定一次, 一件动作内不再重算
function _redSrcSlots(side, ring){
  ring=ring||'red';
  const single=!!(D.tray && D.tray.single);
  /* 灰桌只剩中间两盘 GR_tab0(y=50)/GR_tab1(y=450); 红/绿/黄共用这两个盘位 (颜色由换盘轮换) */
  const cfg = side==='R'
    ? {panId:'GR_tab0', trayId:'R_tray1', y0:50,  dirSource:'cw',  dirTray:'ccw'}
    : {panId:'GR_tab1', trayId:'L_tray1', y0:450, dirSource:(ring==='green'?'cw':'ccw'), dirTray:'cw'};
  let src=_visionPanSrc(side, ring, cfg);
  const _visionUsed=(src!==null);
  if(src===null){
    src=[];
    const mods=(D.pan&&D.pan.mods?D.pan.mods:[]).filter(m=>m.ring===ring);
    mods.forEach(m=>{
      const g=MODBY_ID[m.id]; if(!g || !g.visible) return;
      const p=wpos(g);
      const _gcxR=(D.table_gray&&D.table_gray.pos_mm?D.table_gray.pos_mm[0]:-660);
      if(Math.abs(p[0]-_gcxR)>25 || Math.abs(p[1]-cfg.y0)>175 || p[2]<12 || p[2]>75) return;
      src.push({m:m, mesh:g, xyz:p.slice()});
    });
    src.sort((a,b)=>a.xyz[1]-b.xyz[1]);   // 按实际世界 y 从近端到远端 (换盘后新满盘的 k 顺序一致)
  }
  const sp=D.tray.spec;
  const vo=(_visionUsed && VISION_RESULT && VISION_RESULT.occ && VISION_RESULT.occ[side]) || null;
  const occ=trayOccupancy(), o=vo||occ[side];
  /* 选空槽: 视觉占用掩码 ∩ 几何占用掩码 都空才算空 (前视 ringF 会因排间遮挡漏检后排件,
     只信视觉会把新件叠到已有件上; 几何 trayOccupancy 兜底) */
  let _maskOcc=Number((o&&o.mask)||0);
  try{ _maskOcc |= Number((occ[side]&&occ[side].mask)||0); }catch(e){}
  const slots=[];
  if(o && TRAYBY_ID[cfg.trayId]){
    for(let r=0;r<sp.nX;r++) for(let c=0;c<sp.nY;c++){
      const bit=(1<<(r*sp.nY+c));
      if(singleTraySlotOk(side,[r,c])===false) continue;
      if(_maskOcc & bit) continue;
      const p=traySlotWorld(cfg.trayId,[r,c]); if(!p || p[0]>(single?860:700)) continue;
      slots.push({rc:[r,c], xyz:p});
    }
  }
  slots.sort((a,b)=> side==='R'
    ? (a.xyz[1]-b.xyz[1] || a.xyz[0]-b.xyz[0])
    : (b.xyz[1]-a.xyz[1] || b.xyz[0]-a.xyz[0]));
  return {cfg:cfg, src:src, slots:slots, trayId:cfg.trayId, ring:ring,
          vision:!!(_visionUsed && VISION_RESULT), vision_stats:(VISION_RESULT&&VISION_RESULT.stats)||null};
}
async function _ee4PitchTo(arm, p, ctx, gen, dur){
  if(!arm || !arm.setPitch) return;
  dur=Math.max(280, Number(dur)||280);
  const a=(arm.pitch!=null)?arm.pitch:35;
  p=Math.max(24.0,Math.min(40.0,+p));
  if(Math.abs(p-a)<0.02){ arm.setPitch(p); return; }
  const dz=(ctx&&ctx.cupOff)||0;
  await _armAnim(gen, dur||280, (e,t)=>{
    arm.setPitch(a+(p-a)*t);
    const tc=arm.tcp;
    if(tc && ctx && ctx.carryMany && ctx.carryMany.length)
      _carryApply(ctx, {x:tc[0],y:tc[1],z:tc[2]}, dz, null, 1);
    draw();
  }, (ctx&&ctx.side));
  arm.setPitch(p);
  const tc=arm.tcp;
  if(tc && ctx && ctx.carryMany && ctx.carryMany.length){
    _carryApply(ctx, {x:tc[0],y:tc[1],z:tc[2]}, dz, null, 1);
    ctx.carryMany.forEach(cm=>cm.mesh&&cm.mesh.updateMatrixWorld(true));
  }
  draw();
}
/* 左手 ee4 4 吸盘批量: 源方盘里连续 4 件 (等距) + 前 tray 同一排连续 4 个空槽 (等距) */
function _red4Batches(src, slots){
  const PMIN=24.0, PMAX=40.0;
  const rem=src.slice().sort((a,b)=>a.xyz[1]-b.xyz[1]);
  const used=new Set(), out=[];
  while(rem.length>=4){
    let wi=-1, wp=0;
    for(let i=0;i+3<rem.length;i++){
      const ys=[rem[i].xyz[1],rem[i+1].xyz[1],rem[i+2].xyz[1],rem[i+3].xyz[1]];
      const gp=[ys[1]-ys[0],ys[2]-ys[1],ys[3]-ys[2]];
      const p=(gp[0]+gp[1]+gp[2])/3;
      if(p<PMIN-0.2||p>PMAX+0.2) continue;
      if(gp.every(v=>Math.abs(v-p)<=1.0)){ wi=i; wp=p; break; }
    }
    if(wi<0) break;
    let best=null;
    const rows={};
    slots.forEach(s=>{ if(used.has(s)||!s.rc) return; const r=s.rc[0]; (rows[r]=rows[r]||[]).push(s); });
    Object.keys(rows).map(Number).sort((a,b)=>a-b).forEach(r=>{
      const arr=rows[r].filter(s=>!used.has(s)).sort((a,b)=>a.rc[1]-b.rc[1]);
      for(let j=0;j+3<arr.length;j++){
        const cols=[arr[j],arr[j+1],arr[j+2],arr[j+3]];
        if(!(cols[1].rc[1]===cols[0].rc[1]+1 && cols[2].rc[1]===cols[0].rc[1]+2 && cols[3].rc[1]===cols[0].rc[1]+3)) continue;
        const sy=cols.map(s=>s.xyz[1]);
        const gp=[sy[1]-sy[0],sy[2]-sy[1],sy[3]-sy[2]];
        const pp=(gp[0]+gp[1]+gp[2])/3;
        if(pp<PMIN-0.2||pp>PMAX+0.2) continue;
        if(!gp.every(v=>Math.abs(v-pp)<=1.0)) continue;
        if(!best || (sy[0]+sy[3])>(best.sy[0]+best.sy[3])) best={cols:cols.slice(),p:pp,sy:sy};
      }
    });
    if(!best) break;
    const items=rem.slice(wi,wi+4).slice();
    out.push({items:items, slots:best.cols, pitchSrc:wp, pitchDst:best.p});
    items.forEach(it=>{ const k=rem.indexOf(it); if(k>=0) rem.splice(k,1); });
    best.cols.forEach(s=>used.add(s));
  }
  return out;
}
const _EE4_KS=[-1.5,-0.5,0.5,1.5];
/* 服务端 alt_plan 返回的规划项 → 页面现有 mesh (按 mid 或世界坐标匹配) */
function _srvMapItem(info, pc){
  const src=(info&&info.src)||[];
  const mid=pc&&pc.mid;
  let it=mid ? src.find(x=>x.m&&x.m.id===mid) : null;
  if(!it && pc && pc.xyz){
    it=src.find(x=>Math.abs(x.xyz[0]-pc.xyz[0])<0.5 && Math.abs(x.xyz[1]-pc.xyz[1])<0.5 && Math.abs(x.xyz[2]-pc.xyz[2])<0.5) || null;
  }
  return it ? Object.assign({}, it, {xyz:(pc.xyz||it.xyz).slice()}) : null;
}
function _srvBatches(info, srvSide){
  if(!srvSide || !Array.isArray(srvSide.batches)) return null;
  const out=[];
  for(const bb of srvSide.batches){
    const its=(bb.items||[]).map(pc=>_srvMapItem(info,pc)).filter(Boolean);
    const sls=(bb.slots||[]).map(sl=>({rc:sl.rc.slice(), xyz:sl.xyz.slice(), id:(info.trayId||sl.id)}));
    if(its.length!==4 || sls.length!==4) continue;
    out.push({items:its, slots:sls, pitchSrc:bb.pitch_src, pitchDst:bb.pitch_dst, wps:bb.waypoints||null});
  }
  return out;
}
function _srvPieces(info, srvSide){
  if(!srvSide || !Array.isArray(srvSide.pieces)) return null;
  const out=[];
  for(const pc of srvSide.pieces){
    const im=Object.assign({}, pc.item||{}, {mid:(pc.item&&pc.item.mid)||null, xyz:(pc.item&&pc.item.xyz)||null});
    const it=_srvMapItem(info, im);
    if(!it) continue;
    out.push({item:it, slot:{rc:(pc.slot&&pc.slot.rc||[0,0]).slice(),
      xyz:(pc.slot&&pc.slot.xyz||[0,0,0]).slice(), id:(info.trayId||(pc.slot&&pc.slot.id))},
      wps:pc.waypoints||null});
  }
  return out;
}
async function _redSideRun4L(side, gen, limit, info, srvSide){
  info=info||_redSrcSlots(side);
  let batches=_srvBatches(info, srvSide);
  if(batches==null) batches=_red4Batches(info.src, info.slots);
  if(limit!=null && limit>0){
    const mb=Math.max(1,Math.floor(+limit/4));
    if(batches.length>mb) batches=batches.slice(0,mb);
  }
  const total=batches.length*4;
  REDLOAD.total[side]=total; REDLOAD.done[side]=0;
  if(!total) return;
  const arm=ARMS[side]; if(!arm) throw new Error(side+' 缺少机械臂');
  if(!arm.ee4) throw new Error(side+' 缺少 ee4 4吸盘模型');
  const H=(D.module&&D.module.H)||10;
  const MOUTH=Math.abs(arm.mouth||95.6), CUP=MOUTH+H/2;
  const ctx={side:side, arm:arm, carry:null, carryMany:[], cupOff:CUP};
  const cr=(info.ring==='yellow'?'red':(info.ring||'red'));
  const dSrc=info.cfg.dirSource, dTray=info.cfg.dirTray;
  let done=0, lastCenter=null, lastHigh=null;
  for(let bi=0; bi<batches.length; bi++){
    if(gen!==REDLOAD.tok || !REDLOAD.on) throw {cancel:true};
    const b=batches[bi];
    const items=b.items.slice().sort((a,c)=>a.xyz[1]-c.xyz[1]);
    const slots=b.slots.slice().sort((a,c)=>a.xyz[1]-c.xyz[1]);
    const cx=items.reduce((s,it)=>s+it.xyz[0],0)/4;
    const cy=items.reduce((s,it)=>s+it.xyz[1],0)/4;
    const cz=items.reduce((s,it)=>s+it.xyz[2],0)/4;
    const dx=slots.reduce((s,it)=>s+it.xyz[0],0)/4;
    const dy=slots.reduce((s,it)=>s+it.xyz[1],0)/4;
    const dz=slots.reduce((s,it)=>s+it.xyz[2],0)/4;
    const pSrc=b.pitchSrc, pDst=b.pitchDst;
    const wt=b.wps||null;
    let zP=cz+CUP, zL=zP+LIFT5, zS=dz+CUP, zO=zS+LIFT5;
    if(wt && wt.pick4 && wt.lift4 && wt.place4 && wt.over4){
      zP=wt.pick4[2]; zL=wt.lift4[2]; zS=wt.place4[2]; zO=wt.over4[2];
    }
    /* 左/右 4 吸盘从后灰桌方盘横移到前 tray 会绕过基座, 低高度会直接穿过翻转电机
       (flipN x=91,y=980 / flipS x=91,y=-489, 叉轴 z=200); 转场水平段抬到 Z_RED=380 越过翻转电机,
       取/放仍是 50mm 局部抬升, 只在绕行时升高。 */
    const HOP4_Z=wt && wt.hop_z ? wt.hop_z : Math.max(zL, (PHYS.Z_RED||380));
    if(pSrc<24.0||pSrc>40.0||pDst<24.0||pDst>40.0)
      throw new Error('ee4 间距超出范围 '+pSrc.toFixed(2)+'→'+pDst.toFixed(2));
    /* 动作序列规划服务化: /space/plan/task_plan mode=action_seq (seq=red_ee4)。
       4 件批次的 pitch/pick4/lift4/over4/place4/retreat4(+末批 park4) 顺序由服务端给定。 */
    try{
      const _ap={cup:CUP, pitch_src:pSrc, pitch_dst:pDst,
        dir_src:dSrc, dir_tray:dTray, piece_ring:cr, done_base:done,
        hop4_z:HOP4_Z, park:(bi===batches.length-1),
        waypoints:(wt && wt.pick4 && wt.lift4 && wt.place4 && wt.over4)?{
          pick4:wt.pick4, lift4:wt.lift4, over4:wt.over4,
          place4:wt.place4, retreat4:wt.retreat4, hop_z:HOP4_Z}:null};
      if(await _tryActionSeq('red_ee4', _ap, ctx, arm, gen,
          items, slots, items.map(it=>it.mesh))){
        lastCenter=[dx,dy,dz]; lastHigh=null; done+=4; REDLOAD.done[side]=done;
        try{ statEl.textContent='上料('+(info.ring==='green'?'绿色拉环':(info.ring==='yellow'?'黄色拉环':'红色拉环'))+' · 左 ee4 4吸盘) · R '+REDLOAD.done.R+'/'+REDLOAD.total.R
          +' · L '+REDLOAD.done.L+'/'+REDLOAD.total.L
          +' · 第 '+(bi+1)+'/'+batches.length+' 批 · 4 杯间距 '+pSrc.toFixed(2)+'→'+pDst.toFixed(2)+' mm · 每步抬'+LIFT5+'mm'; }catch(e){}
        try{ refreshCnt(); }catch(e){}
        draw();
        continue;
      }
    }catch(e){ throw e; }
    ctx.movingId=null;
    ctx.piece={side:side, ring:cr, src:[cx,cy,cz], dst:[dx,dy,dz], movingId:null};
    _corrPieceStart(ctx.piece);
    const qs=items.map(it=>it.mesh.getWorldQuaternion(new THREE.Quaternion()));
    /* 本轮 4 件批次: 先在服务端一次规划好 pick4/lift4/over4/place4/retreat4 的 qs, 页面只回放 */
    try{
      await _preplanRound(arm, ctx, gen, [
        {tag:side+' pick4',    target:[cx,cy,zP], Z:HOP4_Z, dir:dSrc,  carry:false},
        {tag:side+' lift4',    target:[cx,cy,zL], Z:zL,     dir:dSrc,  carry:true},
        {tag:side+' over4',    target:[dx,dy,zO], Z:HOP4_Z, dir:dTray, carry:true},
        {tag:side+' place4',   target:[dx,dy,zS], Z:zO,     dir:dTray, carry:true},
        {tag:side+' retreat4', target:[dx,dy,zO], Z:zO,     dir:dTray, carry:true},
        ...(bi===batches.length-1 ? [{tag:side+' park4', target:[dx,dy,zO], Z:zO, dir:dTray, carry:true}] : [])
      ], items.map(it=>it.mesh));
    }catch(e){}
    /* ① 高位先把 4 杯间距调到方盘 4 件间距 → 垂直下降到 4 件上表面 (上方只抬 5cm) */
    await _ee4PitchTo(arm, pSrc, ctx, gen, 220);
    await _flipArmTo(arm, [cx,cy,zP], ctx, gen, {tag:side+' pick4', Z:HOP4_Z, dir:dSrc});
    ctx.carry=null; ctx.carryMany=[];
    items.forEach((it,i)=>{
      const g=it.mesh;
      if(g.parent!==scene) scene.attach(g);
      if(g.userData) delete g.userData._rel;
      CARRY.add(g);
      ctx.carryMany.push({mesh:g, k:_EE4_KS[i]});
    });
    { const tc=arm.tcp; _carryApply(ctx,{x:tc[0],y:tc[1],z:tc[2]},CUP,null,1);
      ctx.carryMany.forEach(cm=>cm.mesh.updateMatrixWorld(true)); }
    /* ② 抬升 5cm → 把 4 杯间距从方盘间距调到 tray 槽距 (4 件一起变间距) */
    await _flipArmTo(arm, [cx,cy,zL], ctx, gen, {tag:side+' lift4', Z:zL, dir:dSrc});
    await _ee4PitchTo(arm, pDst, ctx, gen, 320);
    /* ③ 带 4 件绕过基座到 tray 4 连空槽正上方(+5cm) → 垂直下降一起放下 */
    await _flipArmTo(arm, [dx,dy,zO], ctx, gen, {tag:side+' over4', Z:HOP4_Z, dir:dTray});
    await _flipArmTo(arm, [dx,dy,zS], ctx, gen, {tag:side+' place4', Z:zO, dir:dTray});
    slots.forEach((sl,i)=>{
      const g=items[i].mesh;
      CARRY.delete(g);
      g.position.set(sl.xyz[0], sl.xyz[1], sl.xyz[2]);
      g.quaternion.copy(qs[i]);
      g.updateMatrixWorld(true);
      if(g.userData) delete g.userData._rel;
    });
    ctx.carryMany=[]; lastCenter=[dx,dy,dz]; lastHigh=[dx,dy,zO];
    done+=4; REDLOAD.done[side]=done;
    if(gen!==REDLOAD.tok || !REDLOAD.on) throw {cancel:true};
    statEl.textContent='上料('+(info.ring==='green'?'绿色拉环':(info.ring==='yellow'?'黄色拉环':'红色拉环'))+' · 左 ee4 4吸盘) · R '+REDLOAD.done.R+'/'+REDLOAD.total.R
      +' · L '+REDLOAD.done.L+'/'+REDLOAD.total.L
      +' · 第 '+(bi+1)+'/'+batches.length+' 批 · 4 杯间距 '+pSrc.toFixed(2)+'→'+pDst.toFixed(2)+' mm · 每步抬'+LIFT5+'mm';
    try{ refreshCnt(); }catch(e){}
    draw();
    /* 空杯抬回 5cm 高度, 准备下一批 */
    await _flipArmTo(arm, [dx,dy,zO], ctx, gen, {tag:side+' retreat4', Z:zO, dir:dTray});
  }
  if(lastHigh) await _flipArmTo(arm, lastHigh, ctx, gen, {tag:side+' park4', Z:lastHigh[2], dir:dTray});
}
/* 左手 ee4 绿环翻面 (4 吸盘一次取 4 件, 不暂存 tray):
   ① 4 吸盘吸住 4 件绿色拉环 → 直接移到左手双面翻转电机 flipN 上方
   ② 外侧 2 件 (4 杯间距 40mm, 前后两杯相距 120mm) 分别放 flipN 前叉(+X)/后叉(−X)
      → θ 0→180° 翻面 → 此时 4 杯空出 2 个 → 依次把翻好的 2 件吸起 (回到空出的外侧两杯)
   ③ 继续把里侧 2 件分别放前/后叉 → θ 0→180° 翻面 → 吸起 (回到里侧两杯)
   ④ 4 件全部翻好面后, 一起移到 tray 4 连槽上方 → 4 杯间距调到槽距 → 一起放入 tray */
async function _greenFlip4L(side, gen, info, srvSide){
  const arm=ARMS[side], unit=_flipUnit('flipN');
  if(!arm || !arm.ee4) throw new Error(side+' 缺少 ee4 4吸盘模型');
  if(!unit) throw new Error(side+' 缺少左手翻转电机 flipN');
  if(!unit.dual || !unit.clampRear) throw new Error('flipN 缺少前后双面翻转夹爪');
  const bl=(_srvBatches(info, srvSide)||_red4Batches(info.src, info.slots));
  if(!bl.length) return 0;
  const b=bl[0];
  const items=b.items.slice().sort((a,c)=>a.xyz[1]-c.xyz[1]);
  const slots=b.slots.slice().sort((a,c)=>a.xyz[1]-c.xyz[1]);
  if(items.length<4 || slots.length<4) return 0;
  const pSrc=b.pitchSrc, pDst=b.pitchDst;
  if(pSrc<24.0||pSrc>40.0||pDst<24.0||pDst>40.0)
    throw new Error('ee4 间距超出范围 '+pSrc.toFixed(2)+'→'+pDst.toFixed(2));
  const H=(D.module&&D.module.H)||10;
  const MOUTH=Math.abs(arm.mouth||95.6), CUP=MOUTH+H/2;
  const dirSrc='ccw', dirTray='cw';
  const ctx={side:side, arm:arm, carry:null, carryMany:[], cupOff:CUP};
  const zAt=(z)=>{ const tz=(arm.tcp&&arm.tcp.length>2)?arm.tcp[2]:0; return Math.max(z, tz); };
  const S=slots.map(sl=>sl.xyz);
  const cx=items.reduce((s,it)=>s+it.xyz[0],0)/4, cy=items.reduce((s,it)=>s+it.xyz[1],0)/4, cz=items.reduce((s,it)=>s+it.xyz[2],0)/4;
  const dx=slots.reduce((s,sl)=>s+sl.xyz[0],0)/4, dy=slots.reduce((s,sl)=>s+sl.xyz[1],0)/4, dz=slots.reduce((s,sl)=>s+sl.xyz[2],0)/4;
  const zP=cz+CUP, zL=zP+LIFT5, zS=dz+CUP, zO=zS+LIFT5;
  const cf=_flipClampWorld(unit,0), crr=_flipClampRearWorld(unit);
  const PCL=40.0;
  const takeOut=(g)=>{ ctx.carryMany=ctx.carryMany.filter(cm=>cm.mesh!==g); CARRY.delete(g); };
  const applyNow=()=>{ const tc=arm.tcp; _carryApply(ctx,{x:tc[0],y:tc[1],z:tc[2]},CUP,null,1);
    ctx.carryMany.forEach(cm=>cm.mesh&&cm.mesh.updateMatrixWorld(true)); };
  const stepStatus=(msg)=>{ try{ statEl.textContent='教师·绿色翻面 · 左 ee4 4吸盘 · '+msg; }catch(e){} };
  FLIPLOAD.total[side]=4; FLIPLOAD.done[side]=0;
  ctx._unit=unit;
  /* 动作序列规划服务化: /space/plan/task_plan mode=action_seq (seq=green_ee4)。
     左 ee4 4件翻面复杂序列（上叉/翻面/吸回/再翻/一起放）由服务端生成 actions, 页面只执行。 */
  try{
    const _cf=_flipClampWorld(unit,0), _crr=_flipClampRearWorld(unit);
    const _ap={cup:CUP, pitch_src:pSrc, pitch_dst:pDst,
      clamp_front:_cf, clamp_rear:_crr,
      unit_id:(unit.id||'flipN'), clamp_x:unit.clampX,
      unit_theta:unit.theta, default_theta:unit.defaultTheta};
    if(await _tryActionSeq('green_ee4', _ap, ctx, arm, gen,
        items, slots, items.map(it=>it.mesh))) return 4;
  }catch(e){ throw e; }
  unit.clamp.visible=false; unit.clampRear.visible=false;
  if(Math.abs(unit.theta)>0.5) await _flipTheta(unit, unit.theta, 0, 500, gen);
  ctx.piece={side:side, ring:'green', src:[cx,cy,cz], dst:[dx,dy,dz], movingId:null};
  _corrPieceStart(ctx.piece);
  /* ① 高位调 4 杯间距到方盘 4 件间距 → 垂直下降吸住 4 件 → 抬 5cm */
  try{
    await _preplanRound(arm, ctx, gen, [
      {tag:side+' green pick4 high', target:[cx,cy,zL], Z:430, carry:false},
      {tag:side+' green pick4',      target:[cx,cy,zP], Z:430, carry:false},
      {tag:side+' green lift4',      target:[cx,cy,zL], Z:430, carry:true}
    ], items.map(it=>it.mesh));
  }catch(e){}
  stepStatus('吸 4 件绿色拉环 (取件间距 '+pSrc.toFixed(2)+'mm) …');
  await _ee4PitchTo(arm, pSrc, ctx, gen, 220);
  await _flipArmTo(arm, [cx,cy,zL], ctx, gen, {tag:side+' green pick4 high', Z:430});
  await _flipArmTo(arm, [cx,cy,zP], ctx, gen, {tag:side+' green pick4', Z:430});
  ctx.carry=null; ctx.carryMany=[];
  items.forEach((it,i)=>{
    const g=it.mesh;
    if(g.parent!==scene) scene.attach(g);
    if(g.userData) delete g.userData._rel;
    CARRY.add(g);
    ctx.carryMany.push({mesh:g, k:_EE4_KS[i]});
  });
  applyNow();
  await _flipArmTo(arm, [cx,cy,zL], ctx, gen, {tag:side+' green lift4', Z:430});
  /* ② 4 件直接移 flipN 上方, 4 杯间距拉开到 40mm (相邻/对角杯避开叉指), 先放外侧 2 件上前/后叉 */
  stepStatus('吸住 4 件 → 移到左手翻转电机 flipN 上方, 先翻 2 件 …');
  await _ee4PitchTo(arm, PCL, ctx, gen, 260);
  const toClamp=async(g,k,center,localX,tag)=>{
    const tp=[center[0], center[1]-k*PCL, center[2]+CUP], zH=tp[2]+LIFT5;
    await _flipArmTo(arm, tp, ctx, gen, {tag:side+' '+tag+' toClamp', Z:430});
    takeOut(g);
    unit.fork.attach(g);
    g.position.set(localX,0,0);
    g.quaternion.identity();
    g.updateMatrixWorld(true);
    await _flipArmTo(arm, [tp[0],tp[1],zH], ctx, gen, {tag:side+' '+tag+' retract', Z:430});
  };
  const fromClamp=async(g,k,center,tag)=>{
    const tp=[center[0], center[1]-k*PCL, center[2]+CUP], zH=tp[2]+LIFT5;
    await _flipArmTo(arm, tp, ctx, gen, {tag:side+' '+tag+' pickClamp', Z:430});
    if(g.parent!==scene) scene.attach(g);
    if(g.userData) delete g.userData._rel;
    CARRY.add(g); ctx.carryMany.push({mesh:g, k:k});
    await _flipArmTo(arm, [tp[0],tp[1],zH], ctx, gen, {tag:side+' '+tag+' liftClamp', Z:430});
  };
  const tpOf=(center,k)=>[center[0], center[1]-k*PCL, center[2]+CUP];
  const tpA=tpOf(cf,-1.5), tpD=tpOf(crr,1.5), tpB=tpOf(cf,-0.5), tpC=tpOf(crr,0.5);
  try{
    await _preplanRound(arm, ctx, gen, [
      {tag:side+' g1 front a toClamp', target:tpA, Z:430, carry:true},
      {tag:side+' g1 front a retract', target:[tpA[0],tpA[1],tpA[2]+LIFT5], Z:430, carry:true},
      {tag:side+' g1 rear d toClamp',  target:tpD, Z:430, carry:true},
      {tag:side+' g1 rear d retract',  target:[tpD[0],tpD[1],tpD[2]+LIFT5], Z:430, carry:true}
    ], items.map(it=>it.mesh));
  }catch(e){}
  await toClamp(items[0].mesh, -1.5, cf,  unit.clampX, 'g1 front a');   /* 外侧 2 件: 前叉 */
  await toClamp(items[3].mesh,  1.5, crr,-unit.clampX, 'g1 rear d');    /* 后叉 */
  try{ if(window.__TAKT_STEP) window.__TAKT_STEP(side,'flip'); }catch(e){}
  await _flipTheta(unit, 0, 180, 500, gen);
  /* ③ 4 杯空出 2 个 → 翻好的 2 件依次吸回空出的外侧两杯 (里侧 2 件仍吸在另两杯上) */
  try{
    await _preplanRound(arm, ctx, gen, [
      {tag:side+' g1 pick a pickClamp', target:tpA, Z:430, carry:true},
      {tag:side+' g1 pick a liftClamp', target:[tpA[0],tpA[1],tpA[2]+LIFT5], Z:430, carry:true},
      {tag:side+' g1 pick d pickClamp', target:tpD, Z:430, carry:true},
      {tag:side+' g1 pick d liftClamp', target:[tpD[0],tpD[1],tpD[2]+LIFT5], Z:430, carry:true}
    ], items.map(it=>it.mesh));
  }catch(e){}
  stepStatus('翻好 2 件 → 空出的 2 杯依次吸起这 2 件 → 再翻另 2 件 …');
  await fromClamp(items[0].mesh, -1.5, cf,  'g1 pick a');
  await fromClamp(items[3].mesh,  1.5, crr, 'g1 pick d');
  FLIPLOAD.done[side]=2;
  /* ④ 空叉回 0°; 把里侧 2 件放前/后叉 → 翻 180° → 再吸起 */
  await _flipTheta(unit, 180, 0, 500, gen);
  try{
    await _preplanRound(arm, ctx, gen, [
      {tag:side+' g2 front b toClamp', target:tpB, Z:430, carry:true},
      {tag:side+' g2 front b retract', target:[tpB[0],tpB[1],tpB[2]+LIFT5], Z:430, carry:true},
      {tag:side+' g2 rear c toClamp',  target:tpC, Z:430, carry:true},
      {tag:side+' g2 rear c retract',  target:[tpC[0],tpC[1],tpC[2]+LIFT5], Z:430, carry:true}
    ], items.map(it=>it.mesh));
  }catch(e){}
  await toClamp(items[1].mesh, -0.5, cf,  unit.clampX, 'g2 front b');
  await toClamp(items[2].mesh,  0.5, crr,-unit.clampX, 'g2 rear c');
  try{ if(window.__TAKT_STEP) window.__TAKT_STEP(side,'flip'); }catch(e){}
  await _flipTheta(unit, 0, 180, 500, gen);
  try{
    await _preplanRound(arm, ctx, gen, [
      {tag:side+' g2 pick b pickClamp', target:tpB, Z:430, carry:true},
      {tag:side+' g2 pick b liftClamp', target:[tpB[0],tpB[1],tpB[2]+LIFT5], Z:430, carry:true},
      {tag:side+' g2 pick c pickClamp', target:tpC, Z:430, carry:true},
      {tag:side+' g2 pick c liftClamp', target:[tpC[0],tpC[1],tpC[2]+LIFT5], Z:430, carry:true}
    ], items.map(it=>it.mesh));
  }catch(e){}
  await fromClamp(items[1].mesh, -0.5, cf,  'g2 pick b');
  await fromClamp(items[2].mesh,  0.5, crr, 'g2 pick c');
  FLIPLOAD.done[side]=4;
  if(Math.abs(unit.theta-unit.defaultTheta)>0.5) await _flipTheta(unit, unit.theta, unit.defaultTheta, 420, gen);
  /* ⑤ 4 件全部翻好 → 一起移到 tray 4 连槽上方, 4 杯间距调到槽距 → 一起放入 */
  try{
    await _preplanRound(arm, ctx, gen, [
      {tag:side+' green over4',    target:[dx,dy,zO], Z:430, carry:true},
      {tag:side+' green place4',   target:[dx,dy,zS], Z:430, carry:true},
      {tag:side+' green retreat4', target:[dx,dy,zO], Z:430, carry:true}
    ], items.map(it=>it.mesh));
  }catch(e){}
  stepStatus('4 件都翻好 → 一起移到 tray 4 连槽 → 一起放入 …');
  await _ee4PitchTo(arm, pDst, ctx, gen, 300);
  await _flipArmTo(arm, [dx,dy,zO], ctx, gen, {tag:side+' green over4', Z:430});
  await _flipArmTo(arm, [dx,dy,zS], ctx, gen, {tag:side+' green place4', Z:430});
  const qEnd=items.map(it=>it.mesh.getWorldQuaternion(new THREE.Quaternion()));
  items.forEach((it,i)=>{
    const g=it.mesh; takeOut(g);
    g.position.set(S[i][0], S[i][1], S[i][2]);
    g.quaternion.copy(qEnd[i]);
    g.updateMatrixWorld(true);
    if(g.userData) delete g.userData._rel;
  });
  ctx.carryMany=[]; ctx.carry=null;
  await _flipArmTo(arm, [dx,dy,zO], ctx, gen, {tag:side+' green retreat4', Z:430});
  statEl.textContent='教师·绿色翻面完成 · 左 ee4 4吸盘: 4 件 → 先上 flipN 前/后叉翻 2 件并吸回 → 再翻另 2 件 → 4 件一起放 tray 4 槽';
  try{ refreshCnt(); }catch(e){}
  draw();
  return 4;
}
async function _redSideRun(side, gen, limit, infoArg, srvSide){
  const info=infoArg||_redSrcSlots(side);
  let src=info.src, slots=info.slots;
  if(srvSide){
    const sp=_srvPieces(info, srvSide);
    if(sp!=null){ src=sp.map(p=>p.item); slots=sp.map(p=>p.slot); }
  }
  const n=Math.min(src.length, slots.length, (limit!=null&&limit>0)?limit:1e9);
  REDLOAD.total[side]=n; REDLOAD.done[side]=0;
  if(!n) return;
  const arm=ARMS[side]; if(!arm) throw new Error(side+' 缺少机械臂');
  const H=(D.module&&D.module.H)||10;
  const MOUTH=Math.abs(arm.mouth||81.6);
  const IS_THIN=!!(arm._tool && arm._tool.type==='thin');
  /* 薄片夹爪不是吸盘: 刀片夹模块两侧; 刀片覆盖模块全高, 刀尖与模块底面齐平 (放 tray 时贴台面不下穿)
     → 模块中心在 TCP 下方 (MOUTH - H/2) = 72 - 5 = 67mm */
  const CUP=IS_THIN ? Math.max(0, MOUTH - H/2) : (MOUTH+H/2);
  const ctx={side:side, arm:arm, carry:null, cupOff:CUP, thin:IS_THIN};
  const cr=(info.ring==='yellow'?'red':(info.ring||'red'));
  const dSrc=info.cfg.dirSource, dTray=info.cfg.dirTray;
  /* 左臂薄片夹转场 (approach/retreat) 也抬到 Z_RED。
     右臂只在 overRed 大回环转场抬到 Z_RED 越过 flipS 低座/轴毂; approach/retreat 仍用低位,
     避免右臂从 home 高处绕到红盘时走高位长回退 (4s 超时回退本地会卡)。 */
  const HOP_L_THIN = (IS_THIN && side==='L');
  const HOP_OVER_THIN = IS_THIN;
  const YELLOW_SLOW = (info.ring==='yellow');   // 黄色拉环模块非常紧凑: 接近取件位要慢 (3→2, 先验证抓取成功率)
  const APPROACH_SLOW = YELLOW_SLOW ? 2 : 1;
  /* 动作序列规划服务化: /space/plan/task_plan mode=action_seq (seq=red_single)。
     单件 6 航点 + attach/place 顺序由服务端生成 actions; 服务不可用才走下面本地旧序列。 */
  try{
    const _ap={kind:(info.ring||'red'), piece_ring:cr, cup:CUP, thin:IS_THIN,
      dir_src:dSrc, dir_tray:dTray};
    if(await _tryActionSeq('red_single', _ap, ctx, arm, gen,
        src.slice(0,n), slots.slice(0,n), src.slice(0,n).map(it=>it.mesh))){
      try{ statEl.textContent='上料('+(info.ring==='green'?'绿色拉环':(info.ring==='yellow'?'黄色拉环':'红色拉环'))+'直入) · R '+REDLOAD.done.R+'/'+REDLOAD.total.R
        +' · L '+REDLOAD.done.L+'/'+REDLOAD.total.L
        +' · 后灰桌'+(info.ring==='green'?'绿':(info.ring==='yellow'?'黄':'红'))+'环 → 前 tray (不翻转'+(IS_THIN?' · 薄片夹爪侧夹带散热片模块':'')+') · 每步抬'+LIFT5+'mm'+(HOP_OVER_THIN?' · 薄片夹大回环抬'+(PHYS.Z_RED||380)+'mm绕翻转电机':''); }catch(e){}
      return;
    }
  }catch(e){ throw e; }
  /* 先把整套步骤一次算好并显示在轨迹航点窗口: 每件 6 航点, 按顺序执行, 不跳步不清表
     每步抬升 LIFT5=50mm: 取件上方 50 / 放置上方 50 (相对各自的取/放面高度) */
  const planned=[];
  for(let i=0;i<n;i++){
    const p=src[i].xyz, s=slots[i].xyz;
    const zP=p[2]+CUP, zL=zP+LIFT5, zS=s[2]+CUP, zO=zS+LIFT5;
    const add=(tag,nm,tcp,grip)=>planned.push({tag:side+' '+tag, n:nm, xyz:tcp.slice(),
      tcp_xyz:tcp.slice(), rpy_deg:[180,0,0], grip:grip});
    add('approachRed','approach',[p[0],p[1],HOP_L_THIN?Math.max(zL,(PHYS.Z_RED||380)):zL],0);
    add('pickRed','pickRed',[p[0],p[1],zP],0);
    add('liftRed','lift',[p[0],p[1],zL],1);
    add('overRed','over',[s[0],s[1],zO],1);
    add('placeRed','placeRed',[s[0],s[1],zS],1);
    add('retreatRed','retreat',[s[0],s[1],zO],0);
  }
  try{ if(window.__WP_PRELOAD_LIVE) window.__WP_PRELOAD_LIVE(side, planned, true); }catch(e){}
  /* 先在服务端把本轮所有航点的 qs 一次规划好, 页面只负责按 qs 连续回放 */
  try{
    const _steps=[], _pm=[];
    for(let i=0;i<n && _steps.length<18;i++){
      const p=src[i].xyz, s=slots[i].xyz;
      const zP=p[2]+CUP, zL=zP+LIFT5, zS=s[2]+CUP, zO=zS+LIFT5;
      _pm.push(src[i].mesh);
      _steps.push({tag:side+' approachRed', target:[p[0],p[1],zL], Z:HOP_L_THIN?Math.max(zL,(PHYS.Z_RED||380)):zL, dir:dSrc, carry:false});
      _steps.push({tag:side+' pickRed', target:[p[0],p[1],zP], Z:zL, dir:dSrc, carry:false});
      _steps.push({tag:side+' liftRed', target:[p[0],p[1],zL], Z:zL, dir:dSrc, carry:true});
      _steps.push({tag:side+' overRed', target:[s[0],s[1],zO], Z:HOP_OVER_THIN?Math.max(zO,(PHYS.Z_RED||380)):zO, dir:dTray, carry:true});
      _steps.push({tag:side+' placeRed', target:[s[0],s[1],zS], Z:zO, dir:dTray, carry:true});
      _steps.push({tag:side+' retreatRed', target:[s[0],s[1],zO], Z:HOP_L_THIN?Math.max(zO,(PHYS.Z_RED||380)):zO, dir:dTray, carry:true});
    }
    if(_steps.length) await _preplanRound(arm, ctx, gen, _steps, _pm);
  }catch(e){}
  for(let i=0;i<n;i++){
    if(gen!==REDLOAD.tok || !REDLOAD.on) throw {cancel:true};
    const item=src[i], slot=slots[i], g=item.mesh;
    ctx.movingId=(item.m&&item.m.id)||null;
    const p=item.xyz, s=slot.xyz;
    ctx.piece={side:side, ring:cr, src:p.slice(), dst:s.slice(), movingId:ctx.movingId};
    _corrPieceStart(ctx.piece);       // 每件只规划一次完整通道 (后灰桌→前 tray)
    const qStart=g.getWorldQuaternion(new THREE.Quaternion());
    const zP=p[2]+CUP, zL=zP+LIFT5, zS=s[2]+CUP, zO=zS+LIFT5;
    // ① 按 6 航点顺序: approach 源槽上方(+50) → pickRed 下降吸住 → liftRed 抬起(+50)
    await _flipArmTo(arm, [p[0],p[1],zL], ctx, gen, {tag:side+' approachRed', Z:HOP_L_THIN?Math.max(zL,(PHYS.Z_RED||380)):zL, dir:dSrc, slow:APPROACH_SLOW});
    await _flipArmTo(arm, [p[0],p[1],zP], ctx, gen, {tag:side+' pickRed', Z:zL, dir:dSrc});
    if(g.parent!==scene) scene.attach(g);   // 先脱离方盘(保留世界坐标), 防父级变换甩飞
    ctx.carry=g; CARRY.add(g);
    await _flipArmTo(arm, [p[0],p[1],zL], ctx, gen, {tag:side+' liftRed', Z:zL, dir:dSrc});
    // ② 绕基座 → over 目标槽上方(+50) → placeRed 下降放置 → retreat 抬起退出(+50)
    await _flipArmTo(arm, [s[0],s[1],zO], ctx, gen, {tag:side+' overRed', Z:HOP_OVER_THIN?Math.max(zO,(PHYS.Z_RED||380)):zO, dir:dTray});
    await _flipArmTo(arm, [s[0],s[1],zS], ctx, gen, {tag:side+' placeRed', Z:zO, dir:dTray});
    ctx.carry=null;
    g.position.set(s[0],s[1],s[2]);
    g.quaternion.copy(qStart);
    g.updateMatrixWorld(true);
    CARRY.delete(g);
    if(g.userData) delete g.userData._rel;
    REDLOAD.done[side]=i+1;
    if(gen!==REDLOAD.tok || !REDLOAD.on) throw {cancel:true};
    statEl.textContent='上料('+(info.ring==='green'?'绿色拉环':(info.ring==='yellow'?'黄色拉环':'红色拉环'))+'直入) · R '+REDLOAD.done.R+'/'+REDLOAD.total.R
      +' · L '+REDLOAD.done.L+'/'+REDLOAD.total.L
      +' · 后灰桌'+(info.ring==='green'?'绿':(info.ring==='yellow'?'黄':'红'))+'环 → 前 tray (不翻转'+(IS_THIN?' · 薄片夹爪侧夹带散热片模块':'')+') · 每步抬'+LIFT5+'mm'+(HOP_OVER_THIN?' · 薄片夹大回环抬'+(PHYS.Z_RED||380)+'mm绕翻转电机':'');
    try{ refreshCnt(); }catch(e){}
    draw();
    await _flipArmTo(arm, [s[0],s[1],zO], ctx, gen, {tag:side+' retreatRed', Z:HOP_L_THIN?Math.max(zO,(PHYS.Z_RED||380)):zO, dir:dTray});
  }
}
/* 左手 ee4 单杯取 1 件红色拉环 (教师红/绿交替用): 用内侧 +0.5 杯位, TCP 按 -0.5p 偏置; 不翻转, 直入 tray */
async function _redSideRun1L(side, gen, limit){
  const info=_redSrcSlots(side);
  const src=info.src, slots=info.slots;
  const n=Math.min(src.length, slots.length, (limit!=null&&limit>0)?limit:1);
  REDLOAD.total[side]=n; REDLOAD.done[side]=0;
  if(!n) return;
  const arm=ARMS[side]; if(!arm) throw new Error(side+' 缺少机械臂');
  const H=(D.module&&D.module.H)||10;
  const MOUTH=Math.abs(arm.mouth||95.6), CUP=MOUTH+H/2;
  const CUPK=arm.ee4?-0.5:0;
  const dSrc=info.cfg.dirSource, dTray=info.cfg.dirTray;
  const ctx={side:side, arm:arm, carry:null, carryMany:[], cupOff:CUP, cupK:CUPK};
  for(let i=0;i<n;i++){
    if(gen!==REDLOAD.tok || !REDLOAD.on) throw {cancel:true};
    const item=src[i], slot=slots[i], g=item.mesh;
    ctx.movingId=(item.m&&item.m.id)||null;
    const p=item.xyz, s=slot.xyz;
    const pitch=(arm.pitch!=null)?arm.pitch:35;
    const tcpAt=(q)=>[q[0], q[1]-CUPK*pitch, q[2]+CUP];
    const zP=tcpAt(p)[2], zL=zP+LIFT5, zS=tcpAt(s)[2], zO=zS+LIFT5;
    ctx.piece={side:side, ring:cr, src:p.slice(), dst:s.slice(), movingId:ctx.movingId};
    _corrPieceStart(ctx.piece);
    const qStart=g.getWorldQuaternion(new THREE.Quaternion());
    await _flipArmTo(arm, [p[0],p[1],zL], ctx, gen, {tag:side+' approachRed1', Z:zL, dir:dSrc});
    await _flipArmTo(arm, tcpAt(p), ctx, gen, {tag:side+' pickRed1', Z:zL, dir:dSrc});
    if(g.parent!==scene) scene.attach(g);
    ctx.carry=g; CARRY.add(g);
    await _flipArmTo(arm, [p[0],p[1],zL], ctx, gen, {tag:side+' liftRed1', Z:zL, dir:dSrc});
    await _flipArmTo(arm, [s[0],s[1],zO], ctx, gen, {tag:side+' overRed1', Z:zO, dir:dTray});
    await _flipArmTo(arm, tcpAt(s), ctx, gen, {tag:side+' placeRed1', Z:zO, dir:dTray});
    ctx.carry=null;
    g.position.set(s[0],s[1],s[2]);
    g.quaternion.copy(qStart);
    g.updateMatrixWorld(true);
    CARRY.delete(g);
    if(g.userData) delete g.userData._rel;
    REDLOAD.done[side]=i+1;
    if(gen!==REDLOAD.tok || !REDLOAD.on) throw {cancel:true};
    statEl.textContent='教师交替 · '+(info.ring==='green'?'绿色拉环':(info.ring==='yellow'?'黄色拉环':'红色拉环'))+'单件(左ee4单杯) · R '+REDLOAD.done.R+'/'+REDLOAD.total.R
      +' · L '+REDLOAD.done.L+'/'+REDLOAD.total.L+' · 直入 tray';
    try{ refreshCnt(); }catch(e){}
    draw();
  }
}
async function runRedLoad(opts){
  LAST_LOAD_KIND='red'; CORR_SIDE=null;
  opts=opts||{};
  _MIRROR_HOLD=performance.now();
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动上料'; return; }
  if(FLIPLOAD.on || REDLOAD.on){ statEl.textContent='动作进行中 (再点按钮可停止)'; return; }
  try{ healOverlaps(); }catch(e){}
  const infoR=_redSrcSlots('R'), infoL=_redSrcSlots('L');
  const nR=Math.min(infoR.src.length, infoR.slots.length);
  const lim=(opts.limit!=null)?Math.max(0,+opts.limit|0):0;
  let batchesL=(ARMS.L && ARMS.L.ee4) ? _red4Batches(infoL.src, infoL.slots) : [];
  if(lim>0 && batchesL.length) batchesL=batchesL.slice(0,Math.max(1,Math.floor(lim/4)));
  const nB=batchesL.length;
  const nLsingle=(!(ARMS.L && ARMS.L.ee4)) ? Math.min(infoL.src.length, infoL.slots.length) : 0;
  if(!nR && !nB && !nLsingle){ statEl.textContent='上料: 后灰桌红色拉环方盘里没有可取件 (或前 tray 无空槽/左手方盘凑不出连续4件)'; return; }
  REDLOAD.on=true; REDLOAD.tok++; REDLOAD.done={R:0,L:0}; REDLOAD.total={R:0,L:0}; REDLOAD.err=null;
  PHYS.log=[];
  const gen=REDLOAD.tok;
  statEl.textContent='上料: 后灰桌红环 → 前 tray (右臂单吸盘 + 左臂'+(nB?' ee4 4吸盘批量':'单吸盘逐件')+'; 不翻转, 避障轨迹) …';
  const _psN=(nR?1:0)+(nB?1:0)+(nLsingle&&!nB?1:0);
  if(_psN>1) _armSyncStart(_psN); else window.__ARM_SYNC=null;
  const ps=[];
  if(nR) ps.push(_redSideRun('R', gen, lim));
  if(nB) ps.push(_redSideRun4L('L', gen, lim, infoL));
  else if(nLsingle) ps.push(_redSideRun('L', gen, lim||0));
  try{
    let firstErr=null;
    const rs=await Promise.allSettled(ps.map(p=>p.catch(e=>{
      if(!firstErr){ firstErr=e; REDLOAD.on=false; }   // 一侧失败立即叫停另一侧
      throw e;
    })));
    if(firstErr) throw firstErr;
    if(gen===REDLOAD.tok && REDLOAD.on){
      statEl.textContent='✓ 上料完成 · R '+REDLOAD.done.R+'/'+REDLOAD.total.R
        +' (单吸盘) · L '+REDLOAD.done.L+'/'+REDLOAD.total.L
        +' (ee4 4吸盘, 一次4件) (后灰桌红环直入前 tray; 无碰撞/无瞬移)';
    }
  }catch(e){
    REDLOAD.err=(e&&e.message)||(e&&typeof e==='object'?JSON.stringify(e):String(e));
    window.__LAST_LOAD_ERR=REDLOAD.err;
    if(e && e.cancel){ statEl.textContent='上料已停止'; }
    else { statEl.textContent='上料失败: '+REDLOAD.err; }
  }finally{
    try{ if(window.__ARM_SYNC) window.__ARM_SYNC.release(); }catch(e){}
    window.__ARM_SYNC=null;
    if(gen===REDLOAD.tok) REDLOAD.on=false;
    try{ if(window.__WP_CLEAR_PRELOAD) window.__WP_CLEAR_PRELOAD(); }catch(e){}
    try{ refreshCnt(); }catch(e){}
    draw();
  }
}
window.__REDLOAD=REDLOAD;
window.__runRedLoad=runRedLoad;
window.__runFlipLoad=runFlipLoad;
async function runFlipLoad(opts){
  LAST_LOAD_KIND='green'; CORR_SIDE=null;
  opts=opts||{};
  _MIRROR_HOLD=performance.now();
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动上料翻面'; return; }
  if(FLIPLOAD.on || REDLOAD.on){ statEl.textContent='上料翻面进行中 (再点按钮可停止)'; return; }
  try{ healOverlaps(); }catch(e){}
  const infoR=_flipSrcSlots('R'), infoL=_flipSrcSlots('L');
  const nR=Math.min(infoR.src.length, infoR.slots.length);
  const nL=Math.min(infoL.src.length, infoL.slots.length);
  const lim=(opts.limit!=null)?Math.max(0,+opts.limit|0):0;
  if(!nR && !nL){ statEl.textContent='上料翻面: 后灰桌绿色方盘里没有可取的绿色拉环件 (或前 tray 无空槽)'; return; }
  if(lim){ // 测试钩子: 只做前 lim 件
    if(infoR.src.length>lim) infoR.src.length=lim;
    if(infoL.src.length>lim) infoL.src.length=lim;
  }
  FLIPLOAD.on=true; FLIPLOAD.tok++; FLIPLOAD.lastErr=[]; FLIPLOAD.done={R:0,L:0}; FLIPLOAD.total={R:0,L:0};
  const gen=FLIPLOAD.tok;
  // 隐藏两个电机上常驻的示意件 (真件进入夹爪前, 空叉不该有幻影模块)
  FLIP_UNITS.forEach(u=>{ try{ u.clamp.visible=false; }catch(e){} });
  statEl.textContent='上料翻面: 后灰桌绿环方盘 → 翻转电机(θ 0→180°) → 前 tray …';
  const only=String(opts.side||'').toUpperCase();
  const _psN=(nR && only!=='L'?1:0)+(nL && only!=='R'?1:0);
  if(_psN>1) _armSyncStart(_psN); else window.__ARM_SYNC=null;
  const ps=[];
  if(nR && only!=='L') ps.push(_flipSideRun('R', gen, lim));
  if(nL && only!=='R') ps.push(_flipSideRun('L', gen, lim));
  try{
    let firstErr=null;
    const rs=await Promise.allSettled(ps.map(p=>p.catch(e=>{
      if(!firstErr){ firstErr=e; FLIPLOAD.on=false; }   // 一侧失败立即叫停另一侧
      throw e;
    })));
    if(firstErr) throw firstErr;
    if(gen===FLIPLOAD.tok && FLIPLOAD.on){
      for(const u of FLIP_UNITS){
        if(Math.abs(u.theta-u.defaultTheta)>0.5) await _flipTheta(u, u.theta, u.defaultTheta, 500, gen);
      }
      statEl.textContent='✓ 上料翻面完成 · R '+FLIPLOAD.done.R+'/'+FLIPLOAD.total.R
        +' · L '+FLIPLOAD.done.L+'/'+FLIPLOAD.total.L
        +' (绿环经翻转电机 0→180° 翻到上表面后放入前 tray 空槽)';
    }
  }catch(e){
    const _em=(e&&e.message)||String(e);
    window.__LAST_LOAD_ERR=_em;
    if(e && e.cancel){ statEl.textContent='上料翻面已停止'; }
    else { statEl.textContent='上料翻面失败: '+_em; }
  }finally{
    try{ if(window.__ARM_SYNC) window.__ARM_SYNC.release(); }catch(e){}
    window.__ARM_SYNC=null;
    if(gen===FLIPLOAD.tok) FLIPLOAD.on=false;
    try{ refreshCnt(); }catch(e){}
    draw();
  }
}
/* 教师交替动作: 一次只取 1 件/臂; red=红环直入tray, green=绿环→翻面180°→tray */
async function _ensureToolsFor(kind){
  const want = (kind==='yellow')
    ? {R:'thin', L:'thin'}
    : {R:'single', L:(IS_MARVIN_VARIANT?'ee4':'single')};
  const need=[];
  for(const sd of ['R','L']){
    const fx=TOOLCHANGER.sides&&TOOLCHANGER.sides[sd];
    if(!fx || !fx.bays || !fx.bays.T){ if(want[sd]==='thin') throw new Error(sd+' 侧没有薄片夹爪工位 T'); }
    const cur=(ARMS[sd]&&ARMS[sd]._tool&&ARMS[sd]._tool.type)||'single';
    if(cur!==want[sd]){
      if(want[sd]==='thin' && !(fx&&fx.bays&&fx.bays.T&&fx.bays.T.tool)) throw new Error(sd+' 侧 T 工位没有薄片夹爪');
      need.push(sd);
    }
  }
  if(!need.length) return;
  if(kind==='yellow') statEl.textContent='黄色拉环带散热片顶面无法吸取 → 换薄片夹爪 ('+need.join('/')+') …';
  else statEl.textContent='恢复吸盘工具 ('+need.join('/')+') …';
  for(const sd of need) await toolChange([sd], want[sd]);
}
/* ── 7盘上料: 调 8888 服务端 /space/plan/task_plan 做本拍规划 (分批/槽位分配/取放航点) ── */
async function _altSrvPlan(kind, infoR, infoL, r4, l4, sideCaps){
  const single=!!(D.tray && D.tray.single);
  const H=(D.module&&D.module.H)||10;
  const cupOf=(arm)=>{
    if(!arm) return 86.6;
    const IS_THIN=!!(arm._tool && arm._tool.type==='thin');
    const MOUTH=Math.abs(arm.mouth||(arm.ee4?95.6:81.6));
    return IS_THIN ? Math.max(0,MOUTH-H/2) : (MOUTH+H/2);
  };
  const ser=(info)=>(info.src||[]).map(it=>({mid:(it.m&&it.m.id)||it.vision_slot||null,
    pan_id:(it.m&&it.m.pan_id)||null, k:(it.m&&it.m.k!=null?it.m.k:null), xyz:it.xyz}));
  const sl=(info)=>(info.slots||[]).map(s=>({rc:s.rc, xyz:s.xyz, id:info.trayId||'R_tray1'}));
  const body={mode:'alt_piece', kind:kind, single_tray:single,
    side_caps:(sideCaps||{}),
    cup:{R:cupOf(ARMS.R), L:cupOf(ARMS.L)},
    sides:{R:{tool:r4?'ee4':'single', src:ser(infoR), slots:sl(infoR)},
           L:{tool:l4?'ee4':'single', src:ser(infoL), slots:sl(infoL)}},
    free_slots: single ? _singleTrayFreeSlots().map(s=>({rc:s.rc, xyz:s.xyz, id:'R_tray1'})) : []};
  const r=await fetch('/space/plan/task_plan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const j=await r.json();
  if(!j || !j.ok) throw new Error((j&&j.err)||('HTTP '+r.status));
  if(j.mode!=='alt_piece') throw new Error('8888 仍是旧规划代码 (未加载 alt_piece 服务端规划)，请重启调试会话');
  const S={}; (j.sides||[]).forEach(s=>{ S[s.side]=s; });
  window.__LAST_ALT_PLAN={service:j.service||'task_plan', service_path:j.service_path||'/space/plan/task_plan',
    plan_ms:j.plan_ms, n_mod:j.n_mod, kind:j.kind, single_tray:j.single_tray,
    sides:(j.sides||[]).map(s=>({side:s.side, tool:s.tool, n:s.n,
      batches:(s.batches||[]).length, pieces:(s.pieces||[]).length}))};
  return S;
}
function _altCaps(kind, r4, l4){
  /* 两臂不再互等: 一次动作里每侧各排各的队 (单吸盘=件数 / ee4=4的倍数),
     谁先做完谁接着做自己下一件, 不再每拍等另一臂。按工具速度配平:
     ee4 4件一批远快于单吸盘/薄片夹逐件, 所以 ee4 给 2 批(8件), 单吸盘红/绿 2 件、黄(薄片夹×2慢放) 3 件。 */
  const capOf=(is4)=> is4 ? 8 : (kind==='yellow' ? 3 : 2);
  return {R: capOf(!!r4), L: capOf(!!l4)};
}
async function runAltPiece(kind){
  window.__LAST_ALT_PLAN=null;
  kind=(kind==='green')?'green':((kind==='yellow')?'yellow':'red');
  /* 单 tray 场景: tray 里已有同色未满件时继续补满该颜色, 不允许下一托盘颜色掺进剩余槽
     (否则红盘会最后 5 个变绿/绿盘最后 5 个变红); 已混色则拒绝, 需先清零/换盘。 */
  let _tr=trayActiveRing();
  if(_tr==='mixed'){
    const _ej=_ejectWrongRing(kind);
    window.__MIXED_EJECT={kind:kind, at:Date.now(), n:_ej.n, items:_ej.items};
    if(_ej.n>0){ try{ refreshCnt(); }catch(e){} try{ draw(true); }catch(e){} _tr=trayActiveRing(); }
    if(_tr==='mixed'){ statEl.textContent='当前 tray 混有不同拉环件 → 先清零或换盘, 再上料'; return false; }
  }
  if(_tr && _tr!==kind){ kind=_tr; }
  LAST_LOAD_KIND=(kind==='yellow')?'red':kind; CORR_SIDE=null; _MIRROR_HOLD=performance.now();
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动教师交替'; return false; }
  if(FLIPLOAD.on || REDLOAD.on){ statEl.textContent='动作进行中 (再点教师可停止)'; return false; }
  try{ healOverlaps(); }catch(e){}
  try{ await _ensureToolsFor(kind); }
  catch(e){ const em='换工具失败: '+((e&&e.message)||e); statEl.textContent=em; window.__LAST_LOAD_ERR=em; return false; }
  /* 灰桌中间两盘没料或颜色不对 (红→绿→黄阶段切换) 时, 先从三层架子车直接换入该颜色满盘到中间两盘 */
  try{ await ensureSourcePans(kind); }catch(e){ console.warn('[alt] ensureSourcePans', e); }
  /* 每一拍都重新走真实 YOLO 数据流: 离屏渲染 ringF/ringB → /space/tray/scene/yolo_vision →
     VISION_RESULT (src/occ/dets); 下面的 src/slots 只从这次检测结果取, 不再直接读场景 truth。 */
  try{
    const yj=await visionYoloScan();
    const vr=VISION_RESULT||{}, st=vr.stats||{};
    const srcR=((vr.src&&vr.src.R)||[]).length, srcL=((vr.src&&vr.src.L)||[]).length;
    const occR=(vr.occ&&vr.occ.R)||{}, occL=(vr.occ&&vr.occ.L)||{};
    const sv={ts:Date.now(), kind:kind, nBox:st.nBox||0, nPan:st.nPan||0, nTray:st.nTray||0,
      srcR:srcR, srcL:srcL, occMaskR:occR.mask||0, occMaskL:occL.mask||0,
      busyR:occR.busy||0, busyL:occL.busy||0,
      model_ms:st.ms, server_ms:st.server_ms, client_ms:yj&&yj.client_ms,
      frames:st.frames||[], weights:st.weights||null};
    window.__LAST_ALT_VISION=sv;
    statEl.textContent='YOLO 检测: '+sv.nBox+' 框 · 源 R/L '+srcR+'/'+srcL
      +' · 料盘占用 R/L '+sv.busyR+'/'+sv.busyL+' · '+Math.round(Number(sv.model_ms||sv.server_ms||0))+'ms';
  }catch(e){
    const em='YOLO 检测失败: '+((e&&e.message)||e);
    statEl.textContent=em; window.__LAST_LOAD_ERR=em;
    window.__LAST_ALT_VISION={ts:Date.now(), kind:kind, ok:false, err:em};
    return false;
  }
  if(kind!=='green'){
    const ring=kind, cl=(kind==='yellow'?'黄色':(kind==='green'?'绿色':'红色'));
    const infoR=_redSrcSlots('R',ring), infoL=_redSrcSlots('L',ring);
    const armR=ARMS.R, armL=ARMS.L;
    const r4=!!(armR && armR.ee4), l4=!!(armL && armL.ee4);
    let S;
    const caps=_altCaps(kind, r4, l4);
    try{ S=await _altSrvPlan(kind, infoR, infoL, r4, l4, caps); }
    catch(e){ const em='服务端规划失败: '+((e&&e.message)||e); statEl.textContent=em;
      window.__LAST_LOAD_ERR=em; window.__LAST_ALT_PLAN={ok:false, err:em}; return false; }
    const sR=S.R||{}, sL=S.L||{};
    const doR=!!(sR.n>0), doL=!!(sL.n>0);
    if(!doR && !doL){ statEl.textContent='教师上料: '+cl+'拉环无可取件 (4吸盘需连续4件) 或 tray 无空槽'; return false; }
    REDLOAD.on=true; REDLOAD.tok++; REDLOAD.done={R:0,L:0}; REDLOAD.total={R:0,L:0}; REDLOAD.err=null;
    const gen=REDLOAD.tok;
    const _nm=(sd,n,tool)=>(kind==='yellow' ? ('R:'+(sR.n||0)+'件 · L:'+(sL.n||0)+'件，薄片夹爪侧夹模块两侧')
        : ('R:'+(r4?('4吸盘取'+(sR.n||0)+'件'):('单吸盘取'+(sR.n||0)+'件'))+' · L:'+(l4?('4吸盘取'+(sL.n||0)+'件'):('单吸盘取'+(sL.n||0)+'件'))+'，不翻面'));
    statEl.textContent=(window.__SS_ALT_PIECE?'状态空间融合上料':'教师上料')+' · 吸取'+cl+'拉环 → 直接放 tray ('+_nm()+') …';
    window.__ARM_SYNC=null;   /* 两臂不再互等: 各排各的队, 谁先做完谁继续下一件 */
    const ps=[];
    if(doR) ps.push(r4 ? _redSideRun4L('R', gen, (sR.n||4), infoR, sR) : _redSideRun('R', gen, (sR.n||1), infoR, sR));
    if(doL) ps.push(l4 ? _redSideRun4L('L', gen, (sL.n||4), infoL, sL) : _redSideRun('L', gen, (sL.n||1), infoL, sL));
    try{
      let firstErr=null;
      await Promise.allSettled(ps.map(p=>p.catch(e=>{ if(!firstErr){ firstErr=e; REDLOAD.on=false; } throw e; })));
      if(firstErr) throw firstErr;
      if(gen===REDLOAD.tok && REDLOAD.on){
        statEl.textContent='✓ 教师交替 · '+cl+'拉环完成 · R '+REDLOAD.done.R+'/'+REDLOAD.total.R
          +' · L '+REDLOAD.done.L+'/'+REDLOAD.total.L+(kind==='yellow'?' (薄片夹爪侧夹 · 直入 tray)':' (直入 tray)');
      }
      return true;
    }catch(e){
      REDLOAD.err=(e&&e.message)||(e&&typeof e==='object'?JSON.stringify(e):String(e));
      window.__LAST_LOAD_ERR=REDLOAD.err;
      if(e && e.cancel){ statEl.textContent='教师交替已停止'; }
      else { statEl.textContent='教师交替('+cl+') 失败: '+REDLOAD.err; }
      return false;
    }finally{
      try{ if(window.__ARM_SYNC) window.__ARM_SYNC.release(); }catch(e){}
      window.__ARM_SYNC=null;
      if(gen===REDLOAD.tok) REDLOAD.on=false;
      try{ if(window.__WP_CLEAR_PRELOAD) window.__WP_CLEAR_PRELOAD(); }catch(e){}
      try{ refreshCnt(); }catch(e){}
      draw();
    }
  }else{
    const infoR=_flipSrcSlots('R'), infoL=_flipSrcSlots('L');
    const l4=!!(ARMS.L && ARMS.L.ee4);
    let S;
    const capsG=_altCaps('green', false, l4);
    try{ S=await _altSrvPlan('green', infoR, infoL, false, l4, capsG); }
    catch(e){ const em='服务端规划失败: '+((e&&e.message)||e); statEl.textContent=em;
      window.__LAST_LOAD_ERR=em; window.__LAST_ALT_PLAN={ok:false, err:em}; return false; }
    const sR=S.R||{}, sL=S.L||{};
    const doR=!!(sR.n>0), doL=!!(sL.n>0);
    if(!doR && !doL){ statEl.textContent='教师交替: 绿色拉环无可取件或 tray 无空槽'; return false; }
    FLIPLOAD.on=true; FLIPLOAD.tok++; FLIPLOAD.lastErr=[]; FLIPLOAD.done={R:0,L:0}; FLIPLOAD.total={R:0,L:0};
    const gen=FLIPLOAD.tok;
    FLIP_UNITS.forEach(u=>{ try{ u.clamp.visible=false; u.clampRear&&(u.clampRear.visible=false); }catch(e){} });
    statEl.textContent='教师交替 · 绿色拉环 → 翻转电机翻面 180° → 放入 tray (右单吸盘用 flipS; 左 4吸盘用 flipN 前后双叉 2 件一批) …';
    window.__ARM_SYNC=null;   /* 两臂不再互等: 各排各的队, 谁先做完谁继续下一件 */
    const ps=[];
    if(doR) ps.push(_flipSideRun('R', gen, (sR.n||1), infoR, sR));
    if(doL){
      if(l4){
        ps.push((async()=>{
          const raw=(sL.batches||[]).filter(b=>((b.items||[]).length===4)&&((b.slots||[]).length===4));
          const nb=Math.max(1, Math.min(raw.length, Math.floor((sL.n||4)/4)));
          FLIPLOAD.total.L=nb*4; FLIPLOAD.done.L=0;
          for(let bi=0; bi<nb; bi++){
            const _r=await _greenFlip4L('L', gen, infoL, {batches:raw.slice(bi, bi+1)});
            if(!_r) break;
            FLIPLOAD.total.L=nb*4; FLIPLOAD.done.L=(bi+1)*4;
          }
        })());
      } else ps.push(_flipSideRun('L', gen, (sL.n||1), infoL, sL));
    }
    try{
      let firstErr=null;
      await Promise.allSettled(ps.map(p=>p.catch(e=>{ if(!firstErr){ firstErr=e; FLIPLOAD.on=false; } throw e; })));
      if(firstErr) throw firstErr;
      if(gen===FLIPLOAD.tok && FLIPLOAD.on){
        for(const u of FLIP_UNITS){
          if(Math.abs(u.theta-u.defaultTheta)>0.5) await _flipTheta(u, u.theta, u.defaultTheta, 500, gen);
        }
        statEl.textContent='✓ 教师交替 · 绿色拉环翻面完成 · R '+FLIPLOAD.done.R+'/'+FLIPLOAD.total.R
          +' · L '+FLIPLOAD.done.L+'/'+FLIPLOAD.total.L+' (右单吸盘 flipS / 左 4吸盘 flipN 前后双叉, 翻面后入 tray)';
      }
      return true;
    }catch(e){
      const _em=(e&&e.message)||String(e);
      window.__LAST_LOAD_ERR=_em;
      if(e && e.cancel){ statEl.textContent='教师交替已停止'; }
      else { statEl.textContent='教师交替(绿翻面) 失败: '+_em; }
      return false;
    }finally{
      try{ if(window.__ARM_SYNC) window.__ARM_SYNC.release(); }catch(e){}
      window.__ARM_SYNC=null;
      if(gen===FLIPLOAD.tok) FLIPLOAD.on=false;
      try{ refreshCnt(); }catch(e){}
      draw();
    }
  }
}
window.__runAltPiece=runAltPiece;
/* 调试: 用真实左/右臂走一次 _flipArmTo 到目标点 (用于验证女工截断短通道 -> 尽头等待 -> 完整通道恢复续行) */
window.__TRAY_TEST_FLIP=async function(side, target, opts){
  try{
    const arm=ARMS[side]; if(!arm) return {ok:false, err:'no arm'};
    const ctx={side:side, arm:arm, carry:null, carryMany:[], cupOff:0};
    const wasOn=REDLOAD.on;
    REDLOAD.tok++; REDLOAD.on=true; const gen=REDLOAD.tok;
    const t0=Date.now();
    try{
      await _flipArmTo(arm, target, ctx, gen, opts||{tag:'test_flip'});
      const _tp=Array.isArray(arm.tcp)?arm.tcp:(arm.tcp?[arm.tcp.x,arm.tcp.y,arm.tcp.z]:null);
      return {ok:true, side:side, ms:Date.now()-t0,
        q:arm.q.map(v=>+v.toFixed(4)),
        tcp:_tp?_tp.map(v=>+v.toFixed(1)):null,
        last:window.__FUTURE_CORR_LAST||null,
        trunc:(window.__FUTURE_CORR_TRUNC&&window.__FUTURE_CORR_TRUNC[side])||null};
    } finally {
      if(!wasOn) REDLOAD.on=false;
    }
  }catch(e){ return {ok:false, err:(e&&e.message)||String(e), stack:(e&&e.stack)?String(e.stack).slice(0,500):null}; }
};
{ const _b=document.getElementById('bFlipLoad'); if(_b) _b.onclick=()=>{
  if(FLIPLOAD.on){ FLIPLOAD.tok++; FLIPLOAD.on=false; statEl.textContent='上料翻面已停止'; return; }
  runFlipLoad();
}; }
window.__FLIPLOAD=FLIPLOAD;
window.__PHYS=PHYS;
function _flipAbort(){
  FLIPLOAD.tok++; FLIPLOAD.on=false;
  REDLOAD.tok++; REDLOAD.on=false;
  FLIP_UNITS.forEach(u=>{
    try{
      if(u._held){ if(u._held.parent===u.fork) scene.attach(u._held); u._held=null; }
      if(u.clamp) u.clamp.visible=true;
      u.theta=u.defaultTheta; u.fork.rotation.x=u.theta*Math.PI/180;
    }catch(e){}
  });
  const rng=document.getElementById('flipRng'), val=document.getElementById('flipVal'), btn=document.getElementById('bFlip');
  const d=FLIP_UNITS.length?FLIP_UNITS[0].defaultTheta:90;
  if(rng) rng.value=d; if(val) val.textContent='θ '+Math.round(d)+'°'; if(btn) btn.textContent='🔄 翻转电机 '+Math.round(d)+'°';
}
let HOPLAN=null, HOIKS=null;
function resetPanClaims(){ scene.traverse(o=>{ if(o.userData) delete o.userData._pclaim; if(o._kids) delete o._kids; }); }
/* 换盘按「实时垛层」算搬盘动作: 空盘叠到架子中层 (+40mm/层), 取架子顶层那只满盘回桌面 */
function handoverMoves(){
  const PAN_H=40, CAP=7, TOLM=30;
  const MIDZ=((D.rack&&D.rack.levels_z&&D.rack.levels_z[1]!=null)?D.rack.levels_z[1]:-315)+PAN_H/2;
  const tabs=(D.pan&&D.pan.stack_pos?D.pan.stack_pos:[]).filter(s=>s.on==='table');
  const pans=[]; Object.entries(PANBY_ID||{}).forEach(([id,g])=>pans.push({id, p:g.position}));
  const f=(v)=>v.toFixed(1);
  const mv=[], free=[], note=[];
  for(const side of ['R','L']){
    const rk = D.racks && D.racks[side];
    const ry = rk&&rk.pos_mm ? rk.pos_mm[1] : (side==='R' ? -1050 : 1550);
    const rx = rk&&rk.pos_mm ? rk.pos_mm[0] : 0;
    const myTabs = tabs.filter(t=>(t.xyz[1]<250)===(side==='R'));
    const mine = pans.filter(q=>Math.abs(q.p.y-ry)<=140 && Math.abs(q.p.x-rx)<=320);
    // 两摞的 x 从实时盘位取 (架子车两摞间距会变, 不能再写死 255/545)
    const colX=[...new Set(mine.filter(q=>q.p.z>=0).map(q=>Math.round(q.p.x)))].sort((a,b)=>a-b);
    for(let c=0;c<2;c++){
      const t=myTabs[c]; if(!t) continue;
      const mx = (colX[c]!==undefined)?colX[c]:(c===0?280:520);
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
      if(nb>0){ note.push('D'+(c+1)+' 里还有 '+nb+' 件 → 先做 ② 上料再换盘'); continue; }
      const dz=MIDZ+nMid*PAN_H;
      if(nMid>=CAP){ note.push('中层垛已满 '+CAP+' 层'); continue; }
      mv.push(best.id+'@'+f(best.p.x)+','+f(best.p.y)+','+f(best.p.z)+'>'+f(mx)+','+f(ry)+','+f(dz));
      free.push(t.xyz.slice());
    }
    for(let c=0;c<2;c++){
      const _cx = (colX[c]!==undefined)?colX[c]:(c===0?255:545);
      const col = pans.filter(q=>Math.abs(q.p.x-_cx)<=TOLM && Math.abs(q.p.y-ry)<=140 && Math.abs(q.p.x-rx)<=320 && q.p.z>=0);
      if(!col.length){ note.push('T'+(side==='R'?1:2)+' 架顶第'+(c+1)+'垛已空'); continue; }
      const top = col.reduce((a,b)=>b.p.z>a.p.z?b:a, col[0]);
      const dst = free.shift();
      if(!dst){ continue; }
      mv.push(top.id+'@'+f(top.p.x)+','+f(top.p.y)+','+f(top.p.z)+'>'+f(dst[0])+','+f(dst[1])+','+f(dst[2]));
    }
  }
  return {str:mv.join(';'), n:mv.length, note:note.join(' · ')};
}
/* ── 换盘 / 上车 / 下车: 不用机械臂, 盘自己飞到目的地 (老倪 2026-12-12) ──
   手臂一动不动; 盘沿世界坐标做缓动飞行; 落地后可选择挂到新父节点 (上车挂车上, 下车挂回场景) */
function flyMoves(moves, ms){
  /* 盘/料盘自己飞到目的地 (不用机械臂):
     - 移动体与其内部的件按同一位移插值 (件不是盘的子物体, 必须一起搬)
     - 件归属: 用「归一化距离最近」判给唯一一个移动体, 避免两只盘相邻时把邻居的件带走 */
  return new Promise(resolve=>{
    const t0=performance.now(), items=[], modList=[];
    moves.forEach(m=>{
      const g=m&&m.g; if(!g) return;
      const w0=g.getWorldPosition(new THREE.Vector3());
      if(g.parent!==scene) scene.attach(g);
      const p1=new THREE.Vector3(m.to[0], m.to[1], m.to[2]);
      items.push({id:m.id||'?', g:g, p0:g.position.clone(), p1:p1, d:p1.clone().sub(w0),
                  hw:m.hw||[270,190], dz:(m.dz===undefined?15:m.dz), tol:(m.tol===undefined?10:m.tol),
                  kids:[], noKids:!!m.noKids, reparent:m.reparent||null});
    });
    if(!items.length){ resolve(0); return; }
    window.__FLY=(window.__FLY||[]);
    modMeshes().forEach(k=>{ if(!k.visible) return;
      modList.push({m:k, p:k.getWorldPosition(new THREE.Vector3())}); });
    modList.forEach(o=>{
      let best=null, bd=1e9;
      items.forEach(it=>{
        if(it.noKids) return;                                 // 下车: 空 tray 飞回去, 件留在车上
        { let a=o.m.parent, inside=false; while(a){ if(a===it.g){ inside=true; break; } a=a.parent; }
          if(inside) return; }                                // 已经是该盘子物体 ⇒ 跟着走, 不要再插值一次
        const w0=it.p0;                                               // attach 后 position 就是起始世界坐标
        // 件的绝对高度按"容器顶面 + 层高"判: 盘叠放 40mm 一层, 只用 z 窗口会把上下层的件一起带走
        const dx=Math.abs(o.p.x-w0.x)/it.hw[0], dy=Math.abs(o.p.y-w0.y)/it.hw[1],
              dz=Math.abs(o.p.z-(w0.z+it.dz))/it.tol;
        if(dx>1||dy>1||dz>1) return;
        const d=Math.max(dx,dy,dz);
        if(d<bd){ bd=d; best=it; }
      });
      if(best){ window.__FLY.push([best.id, Math.round(o.p.x), Math.round(o.p.y), Math.round(o.p.z)]);
                if(o.m.parent!==scene) scene.attach(o.m);
                best.kids.push({m:o.m, p0:o.m.position.clone()}); }
    });
    (function step(){
      const k=Math.min(1,(performance.now()-t0)/Math.max(1,ms));
      const e=(k<0.5)?2*k*k:1-Math.pow(-2*k+2,2)/2;
      items.forEach(it=>{ it.g.position.lerpVectors(it.p0,it.p1,e);
        it.kids.forEach(kd=>kd.m.position.copy(kd.p0).addScaledVector(it.d,e)); });
      draw(true);
      if(k<1){ requestAnimationFrame(step); return; }
      items.forEach(it=>{
        if(it.reparent){ it.reparent.attach(it.g); }
      });
      draw(true); resolve(items.length);
    })();
  });
}
/* 换盘后重新登记"件 ↔ 盘"的索引:
   服务器给的计划是按盘位坐标/盘 id 找件的 (r_<side>_<panId>_<k>), 而换盘把整只盘连件搬走了,
   旧 id 还指着已经去架子车的盘 ⇒ 第二轮上料会去搬 tray 里的件。这里按件的真实位置重建一遍。 */
function reindexMods(){
  const pans=[];
  Object.entries(PANBY_ID).forEach(([id,g])=>{ const w=g.getWorldPosition(new THREE.Vector3());
    pans.push({id:id, g:g, x:w.x, y:w.y, z:w.z, side:id[0]}); });
  const buckets={};
  // 料盘里的件不算"盘里件": 料盘边缘与桌面方盘边沿贴在一起, 不排掉会把 tray 的件误登记成方盘的件
  const trays=Object.entries(TRAYBY_ID).map(([id,g])=>g.getWorldPosition(new THREE.Vector3()));
  modMeshes().forEach(m=>{ if(!m.visible) return; const q=wpos(m);
    for(const t of trays){ if(Math.abs(q[0]-t.x)<272 && Math.abs(q[1]-t.y)<190 && q[2]>t.z-5 && q[2]<t.z+60) return; }
    let best=null, bd=1e9;
    pans.forEach(p=>{ const dx=Math.abs(q[0]-p.x)/125, dy=Math.abs(q[1]-p.y)/150, dz=Math.abs(q[2]-(p.z+11))/14;
      if(dx>1||dy>1||dz>1) return; const d=Math.max(dx,dy,dz); if(d<bd){bd=d;best=p;} });
    if(best){ (buckets[best.id]=buckets[best.id]||[]).push({m:m, x:q[0]}); }
  });
  Object.entries(buckets).forEach(([pid,arr])=>{
    arr.sort((a,b)=>a.x-b.x);
    const p=pans.find(o=>o.id===pid);
    arr.forEach((o,k)=>{
      MODBY[[Math.round(p.x*10)/10, Math.round(p.y*10)/10, Math.round(p.z*10)/10].join('|')+'|'+k]=o.m;
      MODBY_ID['r_'+p.side+'_'+pid+'_'+k]=o.m;
    });
  });
}
/* 换盘 (后灰桌 ←→ 三层架子车, 只飞入飞出, 不用机械臂/不考虑碰撞):
   - 后灰桌 4 个盘位 (红 GR_tab0/1, 绿 G_tab0/1) 中任何一只盘空了 (0 件) →
     空盘飞入对应三层架子车的「中层」垛顶 (逐层 +40mm, 最多 7 层);
     该架子车「顶层」取一只同色满盘 (12 件) 飞入后灰桌原盘位.
   - 红盘用两侧红环架子车 (YR/YL), 绿盘用两侧绿环架子车 (R/L), 按左右侧匹配. */
function _graySlotRing(s){
  const r=String((s&&s.ring)||'').toLowerCase();
  if(r==='red'||r==='green'||r==='yellow') return r;
  return (String((s&&s.id)||'').indexOf('GR')===0)?'red':'green';
}
/* 换盘 (后灰桌中间两盘 ←→ 三层架子车, 只飞入飞出, 不用机械臂/不考虑碰撞):
   - 灰桌只剩中间两个盘位 (GR_tab0 y=50 / GR_tab1 y=450, 后视相机视野内);
     任何一个盘空 (0 件) → 空盘飞入对应三层架子车的「中层」垛顶,
     该架子车「顶层」取一只同色满盘 (12 件) 直接飞入灰桌中间原盘位。
   - 红盘用红环架子车 (YR/YL), 绿盘用绿环架子车 (R/L), 黄盘用 R 车黄摞; 按左右侧匹配。
   - wantRing 指定本次要补的颜色 (红→绿→黄换阶段时用); 不传则按盘位登记的 ring。 */
function graySwapPlan(wantRing){
  const PAN_H=40, CAP=7, TOLM=30, FULL_N=12;
  const want=(wantRing==='red'||wantRing==='green'||wantRing==='yellow')?wantRing:'';
  const slots=(D.pan&&D.pan.stack_pos?D.pan.stack_pos:[]).filter(s=>s.on==='table_gray');
  const out={empty:[], full:[], note:[]};
  const pans=Object.entries(PANBY_ID||{}).map(([id,g])=>({id:id, g:g, p:g.getWorldPosition(new THREE.Vector3())}));
  const ringMap=new Map();
  ((D.pan&&D.pan.mods)||[]).forEach(mm=>{ const g=MODBY_ID&&MODBY_ID[mm.id]; if(g) ringMap.set(g,mm.ring); });
  const modPts=(ring)=>modMeshes().filter(m=>!ring||ringMap.get(m)===ring).map(m=>wpos(m));
  const countAt=(p,ring)=>{ const pts=modPts(ring); let n=0;
    for(const q of pts){
      if(Math.abs(q[0]-p.x)<=165 && Math.abs(q[1]-p.y)<=165 && Math.abs(q[2]-(p.z+11))<=6) n++;
    }
    return n; };
  const usedFull=new Set();
  for(const s of slots){
    const ring=want||_graySlotRing(s);
    const lab=(ring==='red'?'红':(ring==='yellow'?'黄':'绿'));
    const side=(s.xyz[1]<250)?'R':'L';
    const rkKey=(ring==='red')?(side==='R'?'YR':'YL'):(ring==='yellow'?'R':side);
    const rk=(D.racks&&D.racks[rkKey])||(D.racks_front&&D.racks_front[rkKey]);
    if(!rk || !rk.pos_mm){ out.note.push('缺少 '+rkKey+' 架子车'); continue; }
    const rx=rk.pos_mm[0], ry=rk.pos_mm[1];
    const lvZ=rk.levels_z||[-630,-315,0];
    const MIDZ=(lvZ[1]!=null?lvZ[1]:-315)+PAN_H/2;
    const slot=[s.xyz[0], s.xyz[1], s.xyz[2]];
    let cur=null, bd=1e9;
    for(const q of pans){
      const d=(q.p.x-slot[0])**2+(q.p.y-slot[1])**2+(q.p.z-slot[2])**2;
      if(d<bd){ bd=d; cur=q; }
    }
    if(!cur || bd>2500){ out.note.push(lab+'盘位没盘'); continue; }
    const ncur=countAt(cur.p, ring);
    if(ncur>0){ out.note.push(lab+'盘还剩 '+ncur+' 件, 未空'); continue; }
    /* 架子车顶层候选: 同色满 12 件 */
    const fulls=[];
    for(const q of pans){
      if(usedFull.has(q.id)) continue;
      if(Math.abs(q.p.y-ry)>140 || Math.abs(q.p.x-rx)>320 || q.p.z< -5) continue;
      if(countAt(q.p, ring)>=FULL_N) fulls.push(q);
    }
    fulls.sort((a,b)=>b.p.z-a.p.z || a.p.x-b.p.x || String(a.id).localeCompare(String(b.id)));
    let pick=null, mid=null;
    for(const f of fulls){
      const mx=f.p.x;
      const nMid=pans.filter(q=>Math.abs(q.p.x-mx)<=TOLM && Math.abs(q.p.y-ry)<=140 && q.p.z<0).length;
      if(nMid>=CAP) continue;
      pick=f; mid={x:mx, y:ry, z:MIDZ+nMid*PAN_H}; break;
    }
    if(!pick){ out.note.push(lab+rkKey+' 顶层无满盘或中层垛已满'); continue; }
    usedFull.add(pick.id);
    s.ring=ring;
    out.empty.push({id:cur.id, pan:cur.g, from:[cur.p.x,cur.p.y,cur.p.z], to:[mid.x,mid.y,mid.z]});
    out.full.push({id:pick.id, pan:pick.g, from:[pick.p.x,pick.p.y,pick.p.z], to:slot});
    out.note.push(lab+(side==='R'?'右':'左')+'盘: '+cur.id+' 空盘→'+rkKey+'中层; '+pick.id+' 满盘→灰桌中间');
  }
  return out;
}
/* 换阶段补源盘: 把灰桌中间两盘换成指定颜色满盘 (红/绿/黄), 旧盘飞回架子车满盘原位置.
   只动两个中间盘位, 后视相机视野内; 不需要机械臂. */
async function prepareSourcePans(kind, opt){
  kind=(kind==='green')?'green':((kind==='yellow')?'yellow':'red');
  opt=opt||{};
  const lab=(kind==='red'?'红':(kind==='yellow'?'黄':'绿'));
  try{
    const slots=(D.pan&&D.pan.stack_pos?D.pan.stack_pos:[]).filter(s=>s.on==='table_gray');
    if(slots.length<2){ statEl.textContent='换源方盘: 灰桌中间盘位不足 ('+slots.length+')'; return false; }
    const pans=Object.entries(PANBY_ID||{}).map(([id,g])=>({id:id,g:g,p:g.getWorldPosition(new THREE.Vector3())}));
    const ringMap=new Map();
    ((D.pan&&D.pan.mods)||[]).forEach(mm=>{ const g=MODBY_ID&&MODBY_ID[mm.id]; if(g) ringMap.set(g,mm.ring); });
    const modPts=(ring)=>modMeshes().filter(m=>!ring||ringMap.get(m)===ring).map(m=>wpos(m));
    const countAt=(p,ring)=>{ const pts=modPts(ring); let n=0;
      for(const q of pts){ if(Math.abs(q[0]-p.x)<=165 && Math.abs(q[1]-p.y)<=165 && Math.abs(q[2]-(p.z+11))<=6) n++; }
      return n; };
    const used=new Set(), moves=[], picks=[];
    for(const s of slots){
      const side=(s.xyz[1]<250)?'R':'L';
      const rkKey=(kind==='red')?(side==='R'?'YR':'YL'):(kind==='yellow'?'R':side);
      const rk=(D.racks&&D.racks[rkKey])||(D.racks_front&&D.racks_front[rkKey]);
      if(!rk || !rk.pos_mm){ statEl.textContent='换源方盘: 缺少 '+rkKey+' 架子车'; return false; }
      const rx=rk.pos_mm[0], ry=rk.pos_mm[1];
      const slot=[s.xyz[0], s.xyz[1], s.xyz[2]];
      let cur=null, bd=1e9;
      for(const q of pans){ if(used.has(q.id)) continue;
        const d=(q.p.x-slot[0])**2+(q.p.y-slot[1])**2+(q.p.z-slot[2])**2;
        if(d<bd){ bd=d; cur=q; } }
      if(!cur || bd>2500) cur=null; else used.add(cur.id);
      if(cur && countAt(cur.p, kind)>=12){ picks.push({slot:s, ring:kind, skip:true}); continue; }
      const fulls=[];
      for(const q of pans){
        if(used.has(q.id)) continue;
        if(Math.abs(q.p.y-ry)>140 || Math.abs(q.p.x-rx)>320 || q.p.z< -5) continue;
        if(countAt(q.p, kind)>=12) fulls.push(q);
      }
      fulls.sort((a,b)=>b.p.z-a.p.z || a.p.x-b.p.x || String(a.id).localeCompare(String(b.id)));
      const pick=fulls[0];
      if(!pick){ statEl.textContent='换源方盘: '+rkKey+' 车没有'+lab+'色满盘'; return false; }
      used.add(pick.id);
      const ypos=[pick.p.x,pick.p.y,pick.p.z];
      moves.push({g:pick.g, to:slot, hw:[128,140], dz:11, tol:6, id:pick.id});
      if(cur && cur.g && cur.g!==pick.g)
        moves.push({g:cur.g, to:ypos, hw:[128,140], dz:11, tol:6, id:cur.id});
      picks.push({slot:s, ring:kind, pick:pick.id, cur:cur?cur.id:null});
    }
    for(const pk of picks) pk.slot.ring=kind;
    if(!moves.length){ statEl.textContent='✓ 换源方盘: 灰桌中间两盘已是'+lab+'色满盘'; return true; }
    resetPanClaims(); seqEl.style.display='none'; SEQON=false; PLAN_RUN=null;
    statEl.textContent=(opt.label||'换源方盘')+': 三层架子车'+lab+'色满盘 → 灰桌中间两盘 (后视相机视野内; 不用机械臂) …';
    window.__HEAL_HOLD=true;
    try{
      await flyMoves(moves, 1200);
      for(const mv of moves){
        const g=mv.g; if(!g) continue;
        g.updateMatrixWorld(true);
        if(g.userData) g.userData.home=mv.to.slice();
        g.traverse(ch=>{
          if(ch===g || !ch.userData || !ch.userData.home) return;
          const w=ch.getWorldPosition(new THREE.Vector3());
          ch.userData.home=[w.x,w.y,w.z];
        });
      }
    } finally { window.__HEAL_HOLD=false; }
    reindexMods(); PANS_MOVED=true; PLAN_RUN=null; refreshCnt();
    statEl.textContent='✓ '+(opt.label||'换源方盘')+': 灰桌中间两盘已换入'+lab+'色满盘 (三层架子车直接落入, '+moves.length+' 盘)';
    return true;
  }catch(e){
    console.warn('[source pans] prepare error', e);
    statEl.textContent='换源方盘失败: '+((e&&e.message)||e);
    return false;
  }
}
/* 若灰桌中间两盘上已没有任何目标颜色件, 就自动从三层架子车换入该颜色满盘 (红→绿→黄阶段切换兜底) */
async function ensureSourcePans(kind){
  kind=(kind==='green')?'green':((kind==='yellow')?'yellow':'red');
  try{
    const slots=(D.pan&&D.pan.stack_pos?D.pan.stack_pos:[]).filter(s=>s.on==='table_gray');
    const ringMap=new Map();
    ((D.pan&&D.pan.mods)||[]).forEach(mm=>{ const g=MODBY_ID&&MODBY_ID[mm.id]; if(g) ringMap.set(g,mm.ring); });
    const pts=modMeshes().filter(m=>ringMap.get(m)===kind).map(m=>wpos(m));
    let n=0;
    for(const q of pts){
      for(const s of slots){
        if(Math.abs(q[0]-s.xyz[0])<=165 && Math.abs(q[1]-s.xyz[1])<=165 && Math.abs(q[2]-(s.xyz[2]+11))<=8){ n++; break; }
      }
    }
    if(n>0) return true;
    return await prepareSourcePans(kind, {label:'准备'+((kind==='red')?'红':(kind==='yellow')?'黄':'绿')+'色源盘'});
  }catch(e){
    console.warn('[source pans] ensure error', e);
    return false;
  }
}
window.__GRAYHM=(r)=>graySwapPlan(r);
window.__PREPARE_SOURCE=prepareSourcePans;
window.__ENSURE_SOURCE=ensureSourcePans;
async function runHandover(opt){
  let kind='';
  if(typeof opt==='string') kind=opt.toLowerCase();
  else if(opt && typeof opt==='object') kind=String(opt.ring||opt.kind||'').toLowerCase();
  if(['red','green','yellow'].indexOf(kind)<0) kind='';
  if(!kind){ try{ const S=window.__STATE_GET&&window.__STATE_GET(); if(S&&S.alt) kind=String(S.alt).toLowerCase(); }catch(e){} }
  if(['red','green','yellow'].indexOf(kind)<0) kind='';
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动换盘'; return; }
  if(REDLOAD.on || FLIPLOAD.on){ statEl.textContent='先等上料/上料翻面结束再换盘'; return; }
  try{
    resetPanClaims();
    const GP=graySwapPlan(kind||undefined);
    if(!GP.empty.length){
      statEl.textContent='换盘: 灰桌中间两盘仍有件/无空方盘，无需换盘'+(GP.note.length?(' ('+GP.note.join(' · ')+')'):'');
      return {ok:true, skipped:true, reason:'no empty pan', moved_empty:0, moved_full:0, note:GP.note};
    }
    const mk=arr=>arr.map(o=>({g:o.pan, to:o.to, hw:[128,140], dz:11, tol:6, id:o.id}));
    seqEl.style.display='none'; SEQON=false;
    statEl.textContent='换盘: '+GP.empty.length+' 只空盘飞出到三层架子车中层 …';
    await flyMoves(mk(GP.empty), 1100);
    statEl.textContent='换盘: '+GP.full.length+' 只满盘从三层架子车顶层直接飞入灰桌中间 (后视相机视野内) …';
    await flyMoves(mk(GP.full), 1300);
    reindexMods();
    PANS_MOVED=true; PLAN_RUN=null;      // 换过盘 ⇒ 旧计划作废, 需重新 ① 视觉引导
    refreshCnt();
    statEl.textContent='✓ 换盘完成 · 空盘已放到三层架子车中层 · 满盘已从三层架子车直接放到灰桌中间两盘 (后视相机视野内; 只飞入飞出, 不用机械臂)'
      +(GP.note.length?(' · '+GP.note.join(' · ')):'');
    return {ok:true, skipped:false, moved_empty:GP.empty.length, moved_full:GP.full.length, note:GP.note};
  }catch(e){ statEl.textContent='换盘失败: '+e.message; return {ok:false, skipped:false, err:String((e&&e.message)||e)}; }
}
window.__HANDOVER=runHandover;
document.getElementById('bHo').onclick=()=>runHandover();
let CPLAN=null, CIKS=null;
async function runCart(){
  try{ unparentDeskTrays(); }catch(e){}
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  try{
    if(!CPLAN){
      statEl.textContent='取上车规划 …';
      const r=await fetchT('/space/tray/scene/cart.json'); CPLAN=await r.json();
      if(!CPLAN.ok) throw new Error(CPLAN.err||'cart ok=false');
    }
    resetPanClaims();
    const mv=[];
    (CPLAN.sides||[]).forEach(sd=>(sd.steps||[]).forEach(st=>{
      if(st.kind!=='tray') return;
      mv.push({g:TRAYBY_ID[st.pan.id], to:st.pan.to, reparent:(CART2?CART2.group:null)});
    }));
    seqEl.style.display='none'; SEQON=false; PLAN_RUN=null;      // 盘已上车 ⇒ 旧计划作废
    /* 先让件"粘"在盘上 (摩擦), 再让盘飞: 这样盘飞的过程中件一直跟着, 不是飞到一半件留在桌上 */
    let adopted=0;
    mv.forEach(function(m){ if(m.g) adopted+=adoptKids(m.g,[280,200],10,8); });
    statEl.textContent='上车: '+mv.length+' 只 tray ('+adopted+' 件粘在盘上) 直接飞上车顶 (不用机械臂) …';
    await flyMoves(mv, 1600);
    mv.forEach(function(m){ if(m.g&&m.rehome) rehomeTray(m.g, m.rehome.id, m.to); });
    refreshCnt();
    statEl.textContent='完成: 上车 · 满 tray 已飞上蓝色箱式小车顶 (叠放) · 每侧 24 件 · 件已挂到盘上(随车走) '+
      adopted+' 件 (不用机械臂)';
  }catch(e){ statEl.textContent='上车失败: '+e.message; }
}
let DPLAN=null, DIKS=null;
/* 车上的盘飞到桌面后, 要"改判"成桌面托盘: 脱离车体、落到桌面世界坐标、重新登记 TRAYBY_ID/TRAYS,
   否则下一步上料还指着车上的旧对象 (件会往车里放)。 */
function rehomeTray(g, id, to){
  try{
    const w=new THREE.Vector3(to[0],to[1],to[2]);
    if(g.parent) g.parent.remove(g);
    scene.add(g);
    g.position.copy(w); g.rotation.set(0,0,(typeof TROT==='number'?TROT:0));
    g.userData.home=[to[0],to[1],to[2]]; g.userData.role='deskTray';
    g.visible=true;
    const old=TRAYBY_ID[id];
    TRAYBY_ID[id]=g;
    let t=TRAYS.find(function(x){ return x.group===g; });
    if(!t){ t=TRAYS.find(function(x){ return x.group===old; }); }
    if(t){ t.group=g; t.pos=to; }
    return true;
  }catch(e){ return false; }
}
/* 件挂到盘上: 盘→车 之后件还是 scene 的子物体, 车开走件会留在站台 (下一只盘飞去时把它们一路拖到桌面)。
   用 attach 保持世界坐标, 之后件随盘随车一起动。 */
function adoptKids(g, hw, dz, tol){
  hw=hw||[270,190]; dz=(dz===undefined)?15:dz; tol=tol||10;
  const w0=g.getWorldPosition(new THREE.Vector3());
  let n=0;
  modMeshes().forEach(m=>{
    if(!m.visible) return;
    let a=m.parent, inside=false; while(a){ if(a===g){ inside=true; break; } a=a.parent; }
    if(inside) return;
    const p=m.getWorldPosition(new THREE.Vector3());
    if(Math.abs(p.x-w0.x)/hw[0]>1||Math.abs(p.y-w0.y)/hw[1]>1) return;
    if(Math.abs(p.z-(w0.z+dz))/tol>1) return;
    g.attach(m); n++;
    if(m.userData) delete m.userData._rel;   // 已成为盘的子物体 ⇒ 天然跟盘走, 不再需要锚
  });
  return n;
}
async function runUnload(){
  try{ unparentDeskTrays(); }catch(e){}
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  try{
    if(!DPLAN){
      statEl.textContent='取下车规划 …';
      const r=await fetchT('/space/tray/scene/unload.json'); DPLAN=await r.json();
      if(!DPLAN.ok) throw new Error(DPLAN.err||'unload ok=false');
    }
    resetPanClaims();
    /* 下车口径: 每边只从红车备料垛取「最上层 1 只」→ 每边 6 变 5, 飞到桌面空位。
       不是整垛飞走, 也不动车上其余层。 */
    const mv=[], took={R:0,L:0};
    (DPLAN.sides||[]).forEach(sd=>{
      const side=sd.side, st=(sd.steps||[]).find(x=>x.kind==='tray'); if(!st) return;
      const stack=(CART3&&CART3.stacks&&CART3.stacks[side])||[];
      if(!stack.length){ took[side]=0; return; }     // 该侧备料垛已删除 (红车右侧 L 侧)
      const g=stack[stack.length-1];
      if(!g) return;
      if(stack.length) stack.pop();                 // 6 -> 5 (取走最上层)
      if(CART3&&CART3.stacks) CART3.trays[side]=stack.length?stack[stack.length-1]:null;
      mv.push({g:g, to:st.pan.to, noKids:true, rehome:{id:side+'_tray1', side:side}});
      took[side]=1;
    });
    seqEl.style.display='none'; SEQON=false;
    statEl.textContent='下车: 每边取红车最上层 1 只 (6→5), '+mv.length+' 只飞回桌面 (不用机械臂) …';
    await flyMoves(mv, 1600);
    refreshCnt();
    statEl.textContent='完成: 下车 · 每边 6→5 (R 剩 '+(((CART3||{}).stacks||{}).R||[]).length+
      ' / L 剩 '+(((CART3||{}).stacks||{}).L||[]).length+') · 各 1 只空 tray 回桌面 · 件留在车上';
  }catch(e){ statEl.textContent='下车失败: '+e.message; }
}
/* 自测/取证用只读句柄 (页面内置, 不影响交互) */
/* 现场心跳: 每 3s 把"状态栏/播放进度/在飞请求/JS 报错"回传给服务端。
   用户报"卡住了"时, 不靠猜 —— 直接看他浏览器那一刻到底停在哪。 */
let _ERRLOG=[];
window.addEventListener('error', function(e){
  _ERRLOG.push('ERR '+(e.message||'')+' @'+(e.filename||'').split('/').pop()+':'+(e.lineno||0));
  if(_ERRLOG.length>6) _ERRLOG.shift();
});
window.addEventListener('unhandledrejection', function(e){
  _ERRLOG.push('REJ '+String((e.reason&&e.reason.message)||e.reason||'').slice(0,120));
  if(_ERRLOG.length>6) _ERRLOG.shift();
});
let _FETCH_N=0;
/* 机械臂瞬移取证 (内置, 只读观测, 不改动作): 包装 arm.q 赋值 + 8ms 采样,
   任何单帧关节跳变(>0.175rad 超过硬限幅0.16 或速度>7rad/s)都记下调用栈, 随 3s 心跳上报服务端。 */
window.__QJUMPS=[];
(function armJumpWatch(){
  function init(){
    try{
      const arms=(window.__S&&window.__S.arms); if(!arms||!arms[0]||!arms[1]) return;
      const lastT=[performance.now(),performance.now()];
      const lastQ=[Array.from(arms[0].q),Array.from(arms[1].q)];
    const rec=function(i,d,dt,from,to,st){
      const j={t:Math.round(performance.now()),side:(i===0?'R':'L'),d:+d.toFixed(3),dt:Math.round(dt),
        from:from.map(function(x){return +x.toFixed(2);}),to:to.map(function(x){return +x.toFixed(2);}),
        act:((window.__TEACHER_STATUS||{}).action||'').slice(0,60),st:String(st||'').slice(0,300)};
      window.__QJUMPS.push(j); if(window.__QJUMPS.length>24) window.__QJUMPS.shift();
    };
    window.__QJ_REC=rec;
    /* 7轴 Marvin 臂 IK 分支跳变取证: 8ms 采样 rig.q, 任一关节>0.45rad 记下 */
    const _mvSeen={};
    setInterval(function(){
      try{
        const rigs=window.__MARVIN; if(!rigs) return;
        ['R','L'].forEach(function(sd){
          const rig=rigs[sd]; if(!rig||!rig.q) return;
          const prev=_mvSeen[sd], cur=Array.from(rig.q);
          if(prev){ let d=0; for(let j=0;j<7;j++) d=Math.max(d,Math.abs(cur[j]-prev[j]));
            if(d>0.45){ const jj={t:Math.round(performance.now()),side:'mv'+sd,d:+d.toFixed(3),dt:8,
              from:prev.map(function(x){return +x.toFixed(2);}),to:cur.map(function(x){return +x.toFixed(2);}),
              act:((window.__TEACHER_STATUS||{}).action||'').slice(0,60),st:'marvin rig.q snap'};
              window.__QJUMPS.push(jj); if(window.__QJUMPS.length>24) window.__QJUMPS.shift(); }
          }
          _mvSeen[sd]=cur;
        });
      }catch(e){}
    }, 8);
    [0,1].forEach(function(i){
      const a=arms[i]; let cur=Array.from(a.q);
      try{ delete a.q; }catch(e){}
      try{
        Object.defineProperty(a,'q',{configurable:true, enumerable:true,
          get:function(){ return cur; },
          set:function(v){
            const arr=Array.from(v); const now=performance.now(); let d=0;
            for(let j=0;j<6;j++) d=Math.max(d,Math.abs(arr[j]-cur[j]));
            const dt=Math.max(0.1, now-lastT[i]); lastT[i]=now; const sp=d/(dt/1000);
            if(d>0.175 || (sp>7 && d>0.08)){
              rec(i,d,dt,cur,arr,(new Error()).stack||'');
            } else {
              /* 教师运行中、但该侧没有进行中的实时动作(_flipArmTo)时, 任何把臂拉向 q0(初始位姿) 的写入都要留证 */
              try{
                const ts=window.__TEACHER_STATUS||{};
                const sdName=(i===0?'R':'L');
                const LA=(window.__LIVE_ARMS&&window.__LIVE_ARMS[sdName])||null;
                const age=LA?(performance.now()-(LA.t||0)):1e9;
                if(ts.on && age>400){
                  const q0=arms[i].q0;
                  if(q0){
                    let d0=0,d1=0;
                    for(let j=0;j<6;j++){ d0=Math.max(d0,Math.abs(cur[j]-q0[j])); d1=Math.max(d1,Math.abs(arr[j]-q0[j])); }
                    if(d1<d0-0.004) rec(i,d,dt,cur,arr,'TOWARD_HOME(no-live) '+(new Error()).stack||'');
                  }
                }
              }catch(e){}
            }
            cur=arr.slice();
          }});
      }catch(e){}
    });
    setInterval(function(){
      for(let i=0;i<2;i++){
        const q=Array.from(arms[i].q); const prev=lastQ[i]; let d=0;
        for(let j=0;j<6;j++) d=Math.max(d,Math.abs(q[j]-prev[j]));
        if(d>0.30) rec(i,d,8,prev,q,'sample8ms');
        lastQ[i]=q;
      }
    }, 8);
    }catch(e){}
  }
  var _tw=setInterval(function(){ if(window.__S&&window.__S.arms&&window.__S.arms[0]){ clearInterval(_tw); init(); } }, 200);
  setTimeout(function(){ try{ clearInterval(_tw); }catch(e){} }, 15000);
})();
(function beatLoop(){
  setInterval(function(){
    try{
      const d={build:(typeof BUILD==='string'?BUILD:''), stat:(statEl&&statEl.textContent||'').slice(0,180),
        trep:(function(){try{const S=(window.__STATE_GET&&window.__STATE_GET()); return S?{on:S.on,round:S.round,step:S.step,alt:S.alt,traysDone:S.traysDone,yellowReady:S.yellowReady}:null}catch(e){return null}})(),
        sid:(window.__PAGE_SID=window.__PAGE_SID||Math.random().toString(36).slice(2,7)),
        tools:(function(){try{return {R:ARMS.R&&ARMS.R._tool&&ARMS.R._tool.type,L:ARMS.L&&ARMS.L._tool&&ARMS.L._tool.type}}catch(e){return null}})(),
        occ:(function(){try{return trayOccupancy().R.busy}catch(e){return -1}})(),
        live:(function(){try{const a=window.__LIVE_ARMS||{};return {R:a.R&&a.R.tag,L:a.L&&a.L.tag}}catch(e){return null}})(),
        stop:(window.__TEACHER_LAST_STOP||''),
        play:!!(PLAY&&PLAY.on), estop:(typeof ESTOP!=='undefined'&&!!ESTOP),
        plan:(PLAN_RUN?(((PLAN_RUN.round&&PLAN_RUN.round.steps_per_side)||{}).R+'/'+((PLAN_RUN.round&&PLAN_RUN.round.steps_per_side)||{}).L):'none'),
        nstep:(SIDES&&SIDES[0]?SIDES[0].k:null), err:_ERRLOG.slice(-3), fetchN:_FETCH_N, w:innerWidth, h:innerHeight,
        qj:(window.__QJUMPS||[]).slice(-4),
        mv:(function(){var s=window.__MVST; return s?{n:s.n,fb:s.fb,snap:s.snap,ms:+(s.ms/Math.max(1,s.n)).toFixed(2),pe:s.pe,re:s.re,clr:s.clr}:null;})(),
        dbg:(function(){try{
          var n=performance.now(), t=(window.__BG_TICKS||0), dt=n-(window.__DBG_T||0), tn0=(window.__DBG_TN||0);
          window.__DBG_T=n; window.__DBG_TN=t;
          var pst=window.__PUSHST||{}, bg=Math.round(n-(window.__BEAT_T||n)); window.__BEAT_T=n;
          var ap=window.__ACTION_PLAN_LAST||{}, st=window.__SRV_TRAJ_LAST||{};
          return {tickHz:(dt>0?+((t-tn0)*1000/dt).toFixed(1):0), beatGap:bg,
            pushMs:(pst.ms!=null?pst.ms:null), pushAge:(pst.at?+( (Date.now()-pst.at)/1000).toFixed(1):null),
            pushIgn:(pst.ignored||null), pushErr:(pst.err||null),
            postBusy:!!window.__POSTB, pollBusy:!!window.__POLLB, pollStuck:(window.__POLLSTUCK||0),
            role:(window.__SCENE_ROLE||''), passive:!!window.__SCENE_PASSIVE, hmi:!!window.__HMI_WATCH,
            vis:document.visibilityState, cli:(window.__SCENE_CLIENT||''),
            ap:ap.ms!=null?{ok:ap.ok,ms:ap.ms,err:(ap.err||null)}:null,
            st:st.ms!=null?{ok:st.ok,ms:st.ms,err:(st.err||null)}:null, fin:(window.__FIN||0), ft:(window.__FT||[]).filter(function(x){return x.ms>=300||x.err;}).slice(-4)};
        }catch(e){return {e:String((e&&e.message)||e)};}})()};
      const im=new Image(); im.src='/space/tray/scene/beat?d='+encodeURIComponent(JSON.stringify(d))+'&t='+Date.now();
    }catch(e){}
  }, 3000);
})();
/* 新版检测: 我改完页面要重启服务, 老页面不会自己知道 ⇒ 空闲时比对构建戳, 不一致就亮一个"载入新版"按钮
   (只在用户点它时才 reload, 绝不自己刷新, 不自己改视角) */
function _curBuild(){ try{ const m=(document.body.innerText||'').match(/build (\d{4}-\d\d-\d\dT[\d:]{8})/); return m?m[1]:''; }catch(e){ return ''; } }
setInterval(function(){
  try{
    if(PLAY.on) return;
    if(document.getElementById('bNewBuild')) return;
    fetchT(location.pathname, 5000).then(function(r){ return r.text(); }).then(function(t){
      const m=(t||'').match(/const BUILD='([^']*)'/); if(!m) return;
      const cur=String(typeof BUILD==='string'?BUILD:''); if(!cur || m[1]===cur) return;
      if(document.getElementById('bNewBuild')) return;
      const b=document.createElement('button');
      b.id='bNewBuild'; b.textContent='⟳ 有新版 · 点这里载入';
      b.style.cssText='position:fixed;right:14px;top:14px;z-index:99;padding:8px 14px;border-radius:8px;'+
        'background:#0b7f8b;color:#fff;border:0;font:600 13px system-ui;cursor:pointer;box-shadow:0 4px 14px rgba(0,0,0,.35)';
      b.onclick=function(){ location.reload(); };
      document.body.appendChild(b);
    }).catch(function(){});
  }catch(e){}
}, 20000);
window.__DBG={get pans(){return PANBY_ID;}, get trays(){return TRAYBY_ID;},
  get scene(){return scene;}, get D(){return D;}, get arms(){return ARMS;},
  get stat(){return statEl.textContent;}, get ring(){return trayActiveRing();},
  get occ(){return trayOccupancy();}};
window.__RING_AUDIT=function(){
  try{
    const out={single:!!(D&&D.tray&&D.tray.single),trayActive:trayActiveRing(),trays:{},pans:{}};
    const sp=D.tray.spec;
    const trayCnt=function(tid){
      const g=TRAYBY_ID[tid]; if(!g) return null;
      const cnt={}; let n=0;
      const c=g.getWorldPosition(new THREE.Vector3());
      modMeshes().forEach(m=>{
        const p=wpos(m);
        if(Math.abs(p[0]-c.x)>300||Math.abs(p[1]-c.y)>210||p.z>80) return;
        for(let r=0;r<sp.nX;r++) for(let s=0;s<sp.nY;s++){
          const q=traySlotWorld(tid,[r,s]); if(!q) continue;
          if(Math.abs(p[0]-q[0])<9&&Math.abs(p[1]-q[1])<9&&Math.abs(p[2]-q[2])<7){
            const rg=moduleRingOf(m); cnt[rg]=(cnt[rg]||0)+1; n++; return;
          }
        }
      });
      return {n:n,cnt:cnt};
    };
    ['R_tray1','L_tray1'].forEach(tid=>{ try{ out.trays[tid]=trayCnt(tid); }catch(e){} });
    (D.pan.stack_pos||[]).forEach(s=>{
      if(s.lvl&&s.lvl!==0) return;
      if(!['table','table_gray'].includes(s.on)) return;
      const P=[s.xyz[0],s.xyz[1],s.xyz[2]+11];
      const cnt={}; let n=0;
      modMeshes().forEach(m=>{
        const p=wpos(m);
        if(Math.abs(p[0]-P[0])<=200&&Math.abs(p[1]-P[1])<=165&&Math.abs(p[2]-P[2])<=6){
          const rg=moduleRingOf(m); cnt[rg]=(cnt[rg]||0)+1; n++;
        }
      });
      out.pans[s.id]={ring:s.ring,n:n,cnt:cnt};
    });
    return out;
  }catch(e){ return {err:String((e&&e.message)||e)}; }
};
/* ── 第 6 步 清空: 车上 tray 盘里的件被取走 (件在车上够不到, 直接按"取走"处理) ── */
const CART_TRAYS={x:1300.0, ys:[-50.0, 550.0], hx:300, hy:220};
/* 车上 tray 里的件: 必须用「世界坐标」判, 不能用 position —
   件可能是方盘/料盘的子物体(局部坐标), 用局部坐标判会把桌面方盘里的件误判成"车上的" ⇒ 清空就清错了 */
function cartTrayMods(){
  const out=[];
  scene.traverse(m=>{
    if(!(m.isGroup&&((m.userData&&m.userData.isModule)||m.children.filter(c=>c.isMesh).length===4))) return;
    if(m.visible===false) return;
    const p=m.getWorldPosition(m.position.clone());
    if(Math.abs(p.x-CART_TRAYS.x)>CART_TRAYS.hx) return;          // 只有蓝车那两只盘 (x≈1300)
    if(p.z<6||p.z>42) return;                                     // 坐在车顶盘面上
    if(!CART_TRAYS.ys.some(y=>Math.abs(p.y-y)<=CART_TRAYS.hy)) return;
    out.push(m);
  });
  return out;
}
function runClear(){
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  const mods=cartTrayMods();
  if(!mods.length){ statEl.textContent='车上 tray 里没有件 (先做 ④ 上车)'; return; }
  mods.sort((a,b)=>a.position.y-b.position.y||a.position.x-b.position.x);
  const T0=performance.now(), DUR=Math.max(1200, mods.length*26);
  statEl.textContent='清空 tray: 车上 0/'+mods.length+' …';
  function step(){
    const k=Math.min(mods.length, Math.floor((performance.now()-T0)/DUR*mods.length));
    for(let i=0;i<k;i++) mods[i].visible=false;
    statEl.textContent='清空 tray: 车上 '+k+'/'+mods.length+' 件已取走 …';
    draw(true);
    if(k<mods.length) requestAnimationFrame(step);
    else {
      const c=modCounts();
      statEl.textContent='完成: 车上 2 只 tray 盘的 '+mods.length+' 件已清空 (tray 已空, 可做 ⑥ 下车) · '
        +'桌面方盘 R'+c.panR+'/L'+c.panL+' 件未动';
    }
  }
  requestAnimationFrame(step);
}
/* ── ⑤ 换车: 站台上的车带着已满的盘和件整台开走, 停着的另一台车(两侧空 tray + 中央顶视相机)顶上 ──
   两台车在两个停车位之间对开 (站台车永远开到"对面"空位), 不会交叉穿过对方。 */
let STATION_CART='red';
function unparentDeskTrays(){                      // 桌面料盘若被换车挂到车上, 先摘回场景再用世界坐标搬
  ['R_tray1','L_tray1'].forEach(id=>{
    const t=TRAYBY_ID[id];
    if(t && t.parent!==scene) scene.attach(t);
  });
}
function slideGroup(g,to,ms){
  return new Promise(res=>{
    const p0=g.position.clone(), t0=performance.now();
    (function step(){
      const k=Math.min(1,(performance.now()-t0)/Math.max(200,ms));
      const e=k<.5 ? 2*k*k : 1-Math.pow(-2*k+2,2)/2;          // ease-in-out
      g.position.set(p0.x+(to[0]-p0.x)*e, p0.y+(to[1]-p0.y)*e, p0.z);
      draw(true);                                   // 页面是"按需重绘": 纯程序移动必须自己触发渲染
      if(k<1) requestAnimationFrame(step); else res();
    })();
  });
}
function attachCargo(cart){                        // 已叠在车上的 tray + 件 → 挂到这台车上, 随车走
  const g=cart.group, pick=[];
  ['R_tray1','L_tray1'].forEach(id=>{
    const t=TRAYBY_ID[id]; if(!t || pick.indexOf(t)>=0) return;
    const v=t.getWorldPosition(t.position.clone());
    if(Math.abs(v.x-g.position.x)<330 && Math.abs(v.y-g.position.y)<580) pick.push(t);
  });
  cartTrayMods().forEach(m=>{ if(pick.indexOf(m)<0) pick.push(m); });
  pick.forEach(o=>{ if(o.parent!==g) g.attach(o); });
  return pick.length;
}
async function runSwap(){
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再换车'; return; }
  if(!CART3 || !PARK){ statEl.textContent='换车失败: 红车未建'; return; }
  const a=(STATION_CART==='blue')?CART2:CART3;          // 站台上的车
  const b=(STATION_CART==='blue')?CART3:CART2;          // 停着的车
  const an=(STATION_CART==='blue')?'蓝车':'红车', bn=(STATION_CART==='blue')?'红车':'蓝车';
  const dest=(b.pos[1] > PARK.st[1]) ? PARK.fwd : PARK.aft;   // 开到对面空位, 不交叉
  const n=attachCargo(a);
  statEl.textContent='换车 1/2: '+an+' 带盘带件开走 ('+n+' 件挂在车上) …';
  await slideGroup(a.group, dest, Math.max(500,Math.hypot(dest[0]-a.pos[0],dest[1]-a.pos[1])/320*1000));
  a.pos=dest.slice();
  statEl.textContent='换车 2/2: '+bn+' 上位站台 …';
  await slideGroup(b.group, PARK.st, Math.max(500,Math.hypot(PARK.st[0]-b.pos[0],PARK.st[1]-b.pos[1])/320*1000));
  b.pos=PARK.st.slice();
  STATION_CART=(STATION_CART==='blue')?'red':'blue';
  if(b.trays){                                          // 新车两侧的空 tray 接管成"桌面料盘"口径
    if(b.trays.R) TRAYBY_ID['R_tray1']=b.trays.R;
    if(b.trays.L) TRAYBY_ID['L_tray1']=b.trays.L;
  }
  draw(true);
  const c=modCounts();
  statEl.textContent='换车完成: 站台 = '+bn+' (两侧 2 只空 tray · 中央顶视相机) · '+an
    +' 已整台开走 (盘和件都在车上) → 点 ⑥ 下车 把新车空盘搬回桌面 · 桌面方盘 R'+c.panR+'/L'+c.panL;
}
/* ── VEH.5.422 物理世界导航 (页面侧执行器) ───────────────────────────────
   红/蓝车移动、换车、蓝车 tray 上车、红车 tray 下车 全部由导航服务
   POST /space/tray/scene/nav 下发 (scene_cmd kind=nav) 到本段执行;
   页面按钮也只调导航服务, 不再直接动场景。 */
function _navSlotP(slot){
  if(!PARK) return null;
  const k=({station:'st',st:'st','站台':'st','站台位':'st',
            fwd:'fwd',front:'fwd','前':'fwd','前位':'fwd',park_fwd:'fwd',
            aft:'aft',rear:'aft','后':'aft','后位':'aft',park_aft:'aft'})[String(slot||'').toLowerCase()];
  return k ? {key:k, pos:PARK[k].slice()} : null;
}
function _navAtSlot(cart, slot){
  if(!cart || !PARK) return false;
  const p=(typeof slot==='string')?_navSlotP(slot):null;
  const q=p?p.pos:(PARK[slot]||null);
  if(!q) return false;
  return Math.hypot(cart.pos[0]-q[0], cart.pos[1]-q[1]) < 40;
}
function _navSlotOf(cart){
  if(!cart || !PARK) return null;
  for(const k of ['st','fwd','aft']){ if(Math.hypot(cart.pos[0]-PARK[k][0], cart.pos[1]-PARK[k][1])<40) return k; }
  return null;
}
function _navCart(color){
  const k=String(color||'').toLowerCase();
  if(k==='red'||k==='r'||k==='红'||k==='红车') return {c:CART3, color:'red', name:'红车'};
  if(k==='blue'||k==='b'||k==='蓝'||k==='蓝车') return {c:CART2, color:'blue', name:'蓝车'};
  throw new Error('cart 必须是 red 或 blue');
}
function _navCartState(color){
  const c=(color==='red')?CART3:CART2;
  if(!c || !c.group) return null;
  const g=c.group;
  const trayKids=g.children.filter(o=>o && o.userData &&
      (o.userData.kind==='tray' || o.userData.role==='cartTray' || o.userData.role==='deskTray')).length;
  const r={color:color, pos:[Math.round(g.position.x), Math.round(g.position.y)], slot:_navSlotOf(c), tray_children:trayKids};
  if(color==='red' && c.stacks) r.stacks={R:(c.stacks.R||[]).length, L:(c.stacks.L||[]).length};
  return r;
}
function navState(){
  let sc=null;
  if(_navAtSlot(CART2,'st')) sc='blue'; else if(_navAtSlot(CART3,'st')) sc='red';
  STATION_CART=sc;
  const trayInfo=function(id){
    const t=TRAYBY_ID[id]; if(!t) return null;
    const p=t.getWorldPosition(new THREE.Vector3());
    let parent='scene';
    if(CART2 && t.parent===CART2.group) parent='blue_cart';
    else if(CART3 && t.parent===CART3.group) parent='red_cart';
    return {id:id, parent:parent, pos:[Math.round(p.x),Math.round(p.y),Math.round(p.z)], visible:!!t.visible};
  };
  const busy=!!( (typeof REDLOAD!=='undefined' && REDLOAD.on) || (typeof FLIPLOAD!=='undefined' && FLIPLOAD.on)
      || (typeof PLAY!=='undefined' && PLAY && PLAY.on) || (typeof NAV_BUSY!=='undefined' && NAV_BUSY) );
  return {ts:Date.now(), station_cart:STATION_CART, station_slot_cart:sc, busy:busy,
    slots:{station:PARK?PARK.st.slice():null, fwd:PARK?PARK.fwd.slice():null, aft:PARK?PARK.aft.slice():null},
    blue:_navCartState('blue'), red:_navCartState('red'),
    desk_trays:{R:trayInfo('R_tray1'), L:trayInfo('L_tray1')},
    stat:String(statEl.textContent||'')};
}
async function _navMove(color, target, opts){
  opts=opts||{};
  if(!PARK) throw new Error('停车位未初始化');
  const cc=_navCart(color), c=cc.c, other=(cc.color==='blue')?CART3:CART2;
  if(!c || !c.group) throw new Error(cc.name+'未建');
  let tgt=String(target||'').toLowerCase();
  let sp=_navSlotP(tgt);
  if(!sp && (tgt==='park'||tgt==='parking'||tgt==='停车位'||tgt==='车位')){
    const free=[];
    if(!(other && _navAtSlot(other,'fwd'))) free.push('fwd');
    if(!(other && _navAtSlot(other,'aft'))) free.push('aft');
    free.sort((a,b)=>Math.hypot(PARK[a][0]-c.pos[0],PARK[a][1]-c.pos[1])-Math.hypot(PARK[b][0]-c.pos[0],PARK[b][1]-c.pos[1]));
    if(!free.length) throw new Error('无空闲停车位 (两台车已占 fwd/aft)');
    sp={key:free[0], pos:PARK[free[0]].slice()};
  }
  if(!sp) throw new Error('target 只能是 station / fwd / aft / park');
  if(other && _navAtSlot(other, sp.key)){
    throw new Error('目标车位 '+sp.key+' 被'+(cc.color==='blue'?'红车':'蓝车')+'占用; 先移动它, 或用 swap 换车');
  }
  if(_navAtSlot(c, sp.key)){
    return {color:cc.color, from_slot:sp.key, to_slot:sp.key, moved:false, route:[c.pos.slice()],
            length_mm:0, detour:false, ms:0};
  }
  const x0=+c.pos[0], y0=+c.pos[1], p1=sp.pos, x1=+p1[0], y1=+p1[1];
  const speed=Math.max(120, Math.min(1200, +(opts.speed||420)));
  let route=[[x0,y0],[x1,y1]], detour=false;
  if(other && other.group){
    const ox=+other.group.position.x, oy=+other.group.position.y;
    const pad=40, hx=300+pad, hy=500+pad;
    const sameLane=Math.abs(ox-x0) < (hx+hx);
    const mMin=Math.min(y0,y1)-hy, mMax=Math.max(y0,y1)+hy;
    const blockedY=(oy+hy > mMin) && (oy-hy < mMax);
    if(sameLane && blockedY){
      const laneX=x0+760;                     // 右侧绕行车道: 离另一台车净距 80mm, 离黄桌(x<=950)远
      route=[[x0,y0],[laneX,y0],[laneX,y1],[x1,y1]];
      detour=true;
    }
  }
  const pts=[];
  route.forEach(function(p){ if(!pts.length || Math.hypot(p[0]-pts[pts.length-1][0], p[1]-pts[pts.length-1][1])>2) pts.push(p.slice()); });
  let len=0; for(let i=1;i<pts.length;i++) len+=Math.hypot(pts[i][0]-pts[i-1][0], pts[i][1]-pts[i-1][1]);
  const fromSlot=_navSlotOf(c);
  const t0=performance.now();
  if(opts.dry) return {color:cc.color, from:fromSlot, to:sp.key, moved:false, dry:true,
                       route:pts, length_mm:Math.round(len), speed_mm_s:speed, detour:detour, ms:0};
  statEl.textContent='VEH.5.422 导航: '+cc.name+' 前往 '+sp.key+
      (detour?' (右侧绕行避让另一台车)':'')+' · '+Math.round(len)+'mm @ '+speed+'mm/s …';
  for(let i=1;i<pts.length;i++){
    const seg=Math.hypot(pts[i][0]-pts[i-1][0], pts[i][1]-pts[i-1][1]);
    await slideGroup(c.group, pts[i], Math.max(200, seg/speed*1000));
  }
  c.pos=[x1,y1];
  try{ attachCargo(c); }catch(e){}
  STATION_CART=null; try{ STATION_CART=(_navAtSlot(CART2,'st')?'blue':(_navAtSlot(CART3,'st')?'red':null)); }catch(e){}
  statEl.textContent='VEH.5.422 导航完成: '+cc.name+' '+fromSlot+' → '+sp.key+
      (detour?' (绕行)':'')+' · '+Math.round(len)+'mm · '+Math.round(performance.now()-t0)+'ms';
  draw(true);
  return {color:cc.color, from:fromSlot, to:sp.key, moved:true, route:pts,
          length_mm:Math.round(len), speed_mm_s:speed, detour:detour,
          ms:Math.round(performance.now()-t0)};
}
async function _navSwap(){
  if(!CART2 || !CART3 || !PARK) throw new Error('车体未建');
  let sc=_navAtSlot(CART2,'st')?'blue':(_navAtSlot(CART3,'st')?'red':null);
  if(!sc) throw new Error('站台无车: 先 move 一台车到 station');
  STATION_CART=sc;
  const other=(sc==='blue')?CART3:CART2;
  if(!_navAtSlot(other,'fwd') && !_navAtSlot(other,'aft')) throw new Error('另一台车不在停车位 (fwd/aft), 无法换车');
  await runSwap();
  const st=String(statEl.textContent||'');
  if(st.indexOf('换车完成')<0) throw new Error(st||'换车失败');
  try{ draw(true); }catch(e){}
}
async function _navLoadBlue(){
  if(!_navAtSlot(CART2,'st')) throw new Error('蓝车不在站台: 先 move blue→station 或 swap');
  await runCart();
  const st=String(statEl.textContent||'');
  if(st.indexOf('完成')<0) throw new Error(st||'蓝车上车失败');
  try{ draw(true); }catch(e){}
}
async function _navUnloadRed(){
  if(!_navAtSlot(CART3,'st')) throw new Error('红车不在站台: 先 move red→station 或 swap');
  const nR=(((CART3||{}).stacks||{}).R||[]).length, nL=(((CART3||{}).stacks||{}).L||[]).length;
  if(nR<=0 && nL<=0) throw new Error('红车上没有可下车的 tray');
  await runUnload();
  const st=String(statEl.textContent||'');
  if(st.indexOf('完成')<0) throw new Error(st||'红车下车失败');
  try{ draw(true); }catch(e){}
}
async function navServiceCall(body){
  body=Object.assign({wait:true}, body||{});
  try{
    statEl.textContent='VEH.5.422 导航服务: '+(body.action||'status')+' …';
    const r=await fetch('/space/tray/scene/nav',{method:'POST',cache:'no-store',
        headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const j=await r.json().catch(()=>({}));
    if(j.ok){ statEl.textContent=j.stat || (String(statEl.textContent||'')); }
    else { statEl.textContent='VEH.5.422 导航失败: '+(j.err||('HTTP '+r.status)); }
    try{ draw(true); }catch(e){}
    return j;
  }catch(e){ statEl.textContent='VEH.5.422 导航失败: '+e.message; }
}
window.__NAV={state:navState, move:_navMove, swap:_navSwap, loadBlue:_navLoadBlue,
              unloadRed:_navUnloadRed, call:navServiceCall, get PARK(){return PARK;}};
let FILLPLAN=null, FILLIKS=null;
async function runFill(){
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  try{
    /* 补盘 = 按「视觉定位到的件 + 当前空槽」补指定件数 (默认每侧 6 件), 不照抄全流程点位 */
    const LIM=6, k=roundQuery();
    const nR=Math.min(LIM,k.t1.free,k.src.R.length), nL=Math.min(LIM,k.t2.free,k.src.L.length);
    if(nR+nL===0){ statEl.textContent='补盘: 没有「空槽 + 有件」可补 → 先 ① 视觉引导 或 ③ 换盘'; return; }
    const q='&limit='+LIM+'&occ=R:'+k.t1.mask.toString(16)+',L:'+k.t2.mask.toString(16)
      +'&n='+nR+','+nL+'&src='+encodeURIComponent(k.src.R.join(';')+';'+k.src.L.join(';'));
    statEl.textContent='补盘: 视觉定位 方盘 R'+k.src.R.length+'/L'+k.src.L.length+' 件 · 空槽 R'+k.t1.free+'/L'+k.t2.free
      +' → 本轮补 R'+nR+'/L'+nL+' 件 · 规划中 …';
    const r=await fetch('/space/tray/scene/fill.json?'+q,{cache:'no-store'}); const fp=await r.json();
    if(!fp.ok) throw new Error(fp.err||'fill ok=false');
    const ir=await fetch('/space/tray/scene/fill_ik.json?'+q,{cache:'no-store'}); const ij=await ir.json();
    if(!ij.ok) throw new Error(ij.err||'fill ik ok=false');
    FILLPLAN=fp; FILLIKS=ij.sides;
    if(!FULLPLAN && PLAN && !PLAN.task){ FULLPLAN=PLAN; FULLIKS=IKSIDES; }
    applyPlan(fp, FILLIKS);
    const rd=fp.round||{};
    seqEl.style.display='block'; SEQON=true; layoutLeft();
  if(!seqList.dataset.bound){ seqList.dataset.bound='1';
    seqList.addEventListener('click', ev=>{
      const li=ev.target.closest('li[data-step]'); if(!li) return;
      showStepPath(li.dataset.side||'R', +li.dataset.step, li);
    });
  }
    const rows=['<li data-vis="1" class="sep">—— 本轮补盘 (按视觉定位) ——</li>',
      '<li data-vis="1">步数 <b>R '+nR+' 步 / L '+nL+' 步</b> · 补件 '+((rd.n_mod)||0)+' 件</li>',
      '<li data-vis="1">空槽 补前 R'+k.t1.free+' / L'+k.t2.free+' → 补后 R'+(k.t1.free-nR)+' / L'+(k.t2.free-nL)+'</li>',
      '<li data-vis="1">路径 '+((rd.travel_mm||0)/1000).toFixed(2)+' m · 预计播放 '+((rd.t_s)||0).toFixed(1)+' s</li>',
      '<li data-vis="1">源件 实测 '+((rd.n_measured)||0)+' 件 / 推算 '+((rd.n_assumed)||0)+' 件</li>'];
    (fp.sides||[]).forEach(sp=>(sp.steps||[]).forEach(s=>{ rows.push('<li data-vis="1">'+sp.side+' · '+s.what+'</li>'); }));
    seqList.innerHTML=rows.join('');
    seqSub.textContent='· 补盘上限 '+LIM+' 件/侧 · 源件=视觉实测坐标 · 只往空槽补';
    statEl.textContent='补盘: 本轮 R'+nR+'/L'+nL+' 件 · 路径 '+((rd.travel_mm||0)/1000).toFixed(2)+' m · IK '
      +FILLIKS.map(x=>x.side+' '+x.errMax.toFixed(1)+'mm').join(' · ');
    setView('iso'); layoutLeft(); draw(true); playPlan();
  }catch(e){ statEl.textContent='补盘失败: '+e.message; }
}
{ const _b=document.getElementById('bFull'); if(_b) _b.onclick=()=>restoreFull(); }
// ───────── 🛡 安全通道 (共享场 + 多吸引子): 只叠加显示, 不改相机/不刷新场景 ─────────
/* ◎ 引力坑 (当前步落点/吸引子): HMI 父页按当前步经 __S.setAttractor(x,y,z) 推送, 三个视口同步 */
let ATTRA = null, ATTRA_POS = null, PIT_ON=false, PIT_LAST=null;
function _attraMark(){
  if(ATTRA) return ATTRA;
  const g = new THREE.Group(); g.name='attractor'; g.userData={noFit:true};
  const mkMat = (op)=> new THREE.MeshBasicMaterial({color:0xef4444, transparent:true, opacity:op,
                                   side:THREE.DoubleSide, depthWrite:false, depthTest:false});
  const add = (geo, op)=>{ const m=new THREE.Mesh(geo, mkMat(op)); /* 世界坐标 z 向上, XY 平面即水平面 */
                           m.renderOrder=999; m.userData={noFit:true}; g.add(m); return m; };
  add(new THREE.CircleGeometry(8, 24), 0.95);
  add(new THREE.RingGeometry(24, 30, 48), 0.95);
  add(new THREE.RingGeometry(58, 63, 64), 0.90);
  add(new THREE.RingGeometry(94, 98, 72), 0.80);
  /* 文字标牌: 让"引力坑"在场景里可直接辨认 (Sprite 永远面向相机) */
  try{
    const cv=document.createElement('canvas'); cv.width=512; cv.height=128;
    const x=cv.getContext('2d');
    x.fillStyle='rgba(127,29,29,.82)'; x.fillRect(0,0,512,128);
    x.strokeStyle='#fca5a5'; x.lineWidth=6; x.strokeRect(3,3,506,122);
    x.fillStyle='#fee2e2'; x.font='bold 54px system-ui,"Noto Sans CJK SC",sans-serif';
    x.textAlign='center'; x.textBaseline='middle'; x.fillText('◎ 引力坑',256,64);
    const tex=new THREE.CanvasTexture(cv); tex.needsUpdate=true;
    const sp=new THREE.Sprite(new THREE.SpriteMaterial({map:tex, transparent:true, depthTest:false, depthWrite:false}));
    sp.scale.set(300,75,1); sp.position.set(0,0,70); sp.renderOrder=1000; sp.userData={noFit:true};
    g.add(sp);
  }catch(e){}
  g.visible = false; scene.add(g); ATTRA = g; return g;
}
function _setAttractor(x, y, z){
  if(!PIT_ON){                       // 默认不显示引力坑; 只有点了「引力坑」按钮才显示
    if(ATTRA && ATTRA.visible){ ATTRA.visible=false; ATTRA_POS=null; draw(); }
    return;
  }
  if(x==null || y==null || z==null){
    if(ATTRA && ATTRA.visible){ ATTRA.visible=false; ATTRA_POS=null; draw(); }
    return;
  }
  const p=[+x, +y, +z];
  if(ATTRA_POS && Math.abs(ATTRA_POS[0]-p[0])<0.05 && Math.abs(ATTRA_POS[1]-p[1])<0.05 && Math.abs(ATTRA_POS[2]-p[2])<0.05) return;
  const m=_attraMark(); m.position.set(p[0],p[1],p[2]); m.visible=true; ATTRA_POS=p; draw();
}
/* 跨窗同步 (BroadcastChannel): 动作源头(全量场景页, 非 lite)在自己步号变化时广播当前步吸引子;
   轻量/其它场景页收到即更新。收到外部消息只更新显示, 不回播。 */
const _ATTR_CH = (typeof BroadcastChannel!=='undefined') ? new BroadcastChannel('zmax_tray_scene_step') : null;
let _OWN_STEP_SEEN = null;
let CORR_WANT=false, CORR_AUTO_STEP=null, CORR_TOK=0, _CORR_AUTO_T=null;
let CORR_VISIBLE=true;   /* 安全通道显示开关: bCorr 按钮只做显示/不显示切换 */
function _stepAttractor(step){
  try{
    const sd=SIDES&&SIDES[0]; const ps=sd&&sd.plan&&sd.plan.steps;
    if(!ps||!ps.length) return null;
    const k=Math.max(0, Math.min(ps.length-1, (step|0)-1));
    const st=ps[k], wp=st&&st.wps; if(!wp||!wp.length) return null;
    const w=(st.kind==='mod'&&wp.length>4)?wp[4]:wp[wp.length-1];
    return (w&&w.xyz)?w.xyz:null;
  }catch(e){ return null; }
}
function _syncStepAttractor(step){
  /* 手动查看安全通道/引力坑且未播放时, 不要被全流程步号同步覆盖所选步的目标 */
  if(!PLAY.on && (CORR.children.length || PIT_ON)) return;
  if(step===_OWN_STEP_SEEN) return;
  const first=(_OWN_STEP_SEEN===null);
  _OWN_STEP_SEEN=step;
  /* 安全通道开着时跟着当前步走: 每一步之前显示这一步自己的通道 (不抢占手动点选的动作行) */
  try{
    if(PLAY.on && CORR_WANT && !_seqSel && step!==CORR_AUTO_STEP && SIDES.length){
      CORR_AUTO_STEP=step;
      const sd=SIDES.find(x=>x.arm==='R')||SIDES[0];
      const t=_corrTargetForStep(step, sd.arm||'R');
      const tok=++CORR_TOK;
      clearTimeout(_CORR_AUTO_T);
      _CORR_AUTO_T=setTimeout(()=>{ showCorrTarget(t, tok); }, 120);
    }
  }catch(e){}
  const xyz=_stepAttractor(step);
  _setAttractor(xyz?xyz[0]:null, xyz?xyz[1]:null, xyz?xyz[2]:null);
  if(first || QS.get('lite')==='1' || WRIST_SIDE) return;   // 首次/轻量/腕部跟随页 不广播
  try{ if(_ATTR_CH) _ATTR_CH.postMessage({step:step, xyz:xyz}); }catch(e){}
  /* 跨浏览器/跨设备兜底: 服务端中继当前步吸引子 */
  try{ fetch('/space/tray/scene/step_state', {method:'POST', headers:{'content-type':'application/json'},
        body: JSON.stringify({step:step, xyz:xyz, src:location.search}), keepalive:true}).catch(()=>{}); }catch(e){}
}
/* ── 动画状态跨窗镜像: 腕部相机 iframe (?cam=wristL|wristR) 逐帧跟随动作源头 ── */
let _ANIM_INIT=null, _ANIM_LAST=null, _ANIM_T=0, _ANIM_SRV_T=0, _ANIM_SRV_SIG='';
function _animSnapshot(){
  const out={type:'anim', on:!!PLAY.on, psig:SIDES.map(sd=>sd.kf?sd.kf.length:0).join(','),
             q:(typeof ROUNDQ==='string'?ROUNDQ:((ROUNDQ&&ROUNDQ.q)||'')), sides:{}};
  SIDES.forEach(sd=>{ if(sd.kf&&sd.arm){
    const cur=sd.kf[Math.max(0,Math.min(sd.kf.length-1, sd.k|0))]||{};
    out.sides[sd.arm]={k:sd.k|0, f:+(sd.f||0).toFixed(4), step:cur.step||0, done:!!sd.done}; } });
  return out;
}
function _pushAnimState(){
  if(QS.get('lite')==='1' || WRIST_SIDE) return;
  if(!SIDES.length || !SIDES[0].kf) return;
  const now=performance.now(); if(now-_ANIM_T<55) return; _ANIM_T=now;
  const st=_animSnapshot(); const sig=JSON.stringify(st);
  if(_ANIM_INIT===null){ _ANIM_INIT=sig; _ANIM_LAST=sig; return; }  // 基线不广播
  if(sig===_ANIM_LAST) return;
  _ANIM_LAST=sig;
  try{ if(_ATTR_CH) _ATTR_CH.postMessage(st); }catch(e){}
  /* 跨浏览器兜底: 服务端中继动画状态 (≤10Hz, 停/端点必发) */
  if((now-_ANIM_SRV_T>=90 || !st.on) && sig!==_ANIM_SRV_SIG){
    _ANIM_SRV_T=now; _ANIM_SRV_SIG=sig;
    try{ fetch('/space/tray/scene/anim_state',{method:'POST',headers:{'content-type':'application/json'},
      body:JSON.stringify(Object.assign({src:location.search}, st)), keepalive:true}).catch(()=>{}); }catch(e){}
  }
}
setInterval(_pushAnimState, 55);
/* 轮询服务端动画中继 (不同浏览器/不同进程: 镜像动作源头当前 k/f, 手臂/模块同步动) */
/* 跨计划镜像所需计划缓存: psig(kf长度拼接) → {PL, IKS} (全流程 plan/ik 与任务 task/task_ik 两套) */
let _MIRROR_HOLD=0;    // 本窗自己点了开始/复位后 6s 内不吃外部镜像, 防止两路计划互相打架
let _MPLANS=null;
async function _ensureMirrorPlans(psig){
  if(!_MPLANS){
    _MPLANS={};
    try{
      const [p1,i1,p2,i2]=await Promise.all([
        fetch('/space/tray/scene/plan.json',{cache:'no-store'}).then(r=>r.json()),
        fetch('/space/tray/scene/ik.json',{cache:'no-store'}).then(r=>r.json()),
        fetch('/space/plan/task_plan',{cache:'no-store'}).then(r=>r.json()),
        fetch('/space/plan/task_ik',{cache:'no-store'}).then(r=>r.json())]);
      const mk=(p,i)=>({PL:p, IKS:i.sides||[], psig:(i.sides||[]).map(x=>(x.kf||[]).length).join(',')});
      [mk(p1,i1),mk(p2,i2)].forEach(e=>{ if(e.psig && e.PL) _MPLANS[e.psig]=e; });
    }catch(e){}
  }
  return _MPLANS[psig]||null;
}
/* 源头是「视觉引导动态计划」(psig 随本轮占位变化, 如 138,138): 用源头广播的 q 拉同一份 task/task_ik */
async function _ensureMirrorQ(q, psig){
  if(!q || q.charAt(0)!=='?') return null;
  try{
    const [p,i]=await Promise.all([
      fetch('/space/plan/task_plan'+q,{cache:'no-store'}).then(r=>r.json()),
      fetch('/space/plan/task_ik'+q,{cache:'no-store'}).then(r=>r.json())]);
    if(!p||!p.ok||!i||!i.ok) return null;
    const e={PL:p, IKS:i.sides||[], psig:(i.sides||[]).map(x=>(x.kf||[]).length).join(',')};
    if(e.psig!==psig) return null;
    if(!_MPLANS) _MPLANS={}; _MPLANS[psig]=e; return e;
  }catch(e){ return null; }
}
setInterval(()=>{
  if(QS.get('lite')==='1' || WRIST_SIDE) return;
  if(PLAY && PLAY.on) return;
  if(!SIDES.length || !SIDES[0].kf) return;
  fetch('/space/tray/scene/anim_state.json',{cache:'no-store'}).then(r=>r.json()).then(async d=>{
    if(!d || !d.ok || !d.sides || d.age_s==null || d.age_s>2.5) return;
    if(!d.on) return;      /* 只镜像「正在播放」的窗口; 静止/单步停在某步的窗口不把别人的默认姿态带偏 */
    /* 本页正在执行上料/翻面/驱动时不吃外部镜像 (否则 applyPlan 重置 SIDES/kf 会把手臂甩回 k=0 起始位姿) */
    try{ if(REDLOAD.on || FLIPLOAD.on || DRIVE_BUSY.R || DRIVE_BUSY.L) return; }catch(e){}
    if(_MIRROR_HOLD && performance.now()-_MIRROR_HOLD<6000) return;
    if(PLAY && PLAY.on) return;
    const psig=String(d.psig||'');
    const cur=SIDES.map(sd=>sd.kf?sd.kf.length:0).join(',');
    if(psig!==cur){
      /* 动作源头可能在全流程(2676) 或 任务流程(144): 切到对应计划再镜像 */
      const ent=(await _ensureMirrorPlans(psig)) || (await _ensureMirrorQ(String(d.q||''), psig));
      if(!ent) return;
      if(PLAY && PLAY.on) return;
      if(SIDES.map(sd=>sd.kf?sd.kf.length:0).join(',')!==psig) applyPlan(ent.PL, ent.IKS);
    }
    if(PLAY && PLAY.on) return;
    try{ if(JSON.stringify(d.sides)===JSON.stringify(_animSnapshot().sides)) return; }catch(e){}
    _applyAnimState({type:'anim', on:!!d.on, psig:psig, sides:d.sides});
  }).catch(()=>{});
}, 110);
function _applyAnimState(m){
  if(PLAY.on) return;
  if(!m||!m.sides) return;
  /* 本页正在执行教师上料/驱动时, 绝不吃另一窗口/旧镜像的 anim 姿态 (会让手臂被拽回待机位) */
  try{ if(REDLOAD.on || FLIPLOAD.on || DRIVE_BUSY.R || DRIVE_BUSY.L) return; }catch(e){}
  if(!m.on) return;      /* 同镜像轮询: 只看在播的源头, 静止态不覆盖本窗姿态 */
  if((m.psig||'') !== SIDES.map(sd=>sd.kf?sd.kf.length:0).join(',')) return;   // 不同计划不同步
  try{ if(JSON.stringify(m.sides)===JSON.stringify(_animSnapshot().sides)) return; }catch(e){}
  let any=false;
  PLAY.frame=(PLAY.frame||0)+1;
  SIDES.forEach(sd=>{
    const t=m.sides[sd.arm]; if(!t||!sd.kf||!sd.kf.length) return;
    const k=Math.max(0,Math.min(sd.kf.length-1, t.k|0));
    const f=Math.max(0,Math.min(1, +t.f||0));
    sd.k=k; sd.f=f; sd.done=!!t.done; any=true;
    const kf=sd.kf, a=kf[k], b=kf[Math.min(k+1,kf.length-1)];
    const arm=ARMS[sd.arm];
    if(arm){ arm.q=a.q.map((v,i)=>v+(b.q[i]-v)*f); }
    const tcp=arm?updateArm(arm):null;
    setMods(sd, k, f, tcp);
    if(sd.done) finishSide(sd);
  });
  if(any){
    /* 镜像状态不要再广播出去 (避免两个窗互相回声) */
    try{ const sig=JSON.stringify(_animSnapshot()); if(_ANIM_INIT===null) _ANIM_INIT=sig; _ANIM_LAST=sig; }catch(e){}
    draw();
  }
}
if(_ATTR_CH) _ATTR_CH.onmessage = (ev)=>{ const m=ev.data||{};
  if(m.type==='anim'){ _applyAnimState(m); return; }
  const p=m.xyz; if(p && p.length>=3) _setAttractor(p[0],p[1],p[2]); else _setAttractor(null); };
/* 轮询服务端中继 (不同浏览器/不同标签被隔离时仍能跟随动作源头) */
setInterval(()=>{
  if(PLAY && PLAY.on) return;                        // 本窗在播时以本窗为准
  fetch('/space/tray/scene/step_state.json',{cache:'no-store'}).then(r=>r.json()).then(d=>{
    if(PLAY && PLAY.on) return;
    if(!PLAY.on && (CORR.children.length || PIT_ON)) return;
    if(d && d.xyz && d.xyz.length===3 && d.age_s!=null && d.age_s<20)
      _setAttractor(d.xyz[0], d.xyz[1], d.xyz[2]);
  }).catch(()=>{});
}, 400);
const CORR = new THREE.Group(); CORR.name='corridor'; CORR.userData={noFit:true}; scene.add(CORR);
/* 双臂预测安全通道各自独立分组/状态: 左臂和右臂可同时显示, 互不覆盖 */
const FUTURE_CORR_GRP={R:new THREE.Group(), L:new THREE.Group()};
FUTURE_CORR_GRP.R.name='future_corridor_R'; FUTURE_CORR_GRP.R.userData={noFit:true}; scene.add(FUTURE_CORR_GRP.R);
FUTURE_CORR_GRP.L.name='future_corridor_L'; FUTURE_CORR_GRP.L.userData={noFit:true}; scene.add(FUTURE_CORR_GRP.L);
window.__FUTURE_CORR_STATES={R:null, L:null};
/* 动态新增障碍物(安全联锁): 运行中突然加障碍 → 关闭前方安全通道 → 急停 */
const SAFETY_OBS_GRP=new THREE.Group(); SAFETY_OBS_GRP.name='safety_extra_obstacles';
SAFETY_OBS_GRP.userData={noFit:true}; scene.add(SAFETY_OBS_GRP);
window.__SAFETY_OBSTACLES=[];
window.__SAFETY_GATE={blocked:false, id:null, reason:'', at:0, sides:[], active:false};
let CORR_I = 0, CORR_LAST = null;
function _applyCorrVisibility(){
  const on=!!CORR_VISIBLE;
  try{
    CORR.visible=on;
    FUTURE_CORR_GRP.R.visible=on;
    FUTURE_CORR_GRP.L.visible=on;
  }catch(e){}
  const b=document.getElementById('bCorr'); if(!b) return;
  b.classList.toggle('on', on);
  b.style.borderColor='#7c3aed';
  b.style.color=on?'#fff':'#7c3aed';
  b.textContent=on?'🛡 安全通道 ✓':'🛡 安全通道';
}
function _corrBtn(on){
  CORR_VISIBLE=!!on;
  CORR_WANT=!!on;
  _applyCorrVisibility();
}
function corrClear(){
  while(CORR.children.length){ const c=CORR.children.pop();
    if(c.geometry) c.geometry.dispose(); if(c.material) c.material.dispose(); }
  _applyCorrVisibility();
}
try{ _applyCorrVisibility(); }catch(e){}
function corrInfo(txt, ok){
  const e=document.getElementById('corrinfo');
  if(!e) return;                                  // 信息条已按用户要求移除
  if(!txt){ e.style.display='none'; return; }
  e.style.display='block'; e.innerHTML=txt;
  e.style.borderColor = ok===false ? '#fca5a5' : '#c4b5fd';
  e.style.color = ok===false ? '#b42318' : '#12181f';
}
function _futureCorrClearSide(side){
  const grp=FUTURE_CORR_GRP[side];
  if(grp){ while(grp.children.length){ const c=grp.children.pop();
    if(c.geometry) c.geometry.dispose(); if(c.material) c.material.dispose(); } }
  if(window.__FUTURE_CORR_STATES) window.__FUTURE_CORR_STATES[side]=null;
  if(window.__FUTURE_CORR_STATE && window.__FUTURE_CORR_STATE.side===side) window.__FUTURE_CORR_STATE=null;
}
/* 安全墙: 操作女工接近 -> 在安全通道被截断/停住的位置竖一堵墙, 明确「禁止通行」。
   墙法线沿通道切线方向(正对来路): 半透明红面 + 红色描边 + 黄色斜条纹警示带 + 字牌。 */
function _opSafetyWallMesh(side, pEnd, dir, total){
  const WS=Math.max(150, Math.min(320, (total||0)*0.35+120));
  const wg=new THREE.Group(); wg.name='safety_wall'; wg.userData={noFit:true};
  const wgeo=new THREE.PlaneGeometry(WS,WS);
  const wmat=new THREE.MeshBasicMaterial({color:0xef4444, transparent:true, opacity:0.34,
    side:THREE.DoubleSide, depthTest:false, depthWrite:false});
  const wm=new THREE.Mesh(wgeo, wmat);
  wm.position.copy(pEnd);
  wm.quaternion.setFromUnitVectors(new THREE.Vector3(0,0,1), dir);
  wm.renderOrder=1000; wm.userData={noFit:true}; wg.add(wm);
  const wle=new THREE.LineSegments(new THREE.EdgesGeometry(wgeo),
    new THREE.LineBasicMaterial({color:0xef4444, transparent:true, depthTest:false}));
  wle.position.copy(pEnd); wle.quaternion.copy(wm.quaternion);
  wle.renderOrder=1001; wle.userData={noFit:true}; wg.add(wle);
  try{
    const stPts=[];
    for(let k=-1;k<=1;k++){
      const o=k*WS*0.3;
      stPts.push(new THREE.Vector3(-WS*0.46, o-40, 1), new THREE.Vector3(WS*0.46, o+40, 1));
    }
    const sl=new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(stPts),
      new THREE.LineBasicMaterial({color:0xfbbf24, transparent:true, opacity:0.9, depthTest:false}));
    sl.position.copy(pEnd); sl.quaternion.copy(wm.quaternion);
    sl.renderOrder=1002; sl.userData={noFit:true}; wg.add(sl);
  }catch(e){}
  try{
    const cv=document.createElement('canvas'); cv.width=512; cv.height=128;
    const cx=cv.getContext('2d');
    cx.fillStyle='rgba(127,29,29,.88)'; cx.fillRect(0,0,512,128);
    cx.strokeStyle='#fecaca'; cx.lineWidth=6; cx.strokeRect(3,3,506,122);
    cx.fillStyle='#fee2e2'; cx.font='bold 52px system-ui,"Noto Sans CJK SC",sans-serif';
    cx.textAlign='center'; cx.textBaseline='middle';
    cx.fillText('⛔ 安全墙 · 禁止通行',256,64);
    const wtex=new THREE.CanvasTexture(cv); wtex.needsUpdate=true;
    const wsp=new THREE.Sprite(new THREE.SpriteMaterial({map:wtex, transparent:true,
      depthTest:false, depthWrite:false}));
    wsp.scale.set(WS*2.2, WS*0.55, 1);
    wsp.position.copy(pEnd).add(new THREE.Vector3(0,0,WS*0.62));
    wsp.renderOrder=1003; wsp.userData={noFit:true}; wg.add(wsp);
  }catch(e){}
  wg.userData.wall_mm=WS;
  return wg;
}
function _drawFutureCorridor(d){
  if(!d || !d.ok || !Array.isArray(d.path) || d.path.length<2) return;
  const side=(d.side==='L')?'L':'R';
  const grp=FUTURE_CORR_GRP[side]; if(!grp) return;
  grp.visible=!!CORR_VISIBLE;
  _futureCorrClearSide(side);
  const pts=d.path.map(q=>new THREE.Vector3(q[0],q[1],q[2]));
  const _camD=cam.position.distanceTo(pts[0]||new THREE.Vector3());
  const TUBE_R=Math.max(5.0, Math.min(34, _camD*0.0060));
  let tube=null, thin=null;
  if(pts.length>2){
    tube=new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts),
        Math.min(900, pts.length*3), TUBE_R, 8, false),
      new THREE.MeshBasicMaterial({color:(side==='L'?0xd946ef:0x7c3aed), transparent:true, opacity:0.98,
        depthTest:false, depthWrite:false}));
    tube.renderOrder=995; tube.userData={noFit:true}; grp.add(tube);
    thin=new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),
      new THREE.LineBasicMaterial({color:(side==='L'?0xa21caf:0x6d28d9), depthTest:false, transparent:true}));
    thin.renderOrder=998; thin.userData={noFit:true}; grp.add(thin);
  }
  const goalPos=d.goal?new THREE.Vector3(d.goal[0],d.goal[1],d.goal[2]):pts[pts.length-1];
  const goalMk=new THREE.Mesh(new THREE.SphereGeometry(9,16,12),
    new THREE.MeshBasicMaterial({color:0xffb020, depthTest:false, transparent:true}));
  goalMk.renderOrder=997; goalMk.position.copy(goalPos); goalMk.userData={noFit:true}; grp.add(goalMk);
  const arc=[0];
  for(let i=1;i<pts.length;i++) arc.push(arc[i-1]+pts[i].distanceTo(pts[i-1]));
  const total=arc[arc.length-1]||0;
  /* 引导功能: 沿单向通道画朝目标方向的箭头, 从当前点指向最远目标, 方向无歧义 */
  const arrows=[];
  if(total>15 && pts.length>2){
    const nA=Math.max(1, Math.min(8, Math.floor(total/140)||1));
    const coneH=Math.max(14, Math.min(42, total*0.065)), coneR=coneH*0.46;
    for(let k=0;k<nA;k++){
      const s=total*(k+1)/(nA+0.35);
      let j=1; while(j<arc.length-1 && arc[j]<s) j++;
      const a0=arc[j-1], a1=arc[j], ft=(a1>a0)?((s-a0)/(a1-a0)):0;
      const p=pts[j-1].clone().lerp(pts[j], Math.max(0,Math.min(1,ft)));
      const dir=pts[j].clone().sub(pts[j-1]);
      if(dir.lengthSq()<1e-9) continue;
      dir.normalize();
      const cone=new THREE.Mesh(new THREE.ConeGeometry(coneR, coneH, 3),
        new THREE.MeshBasicMaterial({color:0xffffff, transparent:true, opacity:0.96,
          depthTest:false, depthWrite:false}));
      cone.position.copy(p);
      cone.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0), dir);
      cone.renderOrder=999; cone.userData={noFit:true}; grp.add(cone);
      arrows.push({mesh:cone, s:s});
    }
  }
  /* 🧱 操作女工接近 -> 安全通道在此处被截断: 在截断点竖一堵「安全墙」, 禁止通行 */
  let safetyWall=null;
  if(d && d.truncated){
    try{
      const _n=pts.length;
      const _pEnd=goalPos.clone();
      const _pPrev=pts[Math.max(0,_n-2)];
      let _dir=_pEnd.clone().sub(_pPrev);
      if(_dir.lengthSq()<1e-9) _dir=new THREE.Vector3(0,0,1);
      _dir.normalize();
      safetyWall=_opSafetyWallMesh(side, _pEnd, _dir, total);
      grp.add(safetyWall);
      try{ window.__SAFETY_WALL={side:side, at:Date.now(),
        cut_mm:+((d.metrics&&d.metrics.operator_cut_mm)||0).toFixed(1),
        full_mm:+((d.metrics&&d.metrics.operator_full_len_mm)||0).toFixed(1),
        point:[+_pEnd.x.toFixed(1),+_pEnd.y.toFixed(1),+_pEnd.z.toFixed(1)],
        dir:[+_dir.x.toFixed(3),+_dir.y.toFixed(3),+_dir.z.toFixed(3)],
        size_mm:+safetyWall.userData.wall_mm.toFixed(0), mid_motion:false,
        text:'⛔ 安全墙 · 禁止通行'}; }catch(e){}
    }catch(e){}
  }
  const nSeg=tube?Math.min(900,pts.length*3):0;
  const idxCount=(tube&&tube.geometry&&tube.geometry.index)?tube.geometry.index.count:0;
  const st={side:side, corridor_id:(d&&d.corridor_id)||null,
    pts:pts.map(p=>[p.x,p.y,p.z]), arc:arc, total:total,
    tube:tube||null, thin:thin||null, goalMk:goalMk||null, arrows:arrows, wall:safetyWall||null,
    nSeg:nSeg, idxCount:idxCount, perSeg:nSeg?Math.floor(idxCount/nSeg):0,
    progress:0, hidden:false, truncated:!!(d&&d.truncated),
    truncated_cut_mm:(d&&d.metrics&&d.metrics.operator_cut_mm)||null,
    at:Date.now()};
  window.__FUTURE_CORR_STATES[side]=st;
  window.__FUTURE_CORR_STATE=st;
}
function _futureCorrProject(pts, tcp){
  let bestD=1e18, bestS=0, sRun=0;
  for(let i=1;i<pts.length;i++){
    const a=pts[i-1], b=pts[i];
    const dx=b[0]-a[0], dy=b[1]-a[1], dz=b[2]-a[2];
    const L2=dx*dx+dy*dy+dz*dz;
    let t=L2>0?((tcp[0]-a[0])*dx+(tcp[1]-a[1])*dy+(tcp[2]-a[2])*dz)/L2:0;
    t=Math.max(0,Math.min(1,t));
    const px=a[0]+dx*t, py=a[1]+dy*t, pz=a[2]+dz*t;
    const d2=(tcp[0]-px)*(tcp[0]-px)+(tcp[1]-py)*(tcp[1]-py)+(tcp[2]-pz)*(tcp[2]-pz);
    if(d2<bestD){ bestD=d2; bestS=sRun+Math.sqrt(L2)*t; }
    sRun+=Math.sqrt(L2);
  }
  return bestS;
}
/* 预测通道只能在前方: 用当前真实 TCP 在通道中心线上的投影推进裁剪线,
   已走过的管段/线/起点标记立即隐藏, 机械臂后面绝不残留安全通道。 */
window.__FUTURE_CORR_TRIM=function(side, tcp){
  const states=window.__FUTURE_CORR_STATES||{};
  const key=(side==='L'||side==='R')?side:(window.__FUTURE_CORR_STATE&&window.__FUTURE_CORR_STATE.side);
  const st=(key&&states[key])||window.__FUTURE_CORR_STATE;
  if(!st || !st.pts || st.pts.length<2) return 0;
  if(side && st.side && String(side)!==String(st.side)) return 0;
  if(!tcp || tcp.length<3) return st.progress||0;
  let sProj=0; try{ sProj=_futureCorrProject(st.pts, tcp); }catch(e){ return st.progress||0; }
  st.progress=Math.max(st.progress||0, Math.min(st.total||0, sProj));
  /* 被女工截断的短通道: 手臂走到尽头后仍保留通道末端/终点标记可见 (不整条消失),
     女工离开后恢复完整通道再由正常裁剪继续推进 */
  const trimS=st.truncated?Math.min(st.progress, (st.total||0)*0.88):st.progress;
  const frac=(st.total>0)?(trimS/st.total):1;
  if(st.tube && st.tube.geometry && st.tube.geometry.index && st.perSeg>0){
    const startSeg=Math.min(st.nSeg, Math.floor(frac*st.nSeg));
    const i0=Math.min(st.idxCount, startSeg*st.perSeg);
    st.tube.geometry.setDrawRange(i0, Math.max(0, st.idxCount-i0));
  }
  st.hidden=(!st.truncated && st.progress>=st.total-1e-6);
  if(st.thin && st.thin.geometry){
    let p0=0; while(p0<st.arc.length-1 && st.arc[p0] < trimS) p0++;
    if(st.hidden) st.thin.geometry.setDrawRange(st.pts.length, 0);
    else st.thin.geometry.setDrawRange(p0, Math.max(0, st.pts.length-p0));
  }
  if(st.tube && st.tube.geometry && st.hidden) st.tube.geometry.setDrawRange(0, 0);
  if(st.goalMk) st.goalMk.visible=!st.hidden;
  if(st.wall) st.wall.visible=!st.hidden;
  if(st.arrows) st.arrows.forEach(a=>{ if(a&&a.mesh) a.mesh.visible=(!st.hidden && a.s>trimS+2.0); });
  st.at=Date.now();
  window.__FUTURE_CORR_STATE=st;
  return st.progress;
};
window.__FUTURE_CORR_CLEAR=function(){
  ['R','L'].forEach(sd=>{ try{ _futureCorrClearSide(sd); }catch(e){} });
  window.__FUTURE_CORR_STATE=null;
  try{ if(window.__FUTURE_CORR_TRUNC){ window.__FUTURE_CORR_TRUNC.R=null; window.__FUTURE_CORR_TRUNC.L=null; } }catch(e){}
  try{ if(window.__FUTURE_CORR_FULL){ window.__FUTURE_CORR_FULL.R=null; window.__FUTURE_CORR_FULL.L=null; } }catch(e){}
};
window.__FUTURE_CORR_CLEAR_SIDE=function(side){
  try{ if(side==='L'||side==='R') _futureCorrClearSide(side); }catch(e){}
  try{ if(window.__FUTURE_CORR_TRUNC) window.__FUTURE_CORR_TRUNC[side]=null; }catch(e){}
  try{ if(window.__FUTURE_CORR_FULL) window.__FUTURE_CORR_FULL[side]=null; }catch(e){}
};
window.__FUTURE_CORR_RESTORE_FULL=function(side, tcp){
  try{
    const key=(side==='L')?'L':'R';
    const f=window.__FUTURE_CORR_FULL&&window.__FUTURE_CORR_FULL[key];
    if(!f || !Array.isArray(f.path) || f.path.length<2) return false;
    const d=Object.assign({}, f.d||{}, {
      path:f.path.map(p=>[p[0],p[1],p[2]]),
      goal:(f.goal||f.path[f.path.length-1]).slice(0,3),
      truncated:false, side:key});
    if(d.metrics){
      d.metrics=Object.assign({}, d.metrics);
      delete d.metrics.operator_truncated;
      delete d.metrics.operator_cut_mm;
      delete d.metrics.operator_full_len_mm;
      delete d.metrics.operator_cut_frac;
      delete d.metrics.operator_cut_arm_frac;
    }
    _drawFutureCorridor(d);
    try{ if(window.__FUTURE_CORR_TRIM && window.__FUTURE_CORR_STATES && window.__FUTURE_CORR_STATES[key]){
      window.__FUTURE_CORR_TRIM(key, tcp||f.path[0]);
    } }catch(e){}
    if(window.__FUTURE_CORR_TRUNC) window.__FUTURE_CORR_TRUNC[key]=null;
    try{ window.__FUTURE_CORR_LAST=Object.assign({}, window.__FUTURE_CORR_LAST||{},
      {ok:true, side:key, truncated:false, restored_full:true, points:f.path.length,
       corridor_id:f.d&&f.d.corridor_id, at:Date.now()}); }catch(e){}
    try{ if(typeof draw==='function') draw(true); }catch(e){}
    return true;
  }catch(e){ return false; }
};
window.__FUTURE_CORR_SHOW=function(d){
  try{ if(d && d.future) _drawFutureCorridor(d); else drawCorridor(d); draw(true); }catch(e){}
  const st=(d && d.side && window.__FUTURE_CORR_STATES && window.__FUTURE_CORR_STATES[d.side]) || window.__FUTURE_CORR_STATE;
  return st?{ok:true,side:st.side,n:st.pts.length,total:st.total}:{ok:false};
};
/* 调试: 仅用给定 TCP 路径走一次安全通道规划/绘制 (不移动机械臂), 用于验证女工截断与完整恢复 */
window.__FUTURE_CORR_PREVIEW_TEST=async function(side, waypoints, tag){
  try{
    await _pregenFutureCorridorSubmit(side, waypoints, {side:side}, {base:[0,0,0]}, tag||'preview', 1);
    const st=window.__FUTURE_CORR_STATES&&window.__FUTURE_CORR_STATES[side];
    return {ok:true, last:window.__FUTURE_CORR_LAST||null,
      trunc:(window.__FUTURE_CORR_TRUNC&&window.__FUTURE_CORR_TRUNC[side])||null,
      full:!!(window.__FUTURE_CORR_FULL&&window.__FUTURE_CORR_FULL[side]),
      state:st?{n:st.pts.length,total:st.total,truncated:!!st.truncated,hidden:!!st.hidden,progress:st.progress||0}:null};
  }catch(e){ return {ok:false, err:String((e&&e.message)||e)}; }
};
const _SAFETY_ENV_MM=20.0;
function _safetyNormalizeObs(obs){
  const a=obs||{};
  const id=String(a.id || ('obs_'+Date.now().toString(36)+'_'+Math.floor(Math.random()*1e4)));
  let c=null, sz=null;
  if(Array.isArray(a.xyz)) c=[+a.xyz[0],+a.xyz[1],+a.xyz[2]];
  else if(Array.isArray(a.center)) c=[+a.center[0],+a.center[1],+a.center[2]];
  else if(a.min && a.max) c=[(+a.min[0]+ +a.max[0])/2,(+a.min[1]+ +a.max[1])/2,(+a.min[2]+ +a.max[2])/2];
  if(Array.isArray(a.size)) sz=[+a.size[0],+a.size[1],+a.size[2]];
  else if(a.min && a.max) sz=[+a.max[0]- +a.min[0],+a.max[1]- +a.min[1],+a.max[2]- +a.min[2]];
  else if(Array.isArray(a.half)) sz=[2*(+a.half[0]),2*(+a.half[1]),2*(+a.half[2])];
  if(!c || !sz || c.length<3 || sz.length<3 || !isFinite(c[0]+c[1]+c[2]+sz[0]+sz[1]+sz[2]))
    throw new Error('障碍物需要 xyz/center 与 size/half/min+max (mm)');
  sz=sz.map(v=>Math.max(1,Math.abs(v)));
  return {id:id, center:c, size:sz, half:[sz[0]/2,sz[1]/2,sz[2]/2]};
}
function _safetyBoxDist(p, o){
  let s=0;
  for(let k=0;k<3;k++){
    const d=Math.abs((+p[k]) - o.center[k]) - o.half[k];
    if(d>0) s+=d*d;
  }
  return Math.sqrt(s);
}
function _safetyPathBlocked(st, o, env){
  if(!st || !Array.isArray(st.pts) || st.pts.length<2) return false;
  const e=(env==null?_SAFETY_ENV_MM:env);
  const prog=(st.progress||0);
  /* 连续线段检查: 以 2mm 步长沿剩余通道采样, 避免稀疏路径点漏掉中间侵入的障碍 */
  for(let i=1;i<st.pts.length;i++){
    const a=st.pts[i-1], b=st.pts[i];
    const sa=(st.arc&&st.arc[i-1]!=null)?st.arc[i-1]:(i-1)*4.0;
    const sb=(st.arc&&st.arc[i]!=null)?st.arc[i]:i*4.0;
    if(sb < prog - 0.5) continue;                       // 整段都在身后, 跳过
    let t0=0;
    if(prog > sa && sb > sa) t0=Math.max(0, Math.min(1, (prog-sa)/(sb-sa)));
    const segLen=Math.hypot(b[0]-a[0], b[1]-a[1], b[2]-a[2]);
    const n=Math.max(1, Math.ceil(segLen*(1-t0)/2.0));
    for(let k=0;k<=n;k++){
      const t=t0+(1-t0)*(k/n);
      const p=[a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t, a[2]+(b[2]-a[2])*t];
      if(_safetyBoxDist(p,o) <= e) return true;
    }
  }
  return false;
}
function _safetyIsActive(){
  try{ if(typeof PLAY!=='undefined' && PLAY.on) return true; }catch(e){}
  try{ if(typeof REDLOAD!=='undefined' && REDLOAD.on) return true; }catch(e){}
  try{ if(typeof FLIPLOAD!=='undefined' && FLIPLOAD.on) return true; }catch(e){}
  return false;
}
function _safetyStopNow(reason){
  try{ if(typeof REDLOAD!=='undefined') REDLOAD.on=false; }catch(e){}
  try{ if(typeof FLIPLOAD!=='undefined') FLIPLOAD.on=false; }catch(e){}
  try{ if(typeof PLAY!=='undefined') PLAY.on=false; }catch(e){}
  try{ if(typeof _SMOOTH_ARMS_TOK!=='undefined') _SMOOTH_ARMS_TOK++; }catch(e){}
  ESTOP=true;
  try{ if(typeof parkCarried==='function') parkCarried(); }catch(e){}
  try{ const el=document.getElementById('alarm');
    if(el){ el.style.display='block'; el.textContent='⛔ 安全通道关闭急停 — '+reason;
      try{ if(typeof estopBannerBtn==='function') estopBannerBtn(); }catch(e){} } }catch(e){}
  try{ if(typeof statEl!=='undefined' && statEl) statEl.textContent='⛔ 安全通道关闭急停: '+reason+' · 已停 (点 ↺ 复位场景 解除)'; }catch(e){}
  try{ if(typeof draw==='function') draw(true); }catch(e){}
}
function _safetyDrawObs(o){
  try{
    const g=new THREE.Group(); g.name='safety_obs_'+o.id; g.userData={noFit:true, safetyObs:o.id};
    const box=new THREE.Mesh(new THREE.BoxGeometry(o.size[0],o.size[1],o.size[2]),
      new THREE.MeshBasicMaterial({color:0xff1744, transparent:true, opacity:0.38,
        depthTest:false, depthWrite:false}));
    box.position.set(o.center[0],o.center[1],o.center[2]); box.renderOrder=994; box.userData={noFit:true};
    g.add(box);
    const ed=new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(o.size[0],o.size[1],o.size[2])),
      new THREE.LineBasicMaterial({color:0xff1744, depthTest:false}));
    ed.position.copy(box.position); ed.renderOrder=996; ed.userData={noFit:true}; g.add(ed);
    SAFETY_OBS_GRP.add(g);
    return g;
  }catch(e){ return null; }
}
window.__SAFETY_ADD_OBSTACLE=function(obs){
  try{
    const o=_safetyNormalizeObs(obs);
    const list=window.__SAFETY_OBSTACLES||[];
    const old=list.findIndex(x=>x.id===o.id);
    if(old>=0){ window.__SAFETY_REMOVE_OBSTACLE(o.id); }
    o.mesh=_safetyDrawObs(o);
    list.push(o); window.__SAFETY_OBSTACLES=list;
    const states=window.__FUTURE_CORR_STATES||{};
    const hit=[]; ['R','L'].forEach(sd=>{ if(_safetyPathBlocked(states[sd],o)) hit.push(sd); });
    const anyCorr=!!(states.R || states.L);
    const active=_safetyIsActive();
    let stopped=false;
    if(active || anyCorr){
      const reason='新增障碍 '+o.id+' 侵入前方预测通道'+(hit.length?(' ['+hit.join('/')+']'):' (环境已变, 安全通道失效)');
      window.__SAFETY_GATE={blocked:true, id:o.id, reason:reason, at:Date.now(),
        sides:hit.length?hit.slice():['R','L'], active:active};
      try{ if(window.__FUTURE_CORR_CLEAR) window.__FUTURE_CORR_CLEAR(); }catch(e){}
      _safetyStopNow(reason);
      stopped=true;
    }
    try{ if(typeof draw==='function') draw(true); }catch(e){}
    return {ok:true, id:o.id, active:active, anyCorridor:anyCorr, sides:hit, stopped:stopped,
      blocked:!!window.__SAFETY_GATE.blocked};
  }catch(e){ return {ok:false, err:String((e&&e.message)||e)}; }
};
window.__SAFETY_REMOVE_OBSTACLE=function(id){
  try{
    const list=window.__SAFETY_OBSTACLES||[];
    const idx=list.findIndex(x=>x.id===String(id));
    if(idx<0) return {ok:false, err:'not found'};
    const o=list[idx];
    if(o.mesh && o.mesh.parent) o.mesh.parent.remove(o.mesh);
    list.splice(idx,1);
    return {ok:true, id:String(id)};
  }catch(e){ return {ok:false, err:String((e&&e.message)||e)}; }
};
window.__SAFETY_CLOSE_CORRIDOR=function(reason){
  const why=String(reason||'安全通道关闭');
  window.__SAFETY_GATE={blocked:true, id:'manual_close', reason:why, at:Date.now(), sides:['R','L'], active:_safetyIsActive()};
  try{ if(window.__FUTURE_CORR_CLEAR) window.__FUTURE_CORR_CLEAR(); }catch(e){}
  try{ if(typeof corrClear==='function') corrClear(); }catch(e){}
  _safetyStopNow(why);
  return {ok:true, stopped:true, gate:window.__SAFETY_GATE};
};
window.__SAFETY_CLEAR_OBSTACLES=function(resetGate){
  try{
    (window.__SAFETY_OBSTACLES||[]).forEach(o=>{ if(o.mesh && o.mesh.parent) o.mesh.parent.remove(o.mesh); });
    window.__SAFETY_OBSTACLES=[];
    if(resetGate){ window.__SAFETY_GATE={blocked:false, id:null, reason:'', at:0, sides:[], active:false}; }
    try{ if(typeof draw==='function') draw(true); }catch(e){}
    return {ok:true};
  }catch(e){ return {ok:false, err:String((e&&e.message)||e)}; }
};
window.__SAFETY_STATUS=function(){
  return {gate:window.__SAFETY_GATE||null, obstacles:(window.__SAFETY_OBSTACLES||[]).map(o=>({id:o.id,center:o.center,size:o.size})),
    estop:(typeof ESTOP!=='undefined'&&!!ESTOP), active:_safetyIsActive(),
    corridors:Object.keys(window.__FUTURE_CORR_STATES||{}).filter(k=>!!window.__FUTURE_CORR_STATES[k])};
};

/* ─────────── 操作女工 (来源: /space/operator 三视图 SPEC) ───────────
   需求: 女操作工站在机器人左手(左臂 L)的桌子旁边; 不再每 10 秒循环移动,
   只在「换 tray 盘」时接近一次 → 安全报警 → 关闭左臂安全通道 → 左臂停车;
   随后远离左桌, 到远处自动解除联锁, 让机器人继续工作 (不动右臂, 不下真机).
   只挂在 scene_marvin_900_state 场景页. */
(function(){
  const OPW_PAGE = /scene_marvin_900_state/.test(location.pathname);
  /* 与 tools/space_operator_page.py::SPEC 一致 (H=1600, 头高 200, 肩宽 370, 腰宽 230, 臀宽 340, 腿根 760, 膝 455, 踝 75, 脚长 95, 臂 1330→1040→800, 深度 210/170/240) */
  const OPW_SPEC = {H:1600, headH:200, chin:1400, neckY:1350, shY:1330, shW:370,
    waistY:1000, waistW:230, hipY:860, hipW:340, crotch:760,
    kneeY:455, ankleY:75, footL:95, elbowY:1040, wristY:800,
    chestD:210, waistD:170, hipD:240};
  const OPW = {
    enabled:false, x:530.0, startY:1500.0, nearY:1180.0, triggerY:1230.0, floorZ:-750.0,
    approachMs:2200, nearMs:4000, retreatMs:2200,
    observeHoldMs:3000, nearMaxMs:60000,
    approachAt:0, alarmAt:0, proof:null,
    safeRadius:420.0, truncMaxMm:160.0,
    corrSeenAt:0, stopSeenAt:0,
    phase:'idle', phaseT0:0, triggered:false, swapCount:0, nearCount:0, alarmCount:0,
    idleYaw:Math.PI/2,   /* 待命/最开始: 脸朝 +X (与机器人前脸同向, 面向屏幕外/相机侧) */
    latch:false, labelKind:'', lastMsg:'', lastY:null, lastPhase:'', yawCur:Math.PI/2,
    group:null, parts:{}, zone:null, zoneMat:null, zoneEdge:null, zoneEdgeMat:null,
    beacon:null, labelCv:null, labelTex:null, labelSpr:null, bar:null, timer:null,
    waiters:[], events:[], spec:OPW_SPEC
  };
  window.__OPERATOR_ALARM_L = false;
  window.__ARM_SAFETY = window.__ARM_SAFETY || {R:false, L:false};
  if(typeof window.__ARM_SAFETY.L!=='boolean') window.__ARM_SAFETY.L=false;
  if(typeof window.__ARM_SAFETY.R!=='boolean') window.__ARM_SAFETY.R=false;
  function _opEase(k){ k=Math.max(0,Math.min(1,+k||0)); return k<0.5 ? 2*k*k : 1-Math.pow(-2*k+2,2)/2; }
  function _opTaper(topW, botW, depth, h, mat, z){
    const g=new THREE.CylinderGeometry(1, Math.max(0.05,botW/Math.max(0.01,topW)), 1, 12);
    g.rotateX(Math.PI/2);
    const m=new THREE.Mesh(g, mat);
    m.scale.set(topW/2, depth/2, h); m.position.z=z; return m;
  }
  function _opBand(w, d, h, z, mat){
    const g=new THREE.CylinderGeometry(1,1,1,16); g.rotateX(Math.PI/2);
    const m=new THREE.Mesh(g, mat);
    m.scale.set(w/2, d/2, h); m.position.z=z; return m;
  }
  function _opLimb(rTop, rBot, h, mat){
    const g=new THREE.CylinderGeometry(rTop, rBot, h, 10); g.rotateX(Math.PI/2);
    return new THREE.Mesh(g, mat);
  }
  function _opRoundRect(c,x,y,w,h,r){
    c.beginPath(); c.moveTo(x+r,y); c.lineTo(x+w-r,y); c.quadraticCurveTo(x+w,y,x+w,y+r);
    c.lineTo(x+w,y+h-r); c.quadraticCurveTo(x+w,y+h,x+w-r,y+h); c.lineTo(x+r,y+h);
    c.quadraticCurveTo(x,y+h,x,y+h-r); c.lineTo(x,y+r); c.quadraticCurveTo(x,y,x+r,y); c.closePath();
  }
  function _opLabelSet(kind){
    if(OPW.labelKind===kind || !OPW.labelCv) return;
    OPW.labelKind=kind;
    const cv=OPW.labelCv, c=cv.getContext('2d');
    c.clearRect(0,0,cv.width,cv.height);
    const M={
      normal:['操作女工','rgba(15,23,42,.86)','#94a3b8'],
      approach:['操作女工 → 接近左桌','rgba(180,83,9,.92)','#fed7aa'],
      retreat:['操作女工 ← 正在远离','rgba(15,23,42,.86)','#94a3b8'],
      hot:['⚠ 操作女工 接近左桌','rgba(200,20,20,.96)','#fecaca'],
      latch:['操作女工 · 左臂已停车','rgba(127,29,29,.92)','#fca5a5']
    };
    const m=M[kind]||M.normal, txt=m[0], bg=m[1], bd=m[2];
    _opRoundRect(c,6,18,cv.width-12,cv.height-36,22);
    c.fillStyle=bg; c.fill(); c.lineWidth=4; c.strokeStyle=bd; c.stroke();
    let fs=52;
    c.font='bold '+fs+'px "Noto Sans CJK SC","Microsoft YaHei",system-ui,sans-serif';
    while(c.measureText(txt).width > cv.width-30 && fs>24){
      fs-=2; c.font='bold '+fs+'px "Noto Sans CJK SC","Microsoft YaHei",system-ui,sans-serif';
    }
    c.fillStyle='#fff'; c.textAlign='center'; c.textBaseline='middle';
    c.fillText(txt, cv.width/2, cv.height/2+2);
    if(OPW.labelTex) OPW.labelTex.needsUpdate=true;
  }
  function _opBuild(){
    const matSkin=new THREE.MeshStandardMaterial({color:0xf1c27d, roughness:.65});
    const matVest=new THREE.MeshStandardMaterial({color:0xff8a1f, roughness:.45, emissive:0x4a1a00, emissiveIntensity:.35});
    const matStripe=new THREE.MeshStandardMaterial({color:0xfef08a, roughness:.35, emissive:0x665500, emissiveIntensity:.45});
    const matSleeve=new THREE.MeshStandardMaterial({color:0xbfdbfe, roughness:.7});
    const matPants=new THREE.MeshStandardMaterial({color:0x1e3a8a, roughness:.7});
    const matShoe=new THREE.MeshStandardMaterial({color:0x111827, roughness:.85});
    const matHair=new THREE.MeshStandardMaterial({color:0x1f2937, roughness:.8});
    const root=new THREE.Group(); root.name='operator_worker'; OPW.group=root; scene.add(root);
    const body=new THREE.Group(); root.add(body); OPW.parts.body=body;
    body.add(_opTaper(370,230,210,330,matVest,1165));
    body.add(_opTaper(230,340,170,140,matVest,930));
    body.add(_opBand(270,155,34,1080,matStripe));
    body.add(_opBand(336,190,34,1245,matStripe));
    body.add(_opTaper(340,300,240,130,matPants,795));
    const neck=new THREE.Mesh(new THREE.CylinderGeometry(40,44,62,10), matSkin);
    neck.rotation.x=Math.PI/2; neck.position.set(0,0,1375); body.add(neck);
    const head=new THREE.Mesh(new THREE.SphereGeometry(1,16,12), matSkin);
    head.scale.set(82,95,100); head.position.set(0,0,1500); body.add(head);
    const hair=new THREE.Mesh(new THREE.SphereGeometry(1,16,12), matHair);
    hair.scale.set(86,74,78); hair.position.set(0,40,1522); body.add(hair);
    const nose=new THREE.Mesh(new THREE.SphereGeometry(11,10,8), matSkin);
    nose.position.set(0,-93,1488); body.add(nose);
    [-30,30].forEach(function(ex){
      const eye=new THREE.Mesh(new THREE.SphereGeometry(7,8,6), matHair);
      eye.position.set(ex,-89,1512); body.add(eye);
    });
    function _opArm(sx){
      const piv=new THREE.Group(); piv.position.set(sx*152,0,1324); body.add(piv);
      const up=_opLimb(40,34,280,matSleeve); up.position.z=-140; piv.add(up);
      const fore=new THREE.Group(); fore.position.z=-280; piv.add(fore);
      const fa=_opLimb(33,27,245,matSkin); fa.position.z=-122.5; fore.add(fa);
      const hand=new THREE.Mesh(new THREE.SphereGeometry(38,10,8), matSkin);
      hand.position.z=-245; fore.add(hand);
      piv.rotation.y = -sx*0.10;
      return piv;
    }
    OPW.parts.armL=_opArm(-1); OPW.parts.armR=_opArm(1);
    function _opLeg(sx){
      const piv=new THREE.Group(); piv.position.set(sx*82,0,800); body.add(piv);
      const up=_opLimb(62,50,330,matPants); up.position.z=-165; piv.add(up);
      const lo=_opLimb(48,38,400,matPants); lo.position.z=-530; piv.add(lo);
      const shoe=new THREE.Mesh(new THREE.BoxGeometry(108,95,65), matShoe);
      shoe.position.set(0,-22,-767.5); piv.add(shoe);
      return piv;
    }
    OPW.parts.legL=_opLeg(-1); OPW.parts.legR=_opLeg(1);
    const cv=document.createElement('canvas'); cv.width=512; cv.height=128;
    OPW.labelCv=cv;
    const tex=new THREE.CanvasTexture(cv); tex.colorSpace=THREE.SRGBColorSpace; OPW.labelTex=tex;
    const sp=new THREE.Sprite(new THREE.SpriteMaterial({map:tex, transparent:true, depthTest:false, depthWrite:false}));
    sp.scale.set(540,135,1); sp.position.set(0,0,1740); sp.renderOrder=1002; sp.userData={noFit:true};
    OPW.labelSpr=sp; root.add(sp);
    const bcn=new THREE.Mesh(new THREE.SphereGeometry(28,12,8),
      new THREE.MeshBasicMaterial({color:0xff2d2d, transparent:true, opacity:0.95, depthTest:false}));
    bcn.position.set(0,0,1670); bcn.visible=false; bcn.renderOrder=1001; bcn.userData={noFit:true};
    OPW.beacon=bcn; root.add(bcn);
    const zoneMat=new THREE.MeshBasicMaterial({color:0xef4444, transparent:true, opacity:0.09,
      side:THREE.DoubleSide, depthWrite:false});
    const zone=new THREE.Mesh(new THREE.PlaneGeometry(480,280), zoneMat);
    zone.position.set(530,1195,-748.2); zone.userData={noFit:true}; zone.name='operator_safety_zone';
    scene.add(zone); OPW.zone=zone; OPW.zoneMat=zoneMat;
    const eg=new THREE.EdgesGeometry(new THREE.PlaneGeometry(480,280));
    const edgeMat=new THREE.LineBasicMaterial({color:0xef4444, transparent:true, opacity:0.45});
    const edge=new THREE.LineSegments(eg, edgeMat);
    edge.position.set(530,1195,-747.8); edge.userData={noFit:true};
    scene.add(edge); OPW.zoneEdge=edge; OPW.zoneEdgeMat=edgeMat;
    const bar=document.createElement('div'); bar.id='operatorStatusBar';
    bar.style.cssText='position:fixed;left:50%;top:10px;transform:translateX(-50%);z-index:99997;'+
      'padding:7px 14px;border-radius:999px;border:1px solid #64748b;background:rgba(15,23,42,.82);'+
      'color:#fff;font:600 13px/1.4 system-ui,"Noto Sans CJK SC",sans-serif;'+
      'box-shadow:0 2px 12px rgba(0,0,0,.35);pointer-events:none;white-space:nowrap;display:none';
    document.body.appendChild(bar); OPW.bar=bar;
  }
  function _opUpdateBar(now, phase, y){
    let txt,bg,bd;
    if(OPW.latch){
      if(phase==='retreat'){
        txt='🚨 安全报警保持 · 操作女工正在远离左桌 → 远离后恢复完整安全通道';
        bg='rgba(180,83,9,.94)'; bd='#fed7aa';
      } else if(phase==='near' && OPW.corrSeenAt && OPW.stopSeenAt){
        txt='🛑 左臂已停在截断安全通道尽头 · 女工停留观察中 (第 '+OPW.alarmCount+' 次)';
        bg='rgba(185,28,28,.96)'; bd='#fecaca';
      } else if(phase==='near' && OPW.corrSeenAt && !OPW.stopSeenAt){
        txt='🚨 已规划截断安全通道 (半段) · 等待左臂走到尽头停车…';
        bg='rgba(220,38,38,.95)'; bd='#fecaca';
      } else if(phase==='near'){
        txt='🚨 安全报警 · 女工靠桌停留 · 等待左臂规划截断安全通道…';
        bg='rgba(220,38,38,.95)'; bd='#fecaca';
      } else {
        txt='🚨 安全报警 · 操作女工接近左桌 → 左臂安全通道将被截断 (第 '+OPW.alarmCount+' 次)';
        bg='rgba(220,38,38,.95)'; bd='#fecaca';
      }
    } else if(phase==='approach'){
      txt='👷 操作女工 · 换 tray 盘 → 接近左桌 …';
      bg='rgba(180,83,9,.92)'; bd='#fed7aa';
    } else if(phase==='retreat'){
      txt='👷 操作女工 · 正在远离左桌 → 即将恢复左臂 …';
      bg='rgba(15,23,42,.82)'; bd='#64748b';
    } else {
      txt='👷 操作女工待命 · 换 tray 盘时接近左桌';
      bg='rgba(15,23,42,.82)'; bd='#64748b';
    }
    if(OPW.bar && txt!==OPW.lastMsg){
      OPW.lastMsg=txt;
      OPW.bar.textContent=txt; OPW.bar.style.background=bg; OPW.bar.style.borderColor=bd;
    }
  }
  function _opTriggerAlarm(now){
    now=(now==null)?performance.now():now;
    OPW.latch=true; OPW.alarmCount++;
    OPW.alarmAt=now;
    try{ if(window.__OPERATOR_PROOF) window.__OPERATOR_PROOF.alarm_at=Date.now(); }catch(e){}
    window.__OPERATOR_ALARM_L=true;
    window.__ARM_SAFETY=window.__ARM_SAFETY||{R:false,L:false};
    window.__ARM_SAFETY.L=true;   /* 仅限制手动关节 drive; 自动轨迹走截断安全通道在尽头等待 */
    /* 不再把左臂整臂锁死, 也不清掉已规划通道: 左臂下一次规划会按女工位置把安全通道截断成一小段,
       手臂走到截断尽头后等待; 动作途中女工接近则当前帧停住等待; 女工离开/完整通道恢复后继续. 右臂不受影响. */
    try{
      OPW.events.push({at:Date.now(), type:'operator_tray_swap_alarm', swap:OPW.swapCount,
        count:OPW.alarmCount, corridor:'L_closed', arm_stop:'L'});
      if(OPW.events.length>80) OPW.events.shift();
    }catch(e){}
    try{ if(window.__ARM_GUARD) window.__ARM_GUARD.operatorStops=(window.__ARM_GUARD.operatorStops||0)+1; }catch(e){}
    OPW.lastMsg='';
    try{ if(typeof draw==='function') draw(true); }catch(e){}
    return OPW.alarmCount;
  }
  function _opReleaseLatch(reason){
    const was=!!(OPW.latch || window.__OPERATOR_ALARM_L || (window.__ARM_SAFETY&&window.__ARM_SAFETY.L));
    OPW.latch=false;
    window.__OPERATOR_ALARM_L=false;
    if(window.__ARM_SAFETY) window.__ARM_SAFETY.L=false;
    OPW.labelKind='';
    try{ _opLabelSet('normal'); }catch(e){}
    OPW.lastMsg='';
    if(was){
      try{
        OPW.events.push({at:Date.now(), type:'operator_far_release_left_arm', swap:OPW.swapCount, reason:String(reason||'')});
        if(OPW.events.length>80) OPW.events.shift();
      }catch(e){}
    }
    try{ if(typeof draw==='function') draw(true); }catch(e){}
  }
  function _opResolveWaiters(){
    const ws=OPW.waiters.splice(0);
    ws.forEach(function(fn){ try{ fn({ok:true, completed:true, swap:OPW.swapCount}); }catch(e){} });
  }
  function _opTick(force){
    if(!OPW.enabled || !OPW.group) return;
    const now=performance.now();
    let phase=OPW.phase;
    let y=OPW.startY, moving=false, yaw=OPW.idleYaw, eased=0;
    /* 严格观察证据 (女工必须看到安全通道真的起作用才能离开):
       ① 本轮换盘开始后, 左臂确实开始规划 (fresh plan_started_at);
       ② 安全通道确实被女工截断成半段 (fresh truncated, 截断长度 < 全长的75%);
       ③ 左臂沿截断通道实际走过 (moved_mm>=8) 并停在截断尽头 (waiting=true). */
    let _corrTruncObs=false, _armStopObs=false, _planFresh=false, _proofNow=null;
    try{
      _proofNow=window.__OPERATOR_PROOF||null;
      const _t0=(_proofNow&&_proofNow.started_at)?+_proofNow.started_at:0;
      const _ps=(_proofNow&&_proofNow.plan_started_at)?+_proofNow.plan_started_at:0;
      const _tr=(_proofNow&&_proofNow.trunc_at)?+_proofNow.trunc_at:0;
      _planFresh=!!(_ps>0 && _t0>0 && _ps>=_t0);
      _corrTruncObs=!!(_planFresh && _tr>=_t0 && _proofNow.cut_mm>0 && _proofNow.full_mm>0 &&
        _proofNow.cut_mm < _proofNow.full_mm*0.75);
      const ss=window.__OPERATOR_LEFT_SAFE_STOP;
      _armStopObs=!!(ss && ss.waiting && ss.stopped_at && ss.stopped_at>=_t0 &&
        ss.corridor_truncated && ss.cut_mm>0 && ss.full_mm>0 && ss.cut_mm < ss.full_mm*0.75 &&
        (ss.moved_mm==null || ss.moved_mm>=8));
    }catch(e){}
    if(OPW.latch && (OPW.phase==='approach' || OPW.phase==='near')){
      if(_planFresh && _corrTruncObs && !OPW.corrSeenAt){
        OPW.corrSeenAt=now;
        try{ OPW.events.push({at:Date.now(), type:'truncated_corridor_observed', swap:OPW.swapCount,
          cut_mm:(_proofNow&&_proofNow.cut_mm!=null)?_proofNow.cut_mm:null,
          full_mm:(_proofNow&&_proofNow.full_mm!=null)?_proofNow.full_mm:null,
          plan_started_at:(_proofNow&&_proofNow.plan_started_at)||null,
          plan_tag:(_proofNow&&_proofNow.plan_tag)||null,
          corridor_id:(_proofNow&&_proofNow.corridor_id)||null}); if(OPW.events.length>80) OPW.events.shift(); }catch(e){}
      }
      if(OPW.corrSeenAt && _corrTruncObs && _armStopObs && !OPW.stopSeenAt){
        OPW.stopSeenAt=now;
        try{ const _ss=window.__OPERATOR_LEFT_SAFE_STOP||{};
          if(_proofNow){ _proofNow.stop_at=_ss.stopped_at||Date.now(); _proofNow.stop_tcp=_ss.tcp||null;
            _proofNow.moved_mm=_ss.moved_mm!=null?_ss.moved_mm:null; _proofNow.arm_stopped=true; }
          OPW.events.push({at:Date.now(), type:'left_arm_stopped_at_truncated_corridor', swap:OPW.swapCount,
          cut_mm:_ss.cut_mm!=null?_ss.cut_mm:null, full_mm:_ss.full_mm!=null?_ss.full_mm:null,
          cut_frac:_ss.cut_frac!=null?_ss.cut_frac:null, moved_mm:_ss.moved_mm!=null?_ss.moved_mm:null,
          tcp:_ss.tcp||null, corridor_id:_ss.corridor_id||null}); if(OPW.events.length>80) OPW.events.shift(); }catch(e){}
      }
    }
    if(phase==='approach'){
      const k=Math.min(1,Math.max(0,(now-OPW.phaseT0)/OPW.approachMs));
      eased=_opEase(k);
      y=OPW.startY+(OPW.nearY-OPW.startY)*eased;
      moving=k<1; yaw=0;
      if(!OPW.triggered && y<=OPW.triggerY){
        OPW.triggered=true; OPW.nearCount++;
        _opTriggerAlarm(now);
      }
      if(k>=1){ OPW.phase='near'; OPW.phaseT0=now; phase='near'; y=OPW.nearY; moving=false; }
    } else if(phase==='near'){
      y=OPW.nearY; moving=false; yaw=0;
      /* 停留条件: 至少 nearMs; 并且已经"看到截断半段安全通道 + 左臂停在通道尽头"后再保持 observeHoldMs 才离开;
         没有动作/无证据时最多等 nearMaxMs 兜底, 不永久卡住. */
      const _minOk=(now-OPW.phaseT0>=OPW.nearMs);
      const _evOk=!!(OPW.corrSeenAt && OPW.stopSeenAt && _corrTruncObs &&
        (now-OPW.stopSeenAt>=OPW.observeHoldMs));
      const _maxOk=(now-OPW.phaseT0>=OPW.nearMaxMs);
      if((_minOk && _evOk) || _maxOk){
        const _nearElapsed=now-OPW.phaseT0;
        OPW.phase='retreat'; OPW.phaseT0=now; phase='retreat';
        try{ const _pf=OPW.proof||{}; OPW.events.push({at:Date.now(), type:(_evOk?'operator_retreat_after_safe_stop_seen':'operator_retreat_timeout'),
          swap:OPW.swapCount, near_ms:Math.round(_nearElapsed), stop_hold_ms:OPW.stopSeenAt?Math.round(now-OPW.stopSeenAt):0,
          corr_seen:!!OPW.corrSeenAt, stop_seen:!!OPW.stopSeenAt,
          plan_started:!!_pf.plan_started_at, truncated:!!_pf.truncated,
          cut_mm:_pf.cut_mm!=null?_pf.cut_mm:null, full_mm:_pf.full_mm!=null?_pf.full_mm:null,
          moved_mm:_pf.moved_mm!=null?_pf.moved_mm:null, stop_tcp:_pf.stop_tcp||null}); if(OPW.events.length>80) OPW.events.shift(); }catch(e){}
      }
    } else if(phase==='retreat'){
      const k=Math.min(1,Math.max(0,(now-OPW.phaseT0)/OPW.retreatMs));
      y=OPW.nearY+(OPW.startY-OPW.nearY)*_opEase(k);
      moving=k<1; yaw=OPW.idleYaw;
      if(k>=1){
        OPW.phase='idle'; OPW.phaseT0=now; phase='idle'; y=OPW.startY; moving=false; yaw=OPW.idleYaw;
        if(OPW.latch) _opReleaseLatch('far');
        _opResolveWaiters();
      }
    } else {
      phase='idle'; y=OPW.startY; moving=false; yaw=OPW.idleYaw;
    }
    const hot=OPW.latch && (phase==='near' || (phase==='approach' && OPW.triggered));
    _opUpdateBar(now, phase, y);
    if(OPW.yawCur==null) OPW.yawCur=yaw;
    else {
      let d=yaw-OPW.yawCur;
      if(d>Math.PI) d-=2*Math.PI; if(d<-Math.PI) d+=2*Math.PI;
      OPW.yawCur += d*0.28;
      if(Math.abs(d)<0.004) OPW.yawCur=yaw;
    }
    const swing = moving ? Math.sin(now*0.0095)*0.38 : 0;
    const bob = moving ? Math.abs(Math.sin(now*0.0095))*10 : 0;
    OPW.group.position.set(OPW.x, y, OPW.floorZ+bob);
    OPW.group.rotation.z=OPW.yawCur;
    const p=OPW.parts;
    if(p.legL) p.legL.rotation.x = swing;
    if(p.legR) p.legR.rotation.x = -swing;
    if(p.armL){ p.armL.rotation.x = -swing*0.78; p.armL.rotation.y = 0.10; }
    if(p.armR){ p.armR.rotation.x = swing*0.78; p.armR.rotation.y = -0.10; }
    if(OPW.beacon){
      OPW.beacon.visible=!!OPW.latch;
      if(OPW.latch){
        const pulse=0.75+0.25*Math.sin(now*0.012);
        OPW.beacon.scale.setScalar(pulse);
        if(OPW.beacon.material) OPW.beacon.material.opacity=0.55+0.45*pulse;
      }
    }
    if(OPW.zoneMat) OPW.zoneMat.opacity = OPW.latch ? 0.26 : (phase==='approach' ? 0.16 : 0.09);
    if(OPW.zoneEdgeMat) OPW.zoneEdgeMat.opacity = OPW.latch ? 0.9 : (phase==='approach' ? 0.65 : 0.45);
    let lk='normal';
    if(hot) lk='hot';
    else if(OPW.latch) lk='latch';
    else if(phase==='approach') lk='approach';
    else if(phase==='retreat') lk='retreat';
    _opLabelSet(lk);
    const changed = !!force || moving || OPW.latch || phase!==OPW.lastPhase || OPW.lastY==null || Math.abs(OPW.lastY-y)>0.05;
    OPW.lastY=y; OPW.lastPhase=phase;
    if(changed){ try{ if(typeof draw==='function') draw(true); }catch(e){} }
  }
  window.__OPERATOR_GET_BLOCKER=function(){
    if(!OPW.enabled || !OPW_PAGE) return null;
    if(OPW.phase==='idle') return null;
    const y=OPW.group?OPW.group.position.y:OPW.startY;
    return {active:true, phase:OPW.phase, x:OPW.x, y:y,
      z0:OPW.floorZ, z1:OPW.floorZ+OPW_SPEC.H,
      radius:OPW.safeRadius, max_seg_mm:OPW.truncMaxMm, latch:!!OPW.latch};
  };
  window.__OPERATOR_STATUS=function(){
    return {
      enabled:OPW.enabled, page:OPW_PAGE,
      phase:OPW.phase, active:OPW.phase!=='idle',
      latch:!!OPW.latch, alarm_l:!!window.__OPERATOR_ALARM_L,
      arm_safety_L:!!(window.__ARM_SAFETY&&window.__ARM_SAFETY.L),
      swap_count:OPW.swapCount, near_count:OPW.nearCount, alarm_count:OPW.alarmCount,
      operator_block_L:!!(window.__OPERATOR_GET_BLOCKER&&window.__OPERATOR_GET_BLOCKER()),
      approach_ms:OPW.approachMs, near_ms:OPW.nearMs, retreat_ms:OPW.retreatMs,
      observe_hold_ms:OPW.observeHoldMs, near_max_ms:OPW.nearMaxMs,
      corr_seen:!!OPW.corrSeenAt, stop_seen:!!OPW.stopSeenAt,
      corr_seen_age_ms:OPW.corrSeenAt?Math.round(performance.now()-OPW.corrSeenAt):null,
      stop_seen_age_ms:OPW.stopSeenAt?Math.round(performance.now()-OPW.stopSeenAt):null,
      left_safe_stop:(window.__OPERATOR_LEFT_SAFE_STOP||null),
      proof:(OPW.proof||window.__OPERATOR_PROOF||null),
      safe_radius:OPW.safeRadius, trunc_max_mm:OPW.truncMaxMm,
      x:OPW.x, startY:OPW.startY, nearY:OPW.nearY, floorZ:OPW.floorZ,
      y:(OPW.group?+OPW.group.position.y.toFixed(1):null),
      idle_yaw_deg:+(OPW.idleYaw*180/Math.PI).toFixed(1),
      yaw_deg:+(OPW.yawCur*180/Math.PI).toFixed(1),
      face_dir:OPW.group?[+Math.sin(OPW.yawCur).toFixed(3),+(-Math.cos(OPW.yawCur)).toFixed(3)]:null,
      left_corridor:!!(window.__FUTURE_CORR_STATES&&window.__FUTURE_CORR_STATES.L),
      right_corridor:!!(window.__FUTURE_CORR_STATES&&window.__FUTURE_CORR_STATES.R),
      events:(OPW.events||[]).slice(-8)
    };
  };
  window.__OPERATOR_ON_TRAY_SWAP=function(reason){
    if(!OPW.enabled || !OPW_PAGE) return {ok:false, enabled:false, page:OPW_PAGE};
    if(OPW.phase!=='idle'){
      return {ok:true, coalesced:true, phase:OPW.phase, swap:OPW.swapCount};
    }
    OPW.phase='approach'; OPW.phaseT0=performance.now(); OPW.approachAt=OPW.phaseT0; OPW.alarmAt=0;
    OPW.triggered=false; OPW.swapCount++;
    OPW.corrSeenAt=0; OPW.stopSeenAt=0;
    try{ window.__OPERATOR_LEFT_SAFE_STOP=null; window.__OPERATOR_LEFT_SAFE_STOP_LAST=null;
      window.__FUTURE_CORR_TRUNC=window.__FUTURE_CORR_TRUNC||{R:null,L:null}; window.__FUTURE_CORR_TRUNC.L=null;
    }catch(e){}
    try{
      const _P={swap:OPW.swapCount, started_at:Date.now(), approach_at:Date.now(), alarm_at:null,
        plan_started_at:null, plan_tag:null, plan_start_tcp:null, trunc_at:null, truncated:false,
        cut_mm:null, full_mm:null, cut_frac:null, cut_arm_frac:null, corridor_id:null,
        stop_at:null, stop_tcp:null, moved_mm:null, arm_stopped:false};
      window.__OPERATOR_PROOF=_P; OPW.proof=_P;
    }catch(e){}
    OPW.labelKind=''; OPW.lastMsg='';
    try{
      OPW.events.push({at:Date.now(), type:'operator_tray_swap_approach_start', swap:OPW.swapCount, reason:String(reason||'tray_swap')});
      if(OPW.events.length>80) OPW.events.shift();
    }catch(e){}
    _opTick(true);
    return {ok:true, started:true, phase:OPW.phase, swap:OPW.swapCount};
  };
  window.__OPERATOR_WAIT_CLEAR=function(timeoutMs){
    if(!OPW.enabled || !OPW_PAGE || OPW.phase==='idle') return Promise.resolve({ok:true, idle:true});
    return new Promise(function(res){
      let done=false;
      const finish=function(v){ if(done) return; done=true; res(v); };
      OPW.waiters.push(finish);
      const ms=Math.max(1000, Math.min(15000, +timeoutMs||9000));
      setTimeout(function(){ finish({ok:true, timeout:true, phase:OPW.phase, latch:!!OPW.latch}); }, ms);
      if(OPW.phase==='idle') finish({ok:true, idle:true});
    });
  };
  window.__OPERATOR_RESET=function(){
    OPW.latch=false;
    window.__OPERATOR_ALARM_L=false;
    if(window.__ARM_SAFETY) window.__ARM_SAFETY.L=false;
    OPW.phase='idle'; OPW.phaseT0=performance.now(); OPW.triggered=false;
    OPW.corrSeenAt=0; OPW.stopSeenAt=0;
    try{ window.__OPERATOR_LEFT_SAFE_STOP=null; window.__OPERATOR_PROOF=null; OPW.proof=null; }catch(e){}
    OPW.labelKind=''; OPW.lastMsg=''; OPW.yawCur=OPW.idleYaw;
    _opResolveWaiters();
    if(OPW.enabled && OPW.group){
      OPW.group.position.set(OPW.x, OPW.startY, OPW.floorZ);
      OPW.group.rotation.z=OPW.idleYaw;
      _opTick(true);
    }
    try{ if(typeof draw==='function') draw(true); }catch(e){}
    return window.__OPERATOR_STATUS();
  };
  window.__OPERATOR_SET=function(enabled){
    const on=!!enabled && OPW_PAGE;
    OPW.enabled=on;
    if(OPW.group) OPW.group.visible=on;
    if(OPW.labelSpr) OPW.labelSpr.visible=on;
    if(OPW.zone) OPW.zone.visible=on;
    if(OPW.zoneEdge) OPW.zoneEdge.visible=on;
    if(OPW.beacon) OPW.beacon.visible=false;
    if(OPW.bar) OPW.bar.style.display=on?'block':'none';
    if(!on){
      OPW.latch=false; window.__OPERATOR_ALARM_L=false;
      if(window.__ARM_SAFETY) window.__ARM_SAFETY.L=false;
      OPW.phase='idle'; _opResolveWaiters();
      OPW.labelKind=''; OPW.lastMsg='';
    } else {
      OPW.phase='idle'; OPW.phaseT0=performance.now(); OPW.triggered=false;
      OPW.corrSeenAt=0; OPW.stopSeenAt=0;
      try{ window.__OPERATOR_LEFT_SAFE_STOP=null; window.__OPERATOR_PROOF=null; OPW.proof=null; }catch(e){}
      OPW.labelKind=''; OPW.lastMsg=''; OPW.yawCur=OPW.idleYaw;
      _opTick(true);
    }
    try{ if(typeof draw==='function') draw(true); }catch(e){}
    return {enabled:OPW.enabled, page:OPW_PAGE};
  };
  window.__OPERATOR_DEBUG={state:OPW, tick:_opTick,
    trigger:function(){ return _opTriggerAlarm(performance.now()); },
    clearLatch:function(){ _opReleaseLatch('debug'); },
    startSwap:function(){ return window.__OPERATOR_ON_TRAY_SWAP('debug'); },
    waitClear:function(ms){ return window.__OPERATOR_WAIT_CLEAR(ms); }};
  if(OPW_PAGE){
    try{
      _opBuild();
      OPW.enabled=true;
      if(OPW.bar) OPW.bar.style.display='block';
      OPW.group.position.set(OPW.x, OPW.startY, OPW.floorZ);
      OPW.group.rotation.z=OPW.idleYaw;
      _opLabelSet('normal');
      _opTick(true);
      OPW.timer=setInterval(function(){ try{ _opTick(false); }catch(e){} }, 80);
    }catch(e){
      try{ window.__OPERATOR_INIT_ERR=String((e&&e.stack)||e); }catch(_e){}
    }
  }
})();
function drawCorridor(d){
  if(d && d.future){ _drawFutureCorridor(d); return; }
  corrClear();
  if(!d||!d.ok){ corrInfo('通道计算失败: '+((d&&d.err)||'?'), false);
    statEl.textContent='安全通道计算失败: '+((d&&d.err)||'?'); return; }
  CORR_LAST=d;
  _applyCorrVisibility();
  if(PIT_ON) _applyPitFrom(d);
  const pts=d.path.map(q=>new THREE.Vector3(q[0],q[1],q[2]));
  const _camD = cam.position.distanceTo(pts[0]||new THREE.Vector3());
  const TUBE_R = Math.max(5.0, Math.min(34, _camD*0.0060));   // 紫色管比橙色货物轨迹粗一圈, 缩小视角也能看清边界
  let tube=null, thin=null;
  if(pts.length>2){
    const curve=new THREE.CatmullRomCurve3(pts);
    tube=new THREE.Mesh(new THREE.TubeGeometry(curve, Math.min(900, pts.length*3), TUBE_R, 8, false),
      new THREE.MeshBasicMaterial({color:0x7c3aed, transparent:true, opacity:0.98,
        depthTest:false, depthWrite:false}));   // 关深度: 被料盘/模块挡住就看不见了
    tube.renderOrder=995; tube.userData={noFit:true}; CORR.add(tube);
    thin=new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),
      new THREE.LineBasicMaterial({color:0x6d28d9, depthTest:false, transparent:true}));
    thin.renderOrder=998; thin.userData={noFit:true}; CORR.add(thin);
  }
  // 吸引子 = 目标槽位 (place 点, 不是后面的拔出点)
  const place=d.goal ? new THREE.Vector3(...d.goal) : (d.wps&&d.wps[4]?new THREE.Vector3(...d.wps[4].xyz):pts[pts.length-1]);
  const goal=place, start=pts[0];
  const mk=(p,c,r)=>{ const m=new THREE.Mesh(new THREE.SphereGeometry(r,16,12),
      new THREE.MeshBasicMaterial({color:c, depthTest:false, transparent:true}));
      m.renderOrder=997; m.position.copy(p); m.userData={noFit:true}; CORR.add(m); return m; };
  mk(goal, 0xffb020, 9); mk(start, 0x0891b2, 7);
  const _retw=d.wps&&(d.wps.find(w=>w.n==='retreat')||d.wps[5]);
  if(_retw && _retw.xyz){ const md=_retw.xyz;
    const g2=new THREE.BufferGeometry().setFromPoints([place, new THREE.Vector3(md[0],md[1],md[2])]);
    const l2=new THREE.Line(g2, new THREE.LineDashedMaterial({color:0xb45309, dashSize:6, gapSize:4, transparent:true, opacity:.85}));
    l2.computeLineDistances(); l2.userData={noFit:true}; CORR.add(l2);
  }
  // 斥力盒 (近邻障碍, 按包络膨胀后画线框: 这块区域进来就违约)
  const env=d.metrics.env_mm, mod=(D&&D.module)||{L:149.7,W:22.58,H:10.0};
  (d.near_obstacles||[]).forEach(o=>{
    const g=new THREE.BoxGeometry(mod.L+2*env, mod.W+2*env, mod.H+2*env);
    const e=new THREE.LineSegments(new THREE.EdgesGeometry(g),
      new THREE.LineBasicMaterial({color:0xef4444, transparent:true, opacity:0.8}));
    e.position.set(o.xyz[0], o.xyz[1], o.xyz[2]); e.userData={noFit:true}; CORR.add(e);
  });
  // 🟠 货物轨迹: 光模块自己走的那一段 (取件→抬起→过顶→放入), 不含空爪 approach/retreat
  let ghost=null, walkPts=null;
  if(d.cargo && d.cargo.path && d.cargo.path.length>2){
    const cp=d.cargo.path.map(q=>new THREE.Vector3(q[0],q[1],q[2]));
    // 用管道而不是 Line: 1px 的线在缩小的视角里几乎看不见 (老倪看不到轨迹的主因之一)
    const cl=new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(cp),
      Math.min(600, cp.length*3), Math.max(2.2, Math.min(16, _camD*0.0028)), 6, false),
      new THREE.MeshBasicMaterial({color:0xf59e0b, transparent:true, opacity:1.0,
        depthTest:false, depthWrite:false}));
    cl.renderOrder=996; cl.userData={noFit:true}; cl.name='cargoLine'; CORR.add(cl);
    const thin2=new THREE.Line(new THREE.BufferGeometry().setFromPoints(cp),
      new THREE.LineBasicMaterial({color:0xb45309, depthTest:false}));
    thin2.renderOrder=998; thin2.userData={noFit:true}; CORR.add(thin2);
    const sz=d.cargo.size||[149.7,22.58,10.0];
    const mkBox=(v,col)=>{
      const bx=new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(sz[0],sz[1],sz[2])),
        new THREE.LineBasicMaterial({color:col,transparent:true,opacity:0.95}));
      bx.position.copy(v); bx.userData={noFit:true}; CORR.add(bx);
    };
    mkBox(cp[0], 0x0891b2); mkBox(cp[cp.length-1], 0xf59e0b);
    ghost=new THREE.Mesh(new THREE.BoxGeometry(sz[0],sz[1],sz[2]),
      new THREE.MeshBasicMaterial({color:0xf59e0b, transparent:true, opacity:0.32, depthWrite:false}));
    ghost.position.copy(cp[0]); ghost.userData={noFit:true, walk:cp}; ghost.name='cargoGhost'; CORR.add(ghost);
    walkPts=cp;
  }
  CORR_WALK={ghost:ghost, path:walkPts||pts};
  const m=d.metrics;
  const head = d.n_steps
    ? ('<b>第 '+(d.step_index)+'/'+d.n_steps+' 步</b> · '+(d.step.kind||'')+' · '+(d.step.what||'')+
       (d.step.moving?(' &nbsp;<span style="color:#5b6673">'+d.step.moving+'</span>'):''))
    : ('<b>安全通道</b> · '+(d.transfer?d.transfer.mod_id:'')+' → '+(d.transfer&&d.transfer.slot?d.transfer.slot.id:'')+
       ' &nbsp; idx '+(d.idx+1)+'/'+d.n_transfers);
  corrInfo(
    head+'<br>'+
    '路径 '+m.length_mm+' mm · '+m.ticks_2mm+' 拍 (@2mm) · 最小间隙 <b>'+
    (m.min_clearance_mm==null?'—':m.min_clearance_mm)+' mm</b> '+
    (m.pass?'✓ 满足':'✗ 未达')+' 包络 '+m.env_mm+' mm'+
    (m.min_clearance_mm==null?' （这一步没有邻近障碍）':'')+'<br>'+
    (d.cargo?('<span style="color:#b45309">🟠 模块轨迹 '+d.cargo.metrics.length_mm+' mm · '+d.cargo.metrics.ticks_2mm+
      ' 拍 · 件-邻间隙 '+d.cargo.metrics.min_clearance_mm+' mm（盘内设计缝就是 '+
      d.cargo.metrics.min_clearance_mm+' mm ⇒ 只许垂直升/降, 不许横移）</span><br>'):'')+
    '<span style="color:#5b6673">全场 '+(d.field.attractors)+' 个吸引子 / 本次用到 '+d.field.obstacles_used+
    ' 个斥力盒 · 最近 '+(m.nearest||'—')+' @ '+(((m.min_at||[]).join(',')||'—'))+' · 松弛 '+m.iters+' 轮, 最大挪动 '+m.moved_mm+' mm</span>',
    m.pass);
  _corrStat(d);
}
function _pitBtn(on){
  PIT_ON=!!on;
  const b=document.getElementById('bPit'); if(!b) return;
  b.classList.toggle('on', !!on);
  b.style.borderColor='#dc2626';
  b.style.color = on ? '#fff' : '#dc2626';
  b.style.background = on ? '#dc2626' : '';
  b.textContent = on ? '◎ 引力坑 ✓' : '◎ 引力坑';
}
function _corrGoal(d){
  if(!d) return null;
  if(d.goal) return d.goal.slice();
  if(d.wps && d.wps[4] && d.wps[4].xyz) return d.wps[4].xyz.slice();
  if(d.cargo && d.cargo.place) return d.cargo.place.slice();
  if(d.path && d.path.length) return d.path[d.path.length-1].slice();
  return null;
}
function _applyPitFrom(d){
  const g=_corrGoal(d); if(!g) return false;
  _setAttractor(g[0],g[1],g[2]);
  PIT_LAST={goal:g, step:d.step||{}, step_index:d.step_index, field:d.field||{}, metrics:d.metrics||{}, cargo:d.cargo||null,
            live:!!d.live, side:d.side||null, src:(d.live?'live_goal':'corridor'), goalKind:d.goalKind||''};
  return true;
}
function _pitPickLive(){
  /* 引力坑必须跟随「当前场景正在搬的这件模块的落槽中心」= ctx.piece.dst (z=槽中心),
     不能用 __LIVE_ARMS.target: 那是 TCP 控制点 (z 高约 140mm), 会飘在 tray 上方; 也不能在多臂时乱跳. */
  try{
    const LA=window.__LIVE_ARMS||{}, now=performance.now();
    const fresh=['R','L'].map(k=>({side:k, x:LA[k]||null}))
      .filter(o=>o.x && o.x.on && Array.isArray(o.x.goal) && o.x.goal.length>=3 && o.x.t && (now-o.x.t)<3000);
    if(!fresh.length) return null;
    const pref=(typeof CORR_SIDE!=='undefined' && CORR_SIDE)?CORR_SIDE:'R';
    let pick=fresh.find(o=>o.side===pref);
    if(!pick) pick=fresh.sort((a,b)=>(b.x.t||0)-(a.x.t||0))[0];
    const x=pick.x, g=x.goal.slice(0,3).map(Number);
    if(!g.every(v=>isFinite(v))) return null;
    return {ok:true, live:true, goal:g, side:pick.side, goalKind:'piece.dst',
      step:{what:'当前件落槽目标'+(x.tag?(' · '+x.tag):''), moving:x.movingId||''},
      field:{attractors:1, obstacles_used:0, note:'当前场景实时落槽目标 (piece.dst 槽中心)'},
      engine:'scene_live_goal (/space/manifold 势场口径)'};
  }catch(e){ return null; }
}
function _pitTick(){
  if(!PIT_ON) return;
  const lv=_pitPickLive();
  if(!lv) return;
  const prev=PIT_LAST && PIT_LAST.goal;
  const changed=!prev || !prev.length ||
    Math.abs(prev[0]-lv.goal[0])>0.05 || Math.abs(prev[1]-lv.goal[1])>0.05 || Math.abs(prev[2]-lv.goal[2])>0.05 ||
    !PIT_LAST.live || PIT_LAST.side!==lv.side;
  if(_applyPitFrom(lv) && changed){
    const g=PIT_LAST.goal;
    statEl.textContent='◎ 引力坑 · 实时落槽目标 ('+g.map(v=>+v.toFixed(1)).join(', ')+') · 侧 '+lv.side+
      ' · 来源 piece.dst（当前动作落点，随件实时更新）';
    draw(true);
  }
}
function _corrStat(d){
  try{
    const m=d.metrics||{}, f=d.field||{}, eng=d.engine||'space_manifold_service.solve_corridor';
    const head=d.step_index?('第 '+d.step_index+(d.n_steps?('/'+d.n_steps):'')+' 步 '):'';
    const what=(d.step&&d.step.what)||'';
    let s='🛡 安全通道 · 流形 '+eng+' ('+(d.engine_service||'/space/manifold')+') · '+head+what+
      ' · 路径 '+m.length_mm+'mm · 包络 '+(m.env_mm!=null?m.env_mm:20)+'mm · 最小间隙 '+
      (m.min_clearance_mm==null?'—':m.min_clearance_mm+'mm')+' '+(m.pass?'✓满足':'✗未达')+
      ' · 斥力盒 '+(f.obstacles_used!=null?f.obstacles_used:0)+'（近邻 '+((d.near_obstacles||[]).length)+'）';
    if(d.cargo) s+=' · 🟠货物轨 '+d.cargo.metrics.length_mm+'mm 间隙 '+d.cargo.metrics.min_clearance_mm+'mm';
    statEl.textContent=s;
  }catch(e){}
}
async function _pitToggleHandler(){
  if(PIT_ON){
    _pitBtn(false); PIT_LAST=null; _setAttractor(null,null,null);
    statEl.textContent='◎ 引力坑已收起'; draw(true); return;
  }
  _pitBtn(true);
  /* 1) 优先用当前件真实落槽目标 (ctx.piece.dst 槽中心), 实时跟随当前动作 */
  const lv=_pitPickLive();
  if(lv && _applyPitFrom(lv)){
    const g=PIT_LAST.goal;
    statEl.textContent='◎ 引力坑 · 实时落槽目标 ('+g.map(v=>+v.toFixed(1)).join(', ')+') · 侧 '+String(lv.side||'R')+' · 来源 piece.dst（当前动作落点）';
    draw(true); return;
  }
  /* 2) 其次用最近一次安全通道的真实 goal/wps */
  if(CORR.children.length && CORR_LAST && CORR_LAST.ok && _applyPitFrom(CORR_LAST)){
    const g=PIT_LAST.goal, f=PIT_LAST.field||{};
    statEl.textContent='◎ 引力坑 · 流形引擎 '+(CORR_LAST.engine||'space_manifold_service.solve_corridor')+
      ' · 目标 ('+g.map(v=>+v.toFixed(1)).join(', ')+') · 吸引子/引力坑 '+(f.attractors||0)+
      ' · 斥力盒 '+(f.obstacles_used||0);
    draw(true); return;
  }
  try{
    const _side=(CORR_SIDE||'R');
    const r=await fetch('/space/tray/scene/corridor.json?side='+_side+'&flow=feed&ring='+LAST_LOAD_KIND,{cache:'no-store'});
    const d=await r.json();
    if(!d.ok){
      _pitBtn(false);
      statEl.textContent='◎ 引力坑: 当前场景无该目标 ('+(d.err||'流形引擎无结果')+')';
      return;
    }
    if(_applyPitFrom(d)){
      const g=PIT_LAST.goal, f=d.field||{}, m=d.metrics||{};
      statEl.textContent='◎ 引力坑 · 流形引擎 '+(d.engine||'space_manifold_service.solve_corridor')+
        ' · [当前场景] '+(d.step&&d.step.what||'')+
        ' · 目标 ('+g.map(v=>+v.toFixed(1)).join(', ')+') · 吸引子/引力坑 '+(f.attractors||0)+
        ' · 斥力盒 '+(f.obstacles_used||0)+' · 包络 '+(m.env_mm!=null?m.env_mm:20)+'mm';
      draw(true);
    } else { _pitBtn(false); statEl.textContent='◎ 引力坑: 当前场景没有目标点 (换盘/换车/下车阶段暂无载件目标)'; }
  }catch(e){ _pitBtn(false); statEl.textContent='◎ 引力坑取流形场失败: '+e; }
}
setInterval(_pitTick, 250);
let CORR_STEP = -1, CORR_WALK = {ghost:null, path:null};
function walkStep(){
  const ghost = scene.getObjectByName('cargoGhost');
  const path = ghost && ghost.userData.walk;
  if(!ghost || !path || path.length<2){ corrInfo('这一步没有模块轨迹（搬的是盘）', false); return; }
  if(ghost.userData._iv){ clearInterval(ghost.userData._iv); ghost.userData._iv=null; }
  const n=path.length, DUR=2600, t0=Date.now();
  ghost.userData.anim = true;
  ghost.userData._iv = setInterval(()=>{
    const k=Math.min(1,(Date.now()-t0)/DUR);
    const f=k*(n-1);
    let a=Math.floor(f); if(!isFinite(a)) a=0;
    a=Math.max(0, Math.min(n-2, a));
    const fr=Math.min(1, Math.max(0, f-a));
    ghost.position.lerpVectors(path[a], path[a+1], fr);
    if(k>=1){ clearInterval(ghost.userData._iv); ghost.userData._iv=null; ghost.userData.anim=false; }
  }, 33);
}
/* 当前步 → 安全通道参数: 本轮 task 计划 (有 mod/slot) 用 from/to 精确对齐; 全流程 plan 用 step 序号 */
function _corrTargetForStep(step, side){
  side=side||'R';
  const sd=(SIDES||[]).find(x=>x.arm===side)||(SIDES||[]).find(x=>x.arm==='R')||(SIDES||[])[0];
  if(!sd) return {side:side, step:0};
  const steps=((sd.plan||{}).steps)||[];
  let st=null;
  if(step!=null){
    st=steps.find(x=>x.i===step) || steps[Math.max(0,Math.min(steps.length-1,(step|0)-1))] || null;
  }
  if(!st) st=steps[0];
  if(!st) return {side:sd.arm||side, step:0};
  const t={side:sd.arm||side, step:Math.max(0,(st.i||1)-1)};
  if(st.mod && st.slot && st.mod.xyz && st.slot.xyz){
    t.frm=st.mod.xyz.join(','); t.to=st.slot.xyz.join(',');
  }
  return t;
}
async function showCorrTarget(t, tok){
  const qs=(t.frm && t.to)
    ? ('&from='+encodeURIComponent(t.frm)+'&to='+encodeURIComponent(t.to))
    : ('&step='+Math.max(0,(t.step|0)));
  try{
    const r=await fetch('/space/tray/scene/corridor.json?side='+(t.side||'R')+qs,{cache:'no-store'});
    const d=await r.json();
    if(tok!=null && tok!==CORR_TOK) return;
    if(!d.ok){ corrInfo('这一步没有可用轨迹: '+(d.err||'?'), false);
      statEl.textContent='安全通道: 这一步没有可用轨迹 ('+(d.err||'?')+')'; return; }
    drawCorridor(d); draw(true);
  }catch(e){ corrInfo('取通道失败: '+e, false); statEl.textContent='安全通道取流形引擎失败: '+e; }
}
async function showFeedCorr(side, ring, tok){
  ring = (ring==='green')?'green':'red';
  try{
    const r=await fetch('/space/tray/scene/corridor.json?side='+(side||'R')+'&flow=feed&ring='+ring,{cache:'no-store'});
    const d=await r.json();
    if(tok!=null && tok!==CORR_TOK) return;
    if(!d.ok){ corrInfo('前后运动通道不可用: '+(d.err||'?'), false);
      statEl.textContent='安全通道(前后运动): '+(d.err||'?'); return; }
    drawCorridor(d); draw(true);
  }catch(e){ corrInfo('取通道失败: '+e, false); statEl.textContent='安全通道(前后运动)取流形引擎失败: '+e; }
}
async function corridor(i){
  CORR_I = (i==null?0:i);
  corrInfo('计算中… '+(CORR_I+1));
  try{
    const r=await fetch('/space/tray/scene/corridor.json?side=R&i='+CORR_I,{cache:'no-store'});
    const d=await r.json(); drawCorridor(d); draw(true);
  }catch(e){ corrInfo('取通道失败: '+e, false); }
}
async function corridorStep(k){
  CORR_STEP=(k==null?0:k);
  corrInfo('计算中… 第 '+(CORR_STEP+1)+' 步');
  try{
    const r=await fetch('/space/tray/scene/corridor.json?side=R&step='+CORR_STEP,{cache:'no-store'});
    const d=await r.json(); drawCorridor(d); draw(true);
  }catch(e){ corrInfo('取通道失败: '+e, false); }
}
/* ── 安全通道: 每件只规划一次完整通道 (后灰桌→翻转电机→前 tray); 本件执行期间不重算 ── */
const CORR_LIVE={iv:null, busy:false, key:'', n:0, req:0, ok:0, lastMs:0, lastPiece:null};
function corrLiveStop(){ if(CORR_LIVE.iv){ clearInterval(CORR_LIVE.iv); CORR_LIVE.iv=null; } CORR_LIVE.busy=false; }
function corrLiveStart(){ /* 不再定时重算: 由 _corrPieceStart 在新的一件开始时规划一次完整通道 */ }
function _liveActForCorr(){
  if(_seqSel || PLAY.on) return null;
  const LA=window.__LIVE_ARMS||{};
  const cand=[LA.R,LA.L].filter(x=>x && x.on && x.target && x.tcp);
  if(!cand.length) return null;
  return cand[0];
}
async function corrPlanPieceOnce(piece, tok){
  piece=piece||null;
  if(!piece) return;
  if(tok!=null && tok!==CORR_TOK) return;
  const side=piece.side||'R', ring=(piece.ring==='green')?'green':'red';
  const rid=++CORR_LIVE.req; CORR_LIVE.lastMs=performance.now();
  try{
    const url='/space/tray/scene/corridor.json?side='+side+'&flow=feed&ring='+ring+
      '&from='+piece.src.map(v=>(+v).toFixed(1)).join(',')+
      '&to='+piece.dst.map(v=>(+v).toFixed(1)).join(',')+
      (piece.movingId?('&skip='+encodeURIComponent(piece.movingId)):'');
    const r=await fetch(url,{cache:'no-store'});
    const d=await r.json();
    if(rid!==CORR_LIVE.req || tok!==CORR_TOK) return;
    if(!d.ok) return;
    if(!d.step) d.step={};
    d.step.what='完整通道 · '+(ring==='green'
      ? '绿色拉环: 后灰桌 → 翻转电机 θ0→180° → 前 tray'
      : '红色拉环: 后灰桌 → 前 tray')+' · 本件规划一次';
    d.piece_planned=true;
    drawCorridor(d); draw(true);
    CORR_LIVE.key=side+'|'+ring+'|'+piece.src.join(',')+'|'+piece.dst.join(',');
    CORR_LIVE.n++; CORR_LIVE.ok++; CORR_LIVE.lastPiece=piece;
  }catch(e){}
  CORR_LIVE.busy=false;
}
function _corrPieceStart(piece){
  if(!piece || !CORR.children.length || _seqSel || PLAY.on) return;
  if(CORR_LAST && CORR_LAST.future) return;   // 保留动作前预生成的真实轨迹安全通道, 不被 feed 通道覆盖
  if(!CORR_SIDE) CORR_SIDE=piece.side||'R';
  if((piece.side||'R')!==CORR_SIDE) return;
  corrPlanPieceOnce(piece, CORR_TOK);   // 一件一次: 完整通道
}
window.__CORRLIVE=CORR_LIVE;
window.__corrPlanPieceOnce=corrPlanPieceOnce;
function on(id, fn){ const el=document.getElementById(id); if(el) el.onclick=fn; else console.warn('[scene] 按钮不存在:', id); }
on('bCorr', ()=>{
  CORR_VISIBLE = !CORR_VISIBLE;
  _applyCorrVisibility();
  try{ statEl.textContent = CORR_VISIBLE ? '🛡 安全通道: 显示' : '🛡 安全通道: 不显示'; }catch(e){}
  try{ draw(true); }catch(e){}
});
on('bTcpView', ()=>{
  const on=_tcpViewSet(!TCP_VIEW_ON);
  try{ statEl.textContent = on
    ? ('🎥 右TCP双小窗已开: ①后上方45° ②前上方45° (大地固定, 不随通道变角) · 俯视TCP点 · TCP '+JSON.stringify((TCP_VIEW_DBG.back||{}).tcp||[])+' · 主视角不受影响')
    : '🎥 右TCP视角: 两个小窗已关闭'; }catch(e){}
});
on('bPit', ()=>{ _pitToggleHandler(); });
{ const _b=document.getElementById('bStop'); if(_b) _b.onclick=()=>{ PLAY_TOK++; _MIRROR_HOLD=performance.now(); try{ if(FLIPLOAD.on||REDLOAD.on) _flipAbort(); }catch(e){} parkCarried(); PLAY.on=false; PLAY.loop=false;
  try{ _smoothArmsHome(null); }catch(e){}
  statEl.textContent='已停止 (复位到当前真机姿态)'; }; }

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
/* 渲染节流: 最长 60fps + 页面不可见时不画 (省 CPU/风扇) */
const _RL={t:0, fps:60};
/* 固定 2 倍渲染分辨率 (清晰); 不再动作时切 0.75 / 停下切 2, 避免画面时清时糊 + canvas resize 闪动.
   软渲染性能靠模块合并 (810 个模块 1 mesh/个) + 限速 + 固定刷新率解决. */
const _RPR={idle:2, move:2, cur:2};
function _setMotionPR(on){ void on; }
function draw(force){
  if(window.__SCENE_PASSIVE) return;   /* 副场景页只读, 不跑主画布渲染, 避免跟执行页抢 GPU/主线程 */
  try{ const sd=SIDES&&SIDES[0]; const kf=sd&&sd.kf;
       if(kf&&kf.length){ const cur=kf[Math.max(0,Math.min(kf.length-1, sd.k|0))];
         if(cur&&cur.step!=null) _syncStepAttractor(cur.step); } }catch(e){}
  const now=performance.now();
  /* 后台/最小化: 主画布降到 12fps 继续画 (不冻结). 页面 hidden 可能只是被别的窗口遮挡,
     操作工还在看画面; 冻结会导致一切换/一遮挡就跳一大段. CPU 仍远低于 60fps. */
  const _fps=document.hidden ? Math.min(12, _RL.fps) : _RL.fps;
  if(!force && now-_RL.t < 1000/_fps - 1) return;
  _RL.t=now;
  if(WRIST_CAM_SIDE) updateWristCam();
  try{ if(typeof window.__INTACT_VIZ_FRAME==='function') window.__INTACT_VIZ_FRAME(); }catch(e){}
  try{ if(typeof window.__BISHOP_VIZ_FRAME==='function') window.__BISHOP_VIZ_FRAME(); }catch(e){}
  renderer.render(scene, cam); PLAY.lastDraw=now;
  if(TCP_VIEW_ON) try{ _tcpPipRender(false); }catch(e){}
  try{ if(window.__REC_TAP) window.__REC_TAP(now); }catch(e){}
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
/* 硬约束(老倪要求): 代码里任何地方都不许自己改视角 —— setView 保留为空实现,
   只有用户点视图按钮/初始化时才走 setViewRaw。*/
function setView(v){ void v; return; }
function setViewRaw(v){ const a=VIEWS[v]||VIEWS.iso; V.yaw=a[0]*Math.PI/180; V.pitch=a[1]*Math.PI/180;
  document.querySelectorAll('#btns .b[data-v]').forEach(b=>b.classList.toggle('on', b.dataset.v===v));
  V.dist=FIT; fitView();
  /* 轴测默认再拉近 28%: fitView 的判据被最靠前的红车角落支配, 主体只占半个画面,
     通道/轨迹在默认视距下只有几十像素 → 用户"看不到". 仍保证不裁掉主体. */
  if(v==='iso' && !QS.get('cam') && QS.get('hmi')!=='1'){ V.dist*=0.72; place(); draw(); }
}
document.querySelectorAll('#btns .b[data-v]').forEach(b=>b.onclick=()=>setViewRaw(b.dataset.v));
{ const _b=document.getElementById('bReset'); if(_b) _b.onclick=()=>{ setViewRaw('iso'); }; }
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
  /* 7盘摆盘按钮: 本地 Three.js 固定轨迹模式 (原 teacherLoop 教师工艺), 不走状态空间 runtime / 模型.
     点击: 整页刷新复位 → 自动启动本地 teacherLoop 7 盘 (红4→绿2→黄1, 每盘30; 第7盘黄 24 后自动补黄盘到30).
     运行中再点 = 停止本地教师循环. */
  { const _b7=document.getElementById('bState');
    const _b7set=(t,busy)=>{ if(!_b7) return; _b7.textContent=t; _b7.dataset.busy=busy?'1':'0'; };
    let _syncTimer=null;
    const _syncLocal=()=>{
      const st=document.getElementById('stat');
      const t=window.__TEACHER_STATUS||{};
      let S=null; try{ S=(window.__STATE_GET&&window.__STATE_GET())||null; }catch(e){}
      const on=!!((S&&S.on)||t.on);
      const _lab=IS_STATE_PAGE?('融合 7 盘'):'7盘摆盘';
      if(on){
        const done=S?Number(S.traysDone||0):0;
        _b7set(_lab+' '+Math.min(6,done)+'/7 · '+(t.phase||'pick'), true);
        if(st) st.textContent=_lab+(IS_STATE_PAGE?'(策略+规则): ':'(固定轨迹): ')+(t.action||t.phase||'')+' · 第'+Math.min(7,done+1)+'盘';
      } else {
        _b7set(_lab, false);
        if(st && (t.phase==='done' || /7 盘|完成/.test(String(t.action||''))))
          st.textContent=IS_STATE_PAGE?('✓ 融合 7 盘完成 · 7/7 盘满 · 模式 '+((window.__FUSION&&window.__FUSION.mode)||'')):'✓ 7盘摆盘完成 · 7/7 盘满 · 教师固定轨迹';
        if(_syncTimer){ clearInterval(_syncTimer); _syncTimer=null; }
      }
    };
    const _startLocal=()=>{
      if(IS_STATE_PAGE){
        if(typeof window.__START_FUSION_RUN!=='function') return false;
        const r=window.__START_FUSION_RUN();
        if(!_syncTimer) _syncTimer=setInterval(_syncLocal,500);
        _syncLocal();
        return r;
      }
      if(typeof window.__START_TEACHER_LOCAL!=='function') return false;
      const r=window.__START_TEACHER_LOCAL();
      if(!_syncTimer) _syncTimer=setInterval(_syncLocal,500);
      _syncLocal();
      return r;
    };
    if(_b7) _b7.onclick=()=>{
      const st=document.getElementById('stat');
      if(typeof ROLE!=='undefined' && ROLE==='student'){
        if(st) st.textContent='7盘摆盘请在教师页 (role=teacher) 上启动 (学生页只做学习动作)';
        return;
      }
      if(IS_STATE_PAGE){
        const _job=(window.__FUSION&&window.__FUSION.job)||null;
        const _runBackend=!!(_job&&_job.running) || !!(window.__SS_RUNTIME_UI&&window.__SS_RUNTIME_UI.teacher_running);
        if(_runBackend){
          fetch('/space/state-space/runtime/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({abort_scene:true})}).catch(()=>{});
          _b7set('融合 7 盘', false);
          return;
        }
        try{ if(typeof window.__FUSION_SAVE_PREFS==='function') window.__FUSION_SAVE_PREFS(); }catch(e){}
        try{ localStorage.setItem('zmax_7tray_state_run','1'); }catch(e){}
        _b7set('融合 7 盘刷新复位中…', true);
        location.reload();
        return;
      }
      const t=window.__TEACHER_STATUS||{};
      let _S=null; try{ _S=(window.__STATE_GET&&window.__STATE_GET())||null; }catch(e){}
      if((_S && _S.on) || t.on){
        try{ window.__TEACHER_STOP && window.__TEACHER_STOP(); }catch(e){}
        _b7set(IS_STATE_PAGE?'融合 7 盘':'7盘摆盘', false); return;
      }
      try{ localStorage.setItem('zmax_7tray_local_fixed','1'); }catch(e){}
      _b7set('7盘摆盘刷新复位中…', true);
      location.reload();
    };
    let _auto=false;
    try{ _auto=(localStorage.getItem('zmax_7tray_local_fixed')==='1'); if(_auto) localStorage.removeItem('zmax_7tray_local_fixed'); }catch(e){}
    let _autoState=false;
    try{ _autoState=IS_STATE_PAGE && (localStorage.getItem('zmax_7tray_state_run')==='1'); if(_autoState) localStorage.removeItem('zmax_7tray_state_run'); }catch(e){}
    if(_autoState){
      const t0=Date.now();
      const tick=()=>{
        if(Date.now()-t0>=1200 && typeof window.__START_FUSION_RUN==='function'){
          _startLocal(); return;
        }
        if(Date.now()-t0<30000) setTimeout(tick,250); else _b7set('融合 7 盘', false);
      };
      tick();
    } else if(_auto){
      const t0=Date.now();
      const tick=()=>{
        if(Date.now()-t0>=1200 && typeof window.__START_TEACHER_LOCAL==='function' && typeof window.__runAltPiece==='function'){
          _startLocal(); return;
        }
        if(Date.now()-t0<20000) setTimeout(tick,250); else _b7set('7盘摆盘', false);
      };
      tick();
    } else {
      _b7set(IS_STATE_PAGE?'融合 7 盘':'7盘摆盘', false);
      /* 手动刷新(不是点按钮触发的自动开跑): 若上一轮融合/教师流程还在调度, 先把它停掉,
         否则服务端 runtime 会继续给新页面下发中段指令 ⇒ 刷新后看起来永远回不到初始状态。 */
      setTimeout(async ()=>{
        try{
          const _S=(window.__STATE_GET&&window.__STATE_GET())||null;
          if(_S && _S.on && typeof window.__TEACHER_STOP==='function') window.__TEACHER_STOP();
        }catch(e){}
        try{
          const r=await fetch('/space/state-space/runtime',{cache:'no-store'});
          const j=await r.json(); const job=(j&&j.job)||{};
          if(job.running===true){
            await fetch('/space/state-space/runtime/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({abort_scene:true})});
            try{ window.__TEACHER_STATUS={on:false,phase:'idle',action:'已刷新复位'}; }catch(e){}
            try{ statEl.textContent='页面已刷新 → 已停止上一轮融合流程, 场景回到初始状态 (要再跑请点「'+(IS_STATE_PAGE?'融合 7 盘':'7盘摆盘')+'」)'; }catch(e){}
          }
        }catch(e){}
      }, 350);
      setTimeout(()=>{ const t=window.__TEACHER_STATUS||{}; if(t.on){ if(!_syncTimer) _syncTimer=setInterval(_syncLocal,500); _syncLocal(); } }, 1200);
    }
  }
/* 复位场景 (原地, 不刷新页面/不动视角): 件全部回各自方盘(重新挂回盘内), 料盘回桌面, 车回原位 */
async function resetScene(){ PLAY_TOK++; _MIRROR_HOLD=performance.now(); PLAN_RUN=null; try{ if(window.__TRACE_RESET) window.__TRACE_RESET(); }catch(e){} try{ if(window.__FUTURE_CORR_CLEAR) window.__FUTURE_CORR_CLEAR(); }catch(e){} try{ if(window.__SAFETY_CLEAR_OBSTACLES) window.__SAFETY_CLEAR_OBSTACLES(true); }catch(e){} try{ if(window.__OPERATOR_RESET) window.__OPERATOR_RESET(); }catch(e){}
  const _savedHome={R:(ARMS.R?ARMS.R.q.slice():null), L:(ARMS.L?ARMS.L.q.slice():null)};
  try{ _flipAbort(); }catch(e){}
  try{
    PLAY.on=false; ESTOP=false;
    /* 1) 432 个件: 回各自的方盘 + 盘内原位, 全部可见 */
    const pn=D.pan, mods=(pn&&pn.mods)||[];
    mods.forEach(m=>{
      const g=MODBY_ID[m.id]; if(!g) return;
      const pz=m.pan_xyz||[m.pan[0],m.pan[1],20];
      const pm=PAN_IDX[pz.map(v=>Math.round(v*10)/10).join('|')];
      if(pm) mountTo(g, pm, m.xyz[0], m.xyz[1], m.xyz[2]);
      else { if(g.parent!==scene) scene.attach(g); g.position.set(m.xyz[0],m.xyz[1],m.xyz[2]); }
      g.visible=true;
    });
    /* 2) 方盘: 回 stack_pos 原位/朝向/层可见性 */
    ((pn&&pn.stack_pos)||[]).forEach(sp=>{
      const g=PANBY_ID[sp.id] || PAN_IDX[sp.xyz.map(v=>Math.round(v*10)/10).join('|')];
      if(!g) return;
      g.position.set(sp.xyz[0],sp.xyz[1],sp.xyz[2]);
      g.rotation.z=((pn.rot_deg||0)*Math.PI/180);
      g.visible=true;
    });
    /* 3) 桌面料盘: 回桌面原位, 从车上摘回来 */
    const _tst=(D.tray&&D.tray.stacks)?D.tray.stacks:[];
    let _pR=(_tst.find(q=>q.side==='R')||_tst[0]||{}).pos||[650,50,5];
    let _pL=(_tst.find(q=>q.side==='L')||_tst[1]||{pos:_pR}).pos||[650,450,5];
    if(ORIG_TRAY.R){ const t=ORIG_TRAY.R; if(t.parent!==scene) scene.attach(t);
      t.position.set(_pR[0],_pR[1],5); t.rotation.z=TROT; t.visible=true; TRAYBY_ID['R_tray1']=t; }
    if(ORIG_TRAY.L){ const t=ORIG_TRAY.L; if(t.parent!==scene) scene.attach(t);
      t.position.set(_pL[0],_pL[1],5); t.rotation.z=TROT; t.visible=true; TRAYBY_ID['L_tray1']=t; }
    /* 4) 车: 红车站台, 蓝车在 +X 备位 */
    if(CART2&&PARK){ CART2.group.position.set(PARK.fwd[0],PARK.fwd[1],0); CART2.pos=PARK.fwd.slice(); }
    if(CART3&&PARK){ CART3.group.position.set(PARK.st[0],PARK.st[1],0); CART3.pos=PARK.st.slice(); }
    STATION_CART='red';
    /* 5) 机械臂平滑回初始姿态 (不瞬间跳位) + 清规划缓存 */
    /* 原: a.q=a.q0.slice() 直接赋值 → 复位/启动时画面瞬移; 改由 _smoothArmsHome 逐帧限幅 */
    ROUNDTASK=null; ROUNDIKS=null; ROUNDQ=null; TASK=null; SEQON=false; seqEl.style.display='none';
    resetPanClaims();
    /* 6) 重启预览动画帧 + 看板 */
    refreshCnt(); draw(true);
    statEl.textContent='已复位: 全部方盘 ('+((D.pan&&D.pan.mods)?D.pan.mods.length:0)+' 件全部回盘) · 桌面料盘空 · 红车站台'+((CART2&&CART2.hidden)?'':'/蓝车+X备位')+' · 视角未变';
  }catch(e){ statEl.textContent='复位失败: '+e.message; }
  try{ await _smoothArmsHome(_savedHome); }catch(e){}
}
{ const _b=document.getElementById('bResetScene'); if(_b) _b.onclick=()=>resetScene(); }
document.getElementById('bPng').onclick=()=>{
  const a=document.createElement('a'); a.href=renderer.domElement.toDataURL('image/png');
  a.download='tray_scene.png'; a.click(); };
document.getElementById('bShot').onclick=function(){
  try{
    const url=renderer.domElement.toDataURL('image/png');
    statEl.textContent='上报中 …';
    fetch('/space/tray/scene/shot',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({png:url, build:BUILD, view:(document.querySelector('.b.on')||{}).textContent||'',
        cnt:document.getElementById('cnt').innerText, stat:statEl.textContent,
        alarm:(document.getElementById('alarm').textContent||''), estop:+!!ESTOP, err:_ERRLOG.slice(-4),
        plan:PLAN_RUN?('R'+((PLAN_RUN.round&&PLAN_RUN.round.steps_per_side)||{}).R+'/L'+((PLAN_RUN.round&&PLAN_RUN.round.steps_per_side)||{}).L):'none',
        play:PLAY.on, k:PLAY.k, ua:navigator.userAgent, wh:[innerWidth,innerHeight], dpr:devicePixelRatio})})
    .then(r=>r.json()).then(j=>{ statEl.textContent = j.ok ? ('画面已上报: '+j.path) : ('上报失败: '+j.err); })
    .catch(e=>{ statEl.textContent='上报失败: '+e; });
  }catch(e){ statEl.textContent='上报失败: '+e; }
};
document.getElementById('bCopy').onclick=async ()=>{
  try{ const blob=await new Promise(r=>renderer.domElement.toBlob(r,'image/png'));
       await navigator.clipboard.write([new ClipboardItem({'image/png':blob})]);
       document.getElementById('bCopy').textContent='已复制';
  }catch(err){
    const b=document.getElementById('bCopy'); b.textContent='浏览器拒绝, 用导出 PNG';
  }
  setTimeout(()=>document.getElementById('bCopy').textContent='复制图片', 1600);
};

/* ---------- 场景录制 / 播放 / 停止 / 导出 ---------- */
const REC={mr:null, stream:null, chunks:[], blob:null, url:null, t0:0, timer:null, raf:0, mime:'', opening:false, duration:0};
const _recBtn=id=>document.getElementById(id);
function _recPickMime(){
  const cand=['video/webm;codecs=vp8','video/webm;codecs=vp9','video/webm','video/mp4'];
  if(!window.MediaRecorder) return '';
  for(const m of cand){ try{ if(MediaRecorder.isTypeSupported(m)) return m; }catch(e){} }
  return '';
}
function _recFmtBytes(n){ return n>=1048576 ? (n/1048576).toFixed(2)+' MB' : Math.max(1,Math.round(n/1024))+' KB'; }
function _recOverlayOpen(){ const ov=_recBtn('recOverlay'); return !!(ov && ov.style.display==='flex'); }
function _recSync(){
  const rec=!!(REC.mr && REC.mr.state && REC.mr.state!=='inactive');
  const has=!!(REC.url || REC.remoteUrl);
  const bRec=_recBtn('bRec'), bPlay=_recBtn('bRecPlay'), bStop=_recBtn('bRecStop'), bDl=_recBtn('bRecDl');
  if(bRec){ bRec.disabled=false; if(!rec) bRec.textContent='● 录制'; }
  if(bPlay) bPlay.disabled=!(has || rec);
  if(bDl) bDl.disabled=!(has || rec);
  if(bStop) bStop.disabled=false;      /* 停止始终可点: 停止录制 / 关闭回放 / 停当前正在跑的动作 */
}
async function _recFetchLatest(){
  try{
    const r=await fetch('/space/tray/scene/rec.json',{cache:'no-store'}); const j=await r.json();
    if(j && j.ok && j.url){
      REC.remoteUrl=j.url; REC.remoteName=j.name||''; REC.remoteSize=j.size||0;
      if(!REC.url && !REC.blob) REC.url=j.url;
      _recSync();
      const info=_recBtn('recInfo');
      if(info && !REC.mr) info.textContent='服务器最近录制: '+REC.remoteName+' · '+_recFmtBytes(j.size||0)+' · 可 ▶ 播放 / ⬇ 导出视频';
      return j;
    }
  }catch(e){}
  return null;
}
window.__recFetchLatest=_recFetchLatest;
function _recCloseOverlay(){
  const ov=_recBtn('recOverlay'), v=_recBtn('recVideo');
  if(v){ try{ v.pause(); }catch(e){} }
  if(ov) ov.style.display='none';
  _recSync();
}
function _recTick(){
  const sec=((performance.now()-REC.t0)/1000);
  const b=_recBtn('bRec'); if(b) b.textContent='● 录制中 '+sec.toFixed(1)+'s';
  const info=_recBtn('recInfo'); if(info && REC.mr && REC.mr.state!=='inactive') info.textContent='录制中 '+sec.toFixed(1)+'s';
}
/* ── 录制合成: 场景画布 + 右侧可见 DOM 侧栏 (生产节拍/UPH/轨迹航点等) 画进离屏 canvas, 一键录, 无浏览器共享弹窗 ── */
function _recHudPrep(cvRect){
  const items=[];
  const roots=[];
  ['taktHud','wpp','card','lossPanel'].forEach(id=>{
    const el=document.getElementById(id); if(!el) return;
    const cs=getComputedStyle(el);
    if(cs.display==='none'||cs.visibility==='hidden') return;
    const r=el.getBoundingClientRect();
    if(r.width>2&&r.height>2) roots.push(el);
  });
  for(const root of roots){
    const rr=root.getBoundingClientRect(), cs=getComputedStyle(root);
    items.push({k:'box',x:rr.left,y:rr.top,w:rr.width,h:rr.height,
      bg:cs.backgroundColor,bd:cs.borderColor,bw:parseFloat(cs.borderTopWidth)||1,rad:parseFloat(cs.borderRadius)||6});
    const walk=(el)=>{
      const st=getComputedStyle(el);
      if(st.display==='none'||st.visibility==='hidden') return;
      const r=el.getBoundingClientRect();
      if(r.width<=0||r.height<=0) return;
      if(el.tagName==='CANVAS'){ items.push({k:'cv',el,x:r.left,y:r.top,w:r.width,h:r.height}); return; }
      if(el!==root){
        const bg=st.backgroundColor||'';
        if(bg && bg!=='transparent' && bg!=='rgba(0, 0, 0, 0)' && bg!=='rgba(0,0,0,0)'){
          items.push({k:'box',x:r.left,y:r.top,w:r.width,h:r.height,bg,
            bd:st.borderColor,bw:parseFloat(st.borderTopWidth)||0,rad:parseFloat(st.borderRadius)||3});
        }
      }
      for(const ch of el.children) walk(ch);
      for(const nd of el.childNodes){
        if(nd.nodeType!==3) continue;
        const txt=(nd.textContent||'').replace(/\s+/g,' ').trim();
        if(!txt) continue;
        items.push({k:'txt',node:nd,el,txt,font:st.font,color:st.color,align:st.textAlign,r:{left:r.left,top:r.top,width:r.width,height:r.height}});
      }
    };
    for(const ch of root.children) walk(ch);
  }
  return {items,rect:{left:cvRect.left,top:cvRect.top,width:cvRect.width,height:cvRect.height}};
}
function _recPaintHud(ctx,W,H,cvRect){
  const hud=REC.hud; if(!hud) return;
  const sx=W/cvRect.width, sy=H/cvRect.height;
  const X=v=>(v-cvRect.left)*sx, Y=v=>(v-cvRect.top)*sy;
  for(const it of hud.items){
    if(it.k==='box'){
      const x=X(it.x), y=Y(it.y), w=it.w*sx, h=it.h*sy;
      const rad=Math.max(0,(it.rad||0)*Math.min(sx,sy));
      ctx.fillStyle=it.bg;
      ctx.beginPath();
      if(ctx.roundRect) ctx.roundRect(x,y,w,h,rad); else ctx.rect(x,y,w,h);
      ctx.fill();
      if(it.bw>0){ ctx.strokeStyle=it.bd||'#e2e8ee'; ctx.lineWidth=Math.max(1,it.bw*Math.min(sx,sy)); ctx.stroke(); }
    } else if(it.k==='cv'){
      try{ ctx.drawImage(it.el, X(it.x), Y(it.y), it.w*sx, it.h*sy); }catch(e){}
    } else if(it.k==='txt'){
      const txt=(it.node.textContent||'').replace(/\s+/g,' ').trim(); if(!txt) continue;
      const r=it.r||it.el.getBoundingClientRect();
      const rx=X(r.left), ry=Y(r.top), rw=r.width*sx, rh=r.height*sy;
      ctx.save();
      ctx.beginPath(); ctx.rect(rx, ry, rw+2, rh+2); ctx.clip();
      ctx.font=it.font; ctx.fillStyle=it.color; ctx.textBaseline='middle';
      if(it.align==='right'){ ctx.textAlign='right'; ctx.fillText(txt, rx+rw, ry+rh/2); }
      else if(it.align==='center'){ ctx.textAlign='center'; ctx.fillText(txt, rx+rw/2, ry+rh/2); }
      else { ctx.textAlign='left'; ctx.fillText(txt, rx, ry+rh/2); }
      ctx.restore();
    }
  }
}
function _recCompose(now){
  const rc=REC.canvas; if(!rc || !REC.mr || !REC.mr.state || REC.mr.state==='inactive') return;
  try{
    const g=REC.geo, ctx=REC.ctx||(REC.ctx=rc.getContext('2d'));
    const t0=performance.now();
    ctx.fillStyle='#070b10'; ctx.fillRect(0,0,g.recW,g.recH);
    ctx.drawImage(renderer.domElement,0,0,g.recW,g.recH);
    _recPaintHud(ctx,g.recW,g.recH,g.cvRect);
    if(REC.track && typeof REC.track.requestFrame==='function'){ try{ REC.track.requestFrame(); }catch(e){} }
    REC.lastCap=now; REC.frames=(REC.frames||0)+1;
    REC.capMs=Math.round((REC.capMs||0)*0.85+(performance.now()-t0)*0.15);
  }catch(e){}
}
window.__REC_TAP=function(now){
  if(!REC.mr) return;
  if(REC.lastCap && now-REC.lastCap < 62) return;   /* 最多 16fps 合成: 不抢动作主线程 */
  if(window.__FPAUSE || document.hidden) return;
  _recCompose(now);
};
function _recStart(){
  if(REC.mr && REC.mr.state && REC.mr.state!=='inactive') return;
  const cv=renderer.domElement;
  if(!window.MediaRecorder || typeof cv.captureStream!=='function'){
    statEl.textContent='当前浏览器不支持录制 (需要 MediaRecorder + canvas.captureStream)'; return;
  }
  _recCloseOverlay();
  if(REC.url){ try{ URL.revokeObjectURL(REC.url); }catch(e){} REC.url=null; }
  REC.blob=null; REC.chunks=[]; REC.mime=_recPickMime();
  /* 一键录制: 场景画布 + 右侧 DOM 侧栏合成到离屏 canvas (生产节拍/UPH/轨迹航点跟着数据实时刷新) */
  const recW=Math.min(1600, Math.max(640, Math.round(cv.width||1920)));
  const recH=Math.max(2, Math.round(recW*((cv.height||recW*9/16)/(cv.width||recW))/2)*2);
  let rc=REC.canvas;
  if(!rc){ rc=document.createElement('canvas'); REC.canvas=rc; }
  rc.width=recW; rc.height=recH;
  const cvRect=cv.getBoundingClientRect();
  REC.hud=_recHudPrep(cvRect);
  REC.geo={cvRect:{left:cvRect.left,top:cvRect.top,width:cvRect.width,height:cvRect.height},recW,recH};
  REC.ctx=rc.getContext('2d'); REC.frames=0; REC.capMs=0; REC.lastCap=0; REC.manualFrames=false;
  try{
    /* 手动帧模式(0fps): 只在 draw() 真正画出新帧时合成一帧, 不再自己 rAF 循环重画 3D + 每秒重排布局 */
    REC.stream = rc.captureStream(0);
    try{ const tr=REC.stream.getVideoTracks()[0]; if(tr && typeof tr.requestFrame==='function'){ REC.track=tr; REC.manualFrames=true; } }catch(e){}
    if(!REC.manualFrames){ REC.stream=rc.captureStream(15); }
  }
  catch(e){ statEl.textContent='录制启动失败: 无法 captureStream ('+e.message+')'; return; }
  let mr;
  try{
    mr = REC.mime ? new MediaRecorder(REC.stream,{mimeType:REC.mime, videoBitsPerSecond:3_200_000})
                  : new MediaRecorder(REC.stream);
  }catch(e){
    try{ REC.stream.getTracks().forEach(t=>t.stop()); }catch(_){}
    REC.stream=null; statEl.textContent='录制启动失败: '+e.message; return;
  }
  REC.mr=mr; REC.t0=performance.now();
  mr.ondataavailable=ev=>{ if(ev.data && ev.data.size) REC.chunks.push(ev.data); };
  mr.onstop=()=>{
    try{ REC.stream && REC.stream.getTracks().forEach(t=>t.stop()); }catch(e){}
    REC.stream=null; REC.track=null; REC.manualFrames=false;
    const type=(mr.mimeType||REC.mime||'video/webm');
    REC.blob=new Blob(REC.chunks,{type:type});
    REC.chunks=[];
    if(REC.url){ try{ URL.revokeObjectURL(REC.url); }catch(e){} }
    REC.url=URL.createObjectURL(REC.blob);
    const sec=((performance.now()-REC.t0)/1000).toFixed(1);
    REC.duration=+sec;
    const ext=type.indexOf('mp4')>=0?'mp4':'webm';
    const info=_recBtn('recInfo');
    if(info) info.textContent='已录制 '+sec+'s · '+_recFmtBytes(REC.blob.size)+' · '+ext.toUpperCase()+' · 可 ▶ 播放 或 ⬇ 导出视频';
    statEl.textContent='✓ 录制完成: '+sec+'s ('+_recFmtBytes(REC.blob.size)+') · 可播放 / 导出 '+ext.toUpperCase();
    REC.mr=null;
    const _auto=REC.autoDl; REC.autoDl=false;
    _recSync();
    if(_auto){ setTimeout(()=>{ try{ _recDownload(); }catch(e){ statEl.textContent='导出失败: '+e.message; } }, 80); }
  };
  mr.start(200);
  if(REC.timer) clearInterval(REC.timer);
  REC.timer=setInterval(_recTick, 120);
  _recTick();
  /* 兜底: 场景静止(无动作->draw 不被调用)时以 ≤9fps 自渲染并合成, 保持视频时间连续; 有动作时 draw() 里的 __REC_TAP 接管, 这里跳过.
     同时每 900ms 刷新一次 HUD 布局矩形(文字框高度可能变). */
  if(REC.fbTimer) clearInterval(REC.fbTimer);
  REC.fbTimer=setInterval(()=>{
    if(!REC.mr || !REC.mr.state || REC.mr.state==='inactive') return;
    try{
      if(!REC.hudT0 || performance.now()-REC.hudT0>900){
        REC.hudT0=performance.now();
        const rr=cv.getBoundingClientRect();
        REC.hud=_recHudPrep(rr);
      }
    }catch(e){}
    try{
      const now=performance.now();
      if(!REC.lastCap || now-REC.lastCap>110){
        if(document.hidden) return;
        try{ renderer.render(scene, cam); PLAY.lastDraw=now; }catch(e){}
        _recCompose(now);
      }
    }catch(e){}
  }, 120);
  statEl.textContent='● 录制中（场景+右侧 UPH / 生产节拍）… 再点 ● 录制中 即停止并自动导出 MP4';
  _recSync();
}
function _recStop(){
  if(REC.timer){ clearInterval(REC.timer); REC.timer=null; }
  if(REC.fbTimer){ clearInterval(REC.fbTimer); REC.fbTimer=null; }
  if(REC.raf){ cancelAnimationFrame(REC.raf); REC.raf=0; }
  if(REC.mr && REC.mr.state && REC.mr.state!=='inactive'){
    try{ REC.mr.stop(); }catch(e){ statEl.textContent='停止录制失败: '+e.message; REC.mr=null; _recSync(); }
    return;
  }
  if(_recOverlayOpen()){ _recCloseOverlay(); _recSync(); return; }
  /* 无录制/无回放: 当作全局停止 — 停 融合7盘 / 教师 / 上料 / 翻面 / 播放 / 模型循环 */
  let did=false;
  try{ if((typeof REDLOAD!=='undefined' && REDLOAD.on) || (typeof FLIPLOAD!=='undefined' && FLIPLOAD.on)){ _flipAbort(); did=true; } }catch(e){}
  try{ if(typeof PLAY!=='undefined' && PLAY.on){ PLAY_TOK++; PLAY.on=false; PLAY.loop=false; did=true; } }catch(e){}
  try{ if(typeof window.__TEACHER_STOP==='function'){ const t=(window.__TEACHER_STATUS||{}); if(t.on) did=true; window.__TEACHER_STOP(); } }catch(e){}
  try{ if(typeof window.__SMOLVLA_STOP==='function'){ window.__SMOLVLA_STOP(); } }catch(e){}
  try{ if(typeof window.__INTACT_STOP==='function'){ window.__INTACT_STOP(); } }catch(e){}
  try{ const j=(window.__FUSION&&window.__FUSION.job)||null;
       if((j&&j.running) || (window.__SS_RUNTIME_UI&&window.__SS_RUNTIME_UI.teacher_running)) did=true;
       fetch('/space/state-space/runtime/stop',{method:'POST',headers:{'Content-Type':'application/json'},
         body:JSON.stringify({abort_scene:true})}).catch(()=>{}); }catch(e){}
  try{ statEl.textContent = did ? '■ 已停止当前动作 (融合/教师/上料/播放/模型循环)' : '当前没有正在录制/回放或运行中的动作'; }catch(e){}
  _recSync();
}
function _recPlay(){
  if(!REC.url){ statEl.textContent='还没有录制视频: 先点 ● 录制, 再点 ■ 停止'; return; }
  const ov=_recBtn('recOverlay'), v=_recBtn('recVideo'), info=_recBtn('recInfo');
  if(!ov || !v) return;
  REC.opening=true;
  v.src=REC.url;
  try{ v.load(); }catch(e){}
  const show=()=>{ ov.style.display='flex'; try{ const p=v.play(); if(p&&p.catch) p.catch(()=>{}); }catch(e){} _recSync(); };
  if(v.readyState>=1) show(); else {
    v.addEventListener('loadedmetadata', ()=>{ show(); }, {once:true});
    setTimeout(()=>{ if(ov.style.display!=='flex') show(); }, 500);
  }
  if(info) info.textContent='播放录制 · '+(REC.duration?REC.duration.toFixed(1)+'s · ':'')+_recFmtBytes(REC.blob?REC.blob.size:0);
  v.onloadedmetadata=()=>{ if(info && REC.blob){
    const ds=(Number.isFinite(v.duration)&&v.duration>0)? v.duration : (REC.duration||0);
    info.textContent='回放 '+ (ds? ds.toFixed(1)+'s · ':'') + _recFmtBytes(REC.blob.size);
  } };
  v.onended=()=>{ if(info) info.textContent='播放完毕 · 可点 ⬇ 导出视频'; };
}
async function _recDownload(){
  if(!REC.blob && !REC.url){ try{ await _recFetchLatest(); }catch(e){} }
  if(!REC.blob && !REC.url){ statEl.textContent='还没有录制视频: 先点 ● 录制, 再点 ■ 停止'; return; }
  const type=(REC.blob&&REC.blob.type)||'video/mp4';
  const d=new Date(), p=n=>String(n).padStart(2,'0');
  const base='tray_scene_'+d.getFullYear()+p(d.getMonth()+1)+p(d.getDate())+'_'+p(d.getHours())+p(d.getMinutes())+p(d.getSeconds());
  const info=_recBtn('recInfo');
  let href=REC.url, name=(REC.blob?base+'.webm':(REC.remoteName||base+'.mp4')), size=(REC.blob?REC.blob.size:(REC.remoteSize||0));
  if(REC.blob && type.indexOf('mp4')<0){
    /* 手机飞书不能直接放 webm(VP9): 交给本机服务转 H.264 MP4 再下载 */
    try{
      if(info) info.textContent='正在转 MP4 (H.264, 手机可直接播放)…';
      statEl.textContent='正在转 MP4 (H.264, 手机可直接播放)…';
      const r=await fetch('/space/tray/scene/rec_mp4',{method:'POST',headers:{'Content-Type':'video/webm'},body:REC.blob});
      const j=await r.json();
      if(j.ok && j.url){ href=j.url; name=j.name||(base+'.mp4'); size=j.size||size; }
      else throw new Error((j&&j.err)||'转换失败');
    }catch(e){ statEl.textContent='MP4 转换失败, 回退导出 webm: '+e.message; }
  }else if(REC.blob){ name=base+'.mp4'; }
  const a=document.createElement('a'); a.href=href; a.download=name;
  document.body.appendChild(a); a.click(); a.remove();
  if(info) info.textContent='已导出: '+name+' · '+_recFmtBytes(size);
  statEl.textContent='✓ 视频已导出: '+name+' ('+_recFmtBytes(size)+')';
}
if(_recBtn('bRec')) _recBtn('bRec').onclick=()=>{
  const on=REC.mr && REC.mr.state && REC.mr.state!=='inactive';
  if(on){ REC.autoDl=true; _recStop(); }
  else { REC.autoDl=false; _recStart(); }
};
if(_recBtn('bRecStop')) _recBtn('bRecStop').onclick=_recStop;
if(_recBtn('bRecPlay')) _recBtn('bRecPlay').onclick=_recPlay;
if(_recBtn('bRecDl')) _recBtn('bRecDl').onclick=_recDownload;
if(_recBtn('bRecDl2')) _recBtn('bRecDl2').onclick=_recDownload;
if(_recBtn('bRecClose')) _recBtn('bRecClose').onclick=_recCloseOverlay;
{ const ov=_recBtn('recOverlay'); if(ov) ov.addEventListener('click', e=>{ if(e.target===ov) _recCloseOverlay(); }); }
window.__REC=REC; window.__recStart=_recStart; window.__recStop=_recStop; window.__recPlay=_recPlay; window.__recDownload=_recDownload;
_recSync();
try{ _recFetchLatest(); }catch(e){}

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
  if(TABLE_GRAY) rows.push(['灰桌 (黑色机器人后面)',
             '<b>'+t.size_mm[0]+'×'+t.size_mm[1]+'×'+t.size_mm[2]+'</b> 台面, 台高 '+t.spec.H+' <span style="color:#9aa3ad">(灰色)</span>',
             '同 space_table_page.SPEC · @['+TABLE_GRAY.pos.map(v=>+v.toFixed(1)).join(', ')+'] · 小车后方 60mm 缝']);
  rows.push(['小车','<b>'+c.size_mm[0]+'×'+c.size_mm[1]+'×'+c.size_mm[2]+'</b>, 本体 '+c.spec.HB+'+板 '+c.spec.plateT+
             ', 轮 φ'+c.spec.wheelD+'×4','space_cart_page.SPEC (CHS) @['+c.pos_mm.join(', ')+']']);
  rows.push(['箱体小车 (桌子对面)','<b>'+c.size_mm[0]+'×1000×'+c.size_mm[2]+'</b> <span style="color:#93c5fd">(蓝色)</span>, 本体 '+c.spec.HB+'+板 '+c.spec.plateT+
             ', 轮 φ'+c.spec.wheelD+'×4 · 绕 Z 转 180°(前脸/HMI 朝本侧) · <b>车宽 Y 800→1000</b> (原 800 装不下两盘: 380×2 + 柱法兰 189 = 949)',
             'space_cart_page.SPEC (CHS) + 车宽加宽 @['+(CART2&&CART2.pos?CART2.pos.join(', '):'—')+']']);
  rows.push(['红车 (备车, 与蓝车同规格)','<b>600×1000×750</b> <span style="color:#fca5a5">(红色)</span>, 本体 680+板 20, 轮 φ150×4 · 绕 Z 转 180° · 车宽 Y 1000 (装两盘) · 顶视相机 (立柱 φ140×328 + 法兰 + 中座, 相机装在柱边 x=+57.5 俯35°, 镜头朝 −X) · <b>仅一侧 6 层空 tray 备料垛</b> (R 侧 / 世界 y=-50, 每层 +10mm, z=5..55) · 右侧 L 侧 (世界 y=+550, 画面右) 6 层 tray 已删除 · ⑥ 下车每边取最上层 1 只 (6→5)',
           'space_cart_page.SPEC 同蓝车几何 · 停车位 @[1300, -900] · ⑤ 换车 与站台车对开上位']);
  rows.push(['蓝车载料盘 ×2','<b>545×380×10</b> · 3 排 × 10 槽 = 30 槽/盘 · 顶视相机左右各一只 (y=∓300, 与柱法兰留 15.5) · 与桌上料盘同一份 space/tray 几何 (clone)',
             'space_tray_page.SPEC (MOD30) · 坐在蓝车顶板 z=0']);
  rows.push(['顶视相机 (桌子对面 · 蓝车)',
             '<b>立柱 φ140 × h328</b> + 法兰 φ189×12 + 中座 18×36 + 相机 <b>90×25×25</b> 装在柱边 (中心 x=+57.5, 镜头 x≈74.9 越出柱边) 俯角 35° · 车转 180° 后镜头朝 <b>−X</b> (与本侧机器人对向)',
             'space/topcam SPEC · 装在对面箱体顶板 z=0 · 同一按钮开关']);
  rows.push(['顶视相机 (具身智能第三视角)',
             '<b>立柱 φ140 × h328</b> (=1轴高) 立两臂原心中线 y=+250 · 法兰 φ189×12 · 中座 18×36 · 相机 <b>90×25×25</b> 装在立柱 +X 边缘 (中心 x=+57.5, 外沿平齐柱边 70, 镜头 x≈74.9 越出柱边) 俯角 35° 朝 +X · FOV 87°×58°',
             'space/topcam SPEC (=8797 tcp-ar.html TCAM + axis1H) · 装在箱体顶板 z=0 · 「📷 顶视相机」按钮可关']);
  rows.push(['环形相机安装圈 (顶视相机上方)',
             '<b>φ200 环形圈</b> (OD200 / ID168 / 厚14, z=433..447) · 环<b>前(+X)</b> / <b>后(−X)</b> 各 1 只相机 <b>90×25×25</b> 俯角 35° 分别向前/向后看 · 两侧 <b>细长钢条 22×4×L118</b> 从立柱 φ140 两侧抱箍 (z=306..326, 2×M5/侧) 斜上到环底, 环顶 2×M5 压住钢条',
             '装在黑色机器人顶视相机 (立柱 φ140×328) 上方 · 相机同 space/topcam SPEC · 后相机 = HMI ⑥ 后视窗 ?cam=rearcam']);
  { const t=D.tray, ts=t.spec, tr=TRAYS[0]||{rot:0}, npos=(t.pos_mm||[]).length;
    rows.push(['料盘 (space/tray) ×'+npos,
             '<b>'+ts.Lx+'×'+ts.Ly+'×'+ts.T+'</b> · '+ts.nX+' 排 × '+ts.nY+' 槽 = '+(ts.nX*ts.nY)+
             ' 槽/盘 · 共 '+((t.pos_mm||[]).length*ts.nX*ts.nY)+' 槽'+
             (tr.rot?' · 横放':' · 竖放(长边沿桌深 X)')+' · 缝 '+(t.gap_mm||0)+'mm',
             'space_tray_page.SPEC (MOD30) @桌心并排 '+(t.pos_mm||[]).map(p=>'['+p.join(', ')+']').join(' / ')]); }
  if(D.pan && D.pan.spec){ const ps=D.pan.spec, np=(D.pan.pos_mm||[]).length, md=D.module||{};
    const stk=(D.pan.stack_pos||[]).length, lv=(D.pan_stack&&D.pan_stack.levels)||8;
    rows.push(['方盘 (space/pan) ×'+(stk||np),
             '<b>'+ps.L+'×'+ps.W+'×'+ps.H+'</b> · 横放 · 桌面 4 只 + 架子车顶 2 组 × 8 只 = '+(stk||np)+' 只方盘, 每只 '+(md.n||0)+' 个模块, 共 '+((D.pan.mods||[]).length)+' 个 (架子车/灰桌满盘; 黄桌桌面 4 盘分别 3/4/5/6 不满) ',
             'space_pan_page.SPEC (CARRY.JOBS.box.pan) + 光模块 8797 MOD30 (金属/塑料/绿拉环) 每盘 12 个全满 @基位'+
             (D.pan.pos_mm||[]).map(p=>'['+p.join(', ')+']').join(' / ')]); }
  Object.entries(D.arms&&D.arms.arms||{}).forEach(([k,a])=>{
    if(k==='R') rows.push(['末端执行器 Festo OVEH + VAS-15 (双臂)',
      '法兰 <b>⌀63×12</b> (ISO 9409-1-50-4-M6) → <b>OVEH 107.3×50×49.6</b> (415 g · 92% · 18 L/min) → <b>VAS-15 ⌀15 · L20 · 8.5 N</b> (吸嘴端面离 TCP 81.6)',
      '真值同 /space/ee (Festo 297464 样本 + VAS 样本) · 已去掉末端黄色光模块占位(比例失真) · 末端只表示执行器本身']);
    rows.push(['单臂 '+k, '<b>待机位 q</b>=['+a.q_deg.map(v=>v.toFixed(1)).join(', ')+']° · 基座 ['+a.base_mm.join(', ')
      + ']' + (a.q_real_deg?' · 真值 q=['+a.q_real_deg.map(v=>v.toFixed(1)).join(', ')+']°':'') + '',
               'FK 关节链 (urdf), q 来自 '+(D.arms.src||'ar_mj_q.json')+' · 段半径 58→14mm 视觉口径']);
  });
  if(D.rack && D.rack.spec){ const rs=D.rack.spec;
    rows.push(['三层小架子车 (space/rack) ×2',
             '<b>'+rs.L+'×'+rs.W+'×'+rs.H+'</b> · 三层板顶面 '+rs.levels.join(' / ')+' (与桌面同高 z=0) · 立柱 '+rs.post+'² · 脚轮 φ'+rs.casterD+'×4',
             'space_rack_page.SPEC · 落位 ['+D.rack.pos_mm.join(', ')+'] (灰桌后面与灰桌对齐 x=-660, 桌端外侧 y=-825/+1325, 台面贴 50mm) · 架顶放 2 组 × 8 只空方盘 = '+D.rack.n_pans+' 只']); }
  if(PLAN && PLAN.ok){
    rows.push(['上料动作 (右臂 R)',
      '<b>'+PLAN.n+' 步</b> = '+PLAN.n_mod+' 上料 + '+PLAN.n_pan+' 换盘 + '+PLAN.n_tray+' 加 tray · 每步: 夹起 → 抬 '+PLAN.up_mm+'mm → 平移 → 对准(Δ0°) → 下降 '+PLAN.up_mm+'mm → 放入; 换盘 = 空盘→架子车存货位 + 架上满盘→上料位 (@600mm/s); 满 30 槽自动加 tray (6 层) · 合计 '+PLAN.summary_t_s+'s @模块'+PLAN.speed_mm_s+'/换盘'+(PLAN.speed_pan_mm_s||600)+'mm/s',
      'plan.json (服务端按真源几何编排; IK 残差 ≤2.6mm; 播完 180/180 落槽误差 ≤0.05mm, 6 只 tray 叠满) 点「② 上料」']);
  }
  const tot=TRAYS.reduce((a,x)=>a+x.n,0);
  rows.push(['合计','桌子 2 · 小车 '+((CART?1:0)+(CART2?1:0)+(CART3?1:0))+' · 单臂 '+Object.keys((D.arms&&D.arms.arms)||{}).length+
             ' · 顶视相机 '+[TOPCAM,TOPCAM2,CART3&&CART3.cam].filter(o=>o&&o.visible).length+' · 料盘 '+(TRAYS.length+((CART3&&CART3.stacks)?(CART3.stacks.R.length+CART3.stacks.L.length):0))+' (桌上 '+TRAYS.length+' + 红车 R侧 '+((CART3&&CART3.stacks)?CART3.stacks.R.length:0)+' 层 / L侧 '+((CART3&&CART3.stacks)?CART3.stacks.L.length:0)+' 层; 右侧原6层已删) · 槽 '+tot+' · 方盘 '+PANS.length+' (桌面 '+((D.pan.pos_mm||[]).length)+' + 架顶 '+((D.rack&&D.rack.n_pans)||0)+') · 架子车 2 · 光模块 '+((D.pan&&D.pan.mods||[]).length), '—']);
  if(listEl){
    listEl.innerHTML = '<table>'+rows.map(r=>'<tr><td class="k">'+r[0]+'</td><td>'+
      r[1]+'<div class="mono" style="color:#8b95a1">'+r[2]+'</div></td></tr>').join('')+'</table>';
  }
}
renderCard();

/* ---------- 自查句柄 ---------- */
cam.layers.enable(1);   /* 主视图渲染胸前相机面板 (layer1); HMI 小视角 camera 保持 layer0 不渲染, 环前窗口无灰块 */
window.__S = {renderer, cam, scene, arms:ARM_PTS, data:D, V, TARGET, boxAll, CEN, SIZE, FIT, TOPCAM, TOPCAM2, CART2, CART3, PARK, TABLE_GRAY,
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
  resetArm(side){ const a=ARMS[side]; if(!a) return null; try{ _smoothArmsHome(null); }catch(e){} const t=updateArm(a); draw(); return t?[t.x,t.y,t.z]:null; },
  setFlipTheta, flipTheta(){ return FLIP_UNITS.length?FLIP_UNITS[0].theta:0; }, flipMotors:FLIP_UNITS,
  flipLoad:(opt)=>runFlipLoad(opt||{}), flipState:()=>({on:FLIPLOAD.on,done:FLIPLOAD.done,total:FLIPLOAD.total,lastErr:FLIPLOAD.lastErr}),
  armQ(side){ return ARMS[side]? ARMS[side].q.slice():null; },
  armBase(side){ return ARMS[side]? ARMS[side].base.slice():null; },
  armTcp(side){ return ARMS[side]&&ARMS[side].tcp? ARMS[side].tcp.slice():null; },
  exec(){ return {on:EXEC.on, force_src:EXEC.force_src, calls:EXEC.calls, last:window.__EXEC_LAST,
    sides:SIDES.map(function(sd){ const e=sd.exec||{}; return {arm:sd.arm, step:e.step, ready:!!e.ready,
      corridor_id:e.corridor_id||null, calls:e.calls||0, delta:e.delta||null, corr_off:e.corr_off||null,
      q_bias:e.qBias||null, last_tcp:e.last_tcp||null, last_tgt:e.last_tgt||null, s_hint:e.sHint, last_qd:e.last_qd||null, last_fk:e.last_fk, last_ikres:e.last_ikres, last_hint:e.last_hint, last_target:e.last_target, engine:e.engine||null, error_norm_mm:e.error_norm_mm, error_mm:e.error_mm, warning:e.warning,
      s_mm:e.s_mm, index:e.index, error:e.error||null}; })}; },
  stepInfo(){
    /* HMI 跟随教师循环 (marvin): 把教师 STATE 映射成 HMI 需要的 stepInfo 口径 */
    try{
      const ts=(window.__STATE_GET && window.__STATE_GET());
      if(ts){
        const td=Math.max(0,Math.min(7, ts.traysDone||0));
        const nstep=210, on=!!ts.on;
        const st=window.__TEACHER_STATUS||{};
        let busy=0; try{ const oc=trayOccupancy(); busy=Math.max((oc.R&&oc.R.busy)||0,(oc.L&&oc.L.busy)||0); }catch(e){}
        let modDone=Math.max(0, Math.min(210, td*30 + busy));
        if(!on && td>=7) modDone=210;
        const step=Math.min(nstep, Math.max(1, modDone + ((on && modDone<nstep)?1:0)));
        const alt=st.alt||ts.alt||FIRST_KIND;
        const what=(st.action && st.action.length) ? st.action : (!on ? '教师已停止' : (alt==='yellow' ? '黄色拉环 · 薄片夹摆盘' : (alt==='red' ? '红色拉环 · 直入 tray' : '绿色拉环 · 翻面摆盘')));
        const proc=(st.proc!=null)?st.proc:(modDone>=210?4:1);
        let takt=0, activeMs=0, cnt=0; try{ const T=window.__TAKT_STATE||{}; takt=Number(T.shownAvg)||0; activeMs=Number(T.activeMs)||0; cnt=Number(T.count)||0; if(!takt && cnt>0 && activeMs>0) takt=activeMs/1000/cnt; }catch(e){}
        return {k:0, n:0, step, nstep, kind:'mod', phase:'load', what,
                done:!on && td>=7, on, speed:1, alt, traysDone:td, yellowReady:!!ts.yellowReady,
                proc, modDone, ctSec:takt, uph:takt>0?(3600/takt):0, activeMs, count:cnt,
                trayNo:Math.min(7,td+1), round:st.round||ts.round||1};
      }
    }catch(e){}
    if(IS_MARVIN_VARIANT){
      return {k:0, n:0, step:1, nstep:210, kind:'mod', phase:'load', what:'待机 · 点击 ▶ 开始', done:false, on:false,
              speed:1, alt:FIRST_KIND, traysDone:0, yellowReady:false, proc:0, modDone:0, ctSec:0, uph:0,
              activeMs:0, count:0, trayNo:1, round:1};
    }
    const sd=SIDES[0]; if(!sd||!sd.kf) return null; const kf=sd.kf, cur=kf[sd.k];
    const st=sd.plan.steps[cur.step-1]||{}; return {k:sd.k, n:kf.length, step:cur.step, nstep:sd.plan.n,
    kind:st.kind, phase:st.phase, what:st.what||cur.wp, done:!!sd.done, on:PLAY.on, speed:PLAY.speed}; },
  frameAge(){ return PLAY&&PLAY.lastDraw? (performance.now()-PLAY.lastDraw)/1000 : null; },
  setAttractor(x,y,z){ _setAttractor(x,y,z); return (ATTRA&&ATTRA.visible)? ATTRA.position.toArray() : null; },
  wristFrame(side,w,h){ return renderViewFrame(side,w,h); },
  applyHomePose(Rdeg,Ldeg){
    const mp={R:Rdeg, L:Ldeg}; let n=0;
    ['R','L'].forEach(k=>{
      const a=ARMS[k], d=mp[k];
      if(!a || !Array.isArray(d) || d.length!==6) return;
      const q=d.map(v=>v*Math.PI/180);
      a.q=q.slice(); a.q0=q.slice(); updateArm(a); n++;
    });
    if(n){ try{ _MIRROR_HOLD=performance.now(); }catch(e){} try{ draw(true); }catch(e){} }
    return n;
  },
  viewFrame(name,w,h){ return renderViewFrame(name,w,h); },
  viewSig(){ return SIDES.map(sd=>((sd.k|0)+':'+((sd.f||0).toFixed(3))+':'+(sd.done?1:0))).join(',')+'|'
                    +(ATTRA&&ATTRA.visible?ATTRA.position.x.toFixed(0)+','+ATTRA.position.y.toFixed(0):'-')
                    +'|q:'+['R','L'].map(k=>ARMS[k]?ARMS[k].q.map(v=>v.toFixed(3)).join(','):'').join(';'); },
  seekStep(step){ let n=0; SIDES.forEach(sd=>{ const kf=sd.kf; if(!kf) return; let i=0;
                    while(i<kf.length-1 && kf[i].step<step) i++;
                    sd.k=i; sd.t=0; sd.done=false; setMods(sd,i,0,null); n++; });
                  draw(); return n; },
  animStep(dt){ if(!PLAY.on) return {on:false,k:SIDES.length?SIDES[0].k:0};
                  const done=advance(Math.min(200, dt||120)); if(done) PLAY.on=false;
                  return {on:PLAY.on, k:SIDES.length?SIDES[0].k:0}; },
  play(on,speed){ PLAY.speed=1;
                  /* HMI 的播放/停止 → 驱动当前 marvin 教师循环 (本页无旧 bPlay; 有 bTeacher) */
                  const tb=document.getElementById('bTeacher');
                  if(tb){
                    const _st0=(window.__STATE_GET && window.__STATE_GET())||{};
                    const cur=!!_st0.on;
                    if(on===true && !cur) tb.click();
                    else if(on===false && cur) tb.click();
                    const _st1=(window.__STATE_GET && window.__STATE_GET())||{};
                    return {on:!!_st1.on,speed:PLAY.speed,teacher:true};
                  }
                  if(on&&!PLAY.on){ const b=document.getElementById('bPlay'); if(b&&!PLAY.on) b.click(); }
                  else if(!on&&PLAY.on){ const b=document.getElementById('bPlay'); if(b) b.click(); } return {on:PLAY.on,speed:PLAY.speed}; }
};

/* 轨迹物理自检/离线调参句柄 (只读函数引用, 不参与交互) */
window.__DBG=Object.assign(window.__DBG||{},{armPoints,urdfFK,ikSolve,ikSolveLocal,tcpOf,ARM_RAD,ARM_CH,ARMS,FLIP_UNITS,_flipClear,_flipTargetCandidates,_flipSolveAt,RIGID});

/* ---------- 🎮 关节 J1–J6 点动面板 (左/右臂各 6 关节独立 ±, 场景内 URDF FK 驱动, 非真机) ---------- */
(function(){
  const btn=document.getElementById('bJog'), pn=document.getElementById('jog');
  if(!btn||!pn||!window.__S) return;
  let arm='R', step=5*Math.PI/180;
  const W2D=180/Math.PI;
  function refresh(){
    pn.querySelectorAll('[data-arm]').forEach(b=>b.classList.toggle('on', b.dataset.arm===arm));
    pn.querySelectorAll('[data-step]').forEach(b=>b.classList.toggle('on', Math.abs(parseFloat(b.dataset.step)-step)<1e-6));
    document.getElementById('jogArm').textContent = (arm==='L'?'左臂 L':'右臂 R') + ' · 步长 '+ (step*W2D).toFixed(0)+'°';
    fmt();
  }
  function fmt(){
    const q=window.__S.armQ(arm)||[];
    for(let i=0;i<6;i++){ const el=document.getElementById('jv'+i);
      el.textContent = (q[i]!=null) ? (q[i]*W2D).toFixed(1)+'°' : '—'; }
    const t=window.__S.armTcp(arm);
    document.getElementById('jtcp').textContent = 'TCP '+(t?t.map(v=>v.toFixed(0)).join(', ')+' mm':'—');
  }
  function stopPlay(){ if(PLAY && PLAY.on){ try{ window.__S.play(false); }catch(e){} } }
  function jog(i,s){ stopPlay(); const r=window.__S.setArmQ(arm,i,s*step); if(r===null){ return; } fmt(); }
  btn.onclick=()=>{ pn.classList.toggle('on'); btn.classList.toggle('on'); if(pn.classList.contains('on')) refresh(); };
  pn.querySelectorAll('[data-arm]').forEach(b=>b.onclick=()=>{ arm=b.dataset.arm; refresh(); });
  pn.querySelectorAll('[data-step]').forEach(b=>b.onclick=()=>{ step=parseFloat(b.dataset.step); refresh(); });
  pn.querySelectorAll('[data-i]').forEach(b=>{
    const i=+b.dataset.i, s=+b.dataset.s;
    let tm=null, it=null, downT=0;
    const go=()=>jog(i,s);
    const clear=()=>{ if(tm){clearTimeout(tm); tm=null;} if(it){clearInterval(it); it=null;} };
    b.addEventListener('pointerdown', e=>{ e.preventDefault(); downT=Date.now(); go();
      tm=setTimeout(()=>{ it=setInterval(go,90); }, 280); });
    b.addEventListener('pointerup', clear); b.addEventListener('pointerleave', clear); b.addEventListener('pointercancel', clear);
    b.addEventListener('click', e=>{ if(Date.now()-downT<700) return; go(); });   // 键盘/无障碍单击 (不重复计一步)
  });
  const jh=document.getElementById('jHome');
  if(jh) jh.onclick=()=>{ stopPlay(); window.__S.resetArm(arm); fmt(); };
  const jsave=document.getElementById('jSave');
  if(jsave) jsave.onclick=async()=>{
    stopPlay();
    const R=window.__S.armQ('R'), L=window.__S.armQ('L');
    const body={R:R.map(v=>+(v*W2D).toFixed(3)), L:L.map(v=>+(v*W2D).toFixed(3))};
    jsave.disabled=true; jsave.textContent='保存中…';
    try{
      const r=await fetch('/space/tray/scene/home',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      const j=await r.json();
      if(j.ok){
        ['R','L'].forEach(k=>{ const a=ARMS[k], src=(k==='R'?R:L); if(a&&src){ a.q0=src.slice(); } });
        jsave.textContent='✅ 已保存';
      } else { jsave.textContent='✗ 失败'; alert('保存失败: '+(j.err||'')); }
    }catch(e){ jsave.textContent='✗ 失败'; alert('保存默认姿态失败: '+e); }
    setTimeout(()=>{ jsave.disabled=false; jsave.textContent='💾 保存默认'; }, 1500);
  };
  window.__JOG={ get arm(){return arm;}, set arm(v){ arm=(v==='L'?'L':'R'); refresh(); },
                 get stepDeg(){return +(step*W2D).toFixed(2);}, set stepDeg(v){ step=(+v||5)/W2D; refresh(); },
                 jog:(i,s)=>jog(i,s), refresh, open:(on)=>{ pn.classList.toggle('on', on!==false); btn.classList.toggle('on', on!==false); if(on!==false) refresh(); } };
  refresh();
})();

resize();
setViewRaw('iso');
/* 首屏默认拉近一点 (fitView 的判定被最靠前的红车角落支配, 主体只占一半);
   只影响首次进页, 用户拖过/滚过就不再动 */
try{ const h=document.getElementById('hint'); if(h && !h.dataset.b) { h.dataset.b='1'; h.textContent += ' · build '+BUILD; } }catch(e){}

/* ?cam=iso|top|topcam — 固定机位 (HMI 多窗口用):
   top     : 正上方俯视 (88°, 避免 up 与视线平行)
   topcam  : 顶视相机镜头处的视角 (立柱在 x=0/y=250, 镜头高 ~350, 俯 35°, 垂直 FOV 58°) */
(function(){
  const c=QS.get('cam'); if(!c) return;
  if(c==='top'){ /* 正上方俯视: 固定对准桌面工作区, 不做 fitView (全场景包围盒含远端架子车, fit 完会缩成一小团) */
    TARGET.set(650,250,0); V.yaw=-90*Math.PI/180; V.pitch=88*Math.PI/180; V.dist=2000; place(); draw(); }
  else if(c==='wristL' || c==='wristR'){
    document.body.classList.add('embed');
    WRIST_CAM_SIDE = (c==='wristL') ? 'L' : 'R';
    cam.fov=58; cam.updateProjectionMatrix();
    updateWristCam(); draw();
  }
  else if(c==='topcam'){
    document.body.classList.add('embed');
    cam.fov=58; cam.updateProjectionMatrix();
    /* 机位在立柱一侧 (x≈18, y=250)、抬高取景: 俯 48° 看 tray/方盘工作区
       (实机镜头高 ~350mm、俯 35°, 那样看是贴桌面的极掠视, 演示窗取 700mm 更可读) */
    TARGET.set(650,250,0); V.yaw=Math.PI; V.pitch=48*Math.PI/180; V.dist=943; place(); draw();
  }
  else if(c==='rearcam'){
    document.body.classList.add('embed');
    cam.fov=58; cam.updateProjectionMatrix();
    /* 后视摄像头 (黑色机器人后方, 看灰桌): 与顶视相机同口径抬高 48° 取景, 镜头朝 −X */
    const gx=(TABLE_GRAY&&TABLE_GRAY.pos)?TABLE_GRAY.pos[0]:-660;
    TARGET.set(gx,250,0); V.yaw=0; V.pitch=48*Math.PI/180; V.dist=943; place(); draw();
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
/* 首次真正布局完成后取一次景 (否则 fit 是按 600x300 默认画布算的, 场景会缩成一小团);
   用户一旦动过鼠标就不再做任何自动取景 —— 视角归用户。 */
let _fitOnce=false, _userTouched=false;
host.addEventListener('pointerdown',()=>{_userTouched=true;}, {passive:true});
host.addEventListener('wheel',()=>{_userTouched=true;}, {passive:true});
new ResizeObserver(()=>{ resize();
  if(!_fitOnce && !_userTouched && host.clientWidth>400 && !QS.get('cam')){ _fitOnce=true;
    setTimeout(()=>{ if(!_userTouched) setViewRaw('iso'); }, 120); }
}).observe(host);
setTimeout(resize,150); setTimeout(resize,600);

/* ── fetch 计时仪表: 最近 12 次 fetch (URL 尾段/耗时/状态/在途数) 随心跳上报, 定位谁把连接池/GIL 堵住 ── */
(function(){
  try{
    const _f0=window.fetch?window.fetch.bind(window):null; if(!_f0) return;
    window.__FT=[]; window.__FIN=0;
    window.fetch=function(u,o){
      const uu=String((u&&u.url)||u||'').replace(location.origin,'');
      const t0=performance.now(); window.__FIN=(window.__FIN||0)+1;
      const _push=function(rec){ try{ window.__FT.push(rec); if(window.__FT.length>12) window.__FT.shift(); }catch(e){} };
      return _f0(u,o).then(function(r){
        window.__FIN=Math.max(0,(window.__FIN||1)-1);
        _push({u:uu.slice(-34), ms:Math.round(performance.now()-t0), s:r.status, at:Date.now()});
        return r;
      }, function(e){
        window.__FIN=Math.max(0,(window.__FIN||1)-1);
        _push({u:uu.slice(-34), ms:Math.round(performance.now()-t0), err:String((e&&e.name)||e).slice(0,20), at:Date.now()});
        throw e;
      });
    };
  }catch(e){}
})();
/* ───────── 状态空间 → 场景实时驱动通道 (VEH.5.271 动作执行器 / VEH.5.522 总调度) ─────────
   页面轮询 /space/tray/scene/cmd.json?since=N; 收到指令立即执行并 cmd_ack.
   kind=joint|tcp: 直接写 ARMS[side].q (rAF 插值, 不瞬移, 不经过预录关键帧).
   kind=action: vision / load_red / load_green / stop / reset (复用页面真实工序链). */
(function(){
  const CLIENT='c'+Date.now().toString(36)+Math.random().toString(36).slice(2,7);
  window.__SCENE_CLIENT=CLIENT;
  let ROLE=(new URLSearchParams(location.search).get('role')||'').trim().toLowerCase();
  if(!ROLE && IS_STATE_PAGE) ROLE='teacher';
  if(ROLE!=='teacher' && ROLE!=='student') ROLE='';
  window.__SCENE_ROLE=ROLE;
  function _roleBadge(){ let b=document.getElementById('sceneRoleBadge');
    if(QS.get('hmi')==='1'){ if(b) b.remove(); return; }
    if(!b){ b=document.createElement('div'); b.id='sceneRoleBadge';
      b.style.cssText='position:fixed;left:12px;bottom:12px;z-index:99998;padding:6px 10px;border-radius:8px;color:#fff;font:600 12px/1.5 sans-serif;box-shadow:0 2px 10px rgba(0,0,0,.35);pointer-events:none';
      document.body.appendChild(b); }
    b.style.background = ROLE==='student' ? '#6d28d9' : '#0f766e';
    b.textContent = (ROLE==='student' ? '学生页 · 学习动作' : (ROLE==='teacher' ? '教师页 · 原始动作' : '场景页 · 自动分配角色')) + ((document.visibilityState==='hidden')?' · 后台':'');
  }
  _roleBadge();
  const LAST={id:+(window.__SCENE_CMD_LAST||0), busy:false, lastRes:null, lastAt:null};
  const DRIVE_TOK={R:0, L:0}, DRIVE_BUSY={R:false, L:false};
  let NAV_BUSY=false;
  let SMOLVLA_BUSY=false;
  let INTACT_BUSY=false;
  window.__SCENE_CMD_LAST=LAST.id;
  const _slp=(ms)=>new Promise(r=>setTimeout(r,ms));
  async function _post(url, body, ms){
    let _ac=null, _tm=null;
    try{
      if(typeof AbortController!=='undefined'){
        _ac=new AbortController(); _tm=setTimeout(function(){ try{_ac.abort();}catch(e){} }, ms||8000);
      }
      const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{}),signal:(_ac?_ac.signal:undefined)});
      return await r.json().catch(()=>({}));
    }finally{ if(_tm) clearTimeout(_tm); }
  }
  function _sceneBusy(){ return !!(REDLOAD.on || FLIPLOAD.on || (PLAY&&PLAY.on) || DRIVE_BUSY.R || DRIVE_BUSY.L || NAV_BUSY || SMOLVLA_BUSY || INTACT_BUSY || (window.__MODEL_LOAD&&window.__MODEL_LOAD.on)); }
  function _driveQ(side, qGoal, ms){
    return new Promise(function(res, rej){
      const arm=ARMS[side]; if(!arm) return rej(new Error(side+' 缺少机械臂'));
      if(side==='L' && window.__ARM_SAFETY && window.__ARM_SAFETY.L) return rej(new Error('左臂安全联锁停车 (操作女工接近左桌)'));
      if(!Array.isArray(qGoal) || qGoal.length!==6 || qGoal.some(v=>!isFinite(+v))) return rej(new Error('joint q[6] invalid'));
      const q1=qGoal.map(Number), q0=arm.q.slice(), tok=(DRIVE_TOK[side]||0)+1;
      DRIVE_TOK[side]=tok; DRIVE_BUSY[side]=true;
      const dur=Math.max(0, +ms||0), t0=performance.now();
      const finish=function(ok,cancel){
        if(DRIVE_TOK[side]===tok) DRIVE_BUSY[side]=false;
        if(ok){ arm.q=q1.slice(); updateArm(arm); try{draw(true);}catch(e){} res({cancelled:!!cancel}); }
        else rej(new Error('drive cancelled'));
      };
      if(dur<=4){ finish(true,false); return; }
      function step(now){
        if(DRIVE_TOK[side]!==tok){ finish(true,true); return; }
        if(side==='L' && window.__ARM_SAFETY && window.__ARM_SAFETY.L){
          if(DRIVE_TOK[side]===tok) DRIVE_BUSY[side]=false;
          rej(new Error('左臂安全联锁停车 (操作女工接近左桌)')); return;
        }
        const f=Math.min(1,Math.max(0,(now-t0)/dur)), e=f<0.5?2*f*f:1-Math.pow(-2*f+2,2)/2;
        arm.q=q0.map((v,i)=>v+(q1[i]-v)*e);
        updateArm(arm); try{draw();}catch(err){}
        if(f<1) requestAnimationFrame(step); else finish(true,false);
      }
      requestAnimationFrame(step);
    });
  }
  async function _smolvlaRenderFrame(side){
    const FW=480, FH=480;
    /* 用独立离屏 renderer 拍 480x480, 绝不动主画布 size/pixelRatio (否则用户画面会闪/变糊) */
    if(!window.__MR){
      const _m=new THREE.WebGLRenderer({antialias:false, alpha:false, preserveDrawingBuffer:true});
      _m.setPixelRatio(1);
      try{ _m.setClearColor(renderer.getClearColor(new THREE.Color()), renderer.getClearAlpha()); }catch(e){}
      window.__MR=_m;
    }
    const _MR=window.__MR, cvs=_MR.domElement;
    if(!window.__MR_SIZE || window.__MR_SIZE[0]!==FW || window.__MR_SIZE[1]!==FH){ _MR.setSize(FW,FH,false); window.__MR_SIZE=[FW,FH]; }
    const wasV=VIS_MARKS.visible, wasC=CORR.visible, wasW=WP_GRP.visible, wasY=YOLO_LAYER.visible;
    VIS_MARKS.visible=false; CORR.visible=false; WP_GRP.visible=false; YOLO_LAYER.visible=false;
    const c2=cam.clone();
    const _tcxS=(D.table&&D.table.pos_mm?D.table.pos_mm[0]:650);
    const v=(side==='L')?{t:[_tcxS,675,10],az:2.4}:{t:[_tcxS,-95,10],az:0.5};
    const el=1.15, dist=1020;
    c2.fov=50; c2.aspect=FW/FH; c2.near=10; c2.far=8000;
    c2.up.set(-Math.sin(v.az), Math.cos(v.az), 0);
    c2.position.set(v.t[0]+dist*Math.cos(el)*Math.cos(v.az),
                    v.t[1]+dist*Math.cos(el)*Math.sin(v.az),
                    v.t[2]+dist*Math.sin(el));
    c2.lookAt(v.t[0],v.t[1],v.t[2]);
    c2.updateProjectionMatrix(); c2.updateMatrixWorld(true);
    _MR.render(scene,c2);
    const dataUrl=cvs.toDataURL('image/jpeg',0.90);
    VIS_MARKS.visible=wasV; CORR.visible=wasC; WP_GRP.visible=wasW; YOLO_LAYER.visible=wasY;
    return dataUrl;
  }
  async function _smolvlaStep(side, durMs, stopFn, firstStep, noAlign){
    const arm=ARMS[side]; if(!arm) throw new Error(side+' 缺少机械臂');
    const _clampS=(v,a,b)=>Math.max(a,Math.min(b,v));
    const tcp0=(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice());
    if(typeof stopFn==='function' && stopFn()){ const e0=new Error('smolvla stop'); e0.code='SMOLVLA_STOP'; throw e0; }
    // 首次启动先平滑对齐到参考轨迹 approach 起点 (非模型驱动); 否则 head 在 OOD 起点会停在半路.
    if(firstStep && !noAlign){
      try{
        if(statEl) statEl.textContent='SmolVLA 对齐参考起点中…';
        const ra=await _post('/space/tray/scene/smolvla_action',{side:side, tcp:tcp0, align:true});
        if(ra && ra.ok && ra.align && Array.isArray(ra.ref_q0) && ra.ref_q0.length===6){
          const qS=arm.q.slice(); const qR=ra.ref_q0.map(Number);
          const maxAbs=Math.max.apply(null, qR.map((v,i)=>Math.abs(v-qS[i])));
          const nA=Math.max(1, Math.min(10, Math.ceil((maxAbs||0)/0.35)));
          for(let si=0; si<nA; si++){
            if(typeof stopFn==='function' && stopFn()){ const e0=new Error('smolvla stop'); e0.code='SMOLVLA_STOP'; throw e0; }
            const qT=qS.map((v,i)=>_clampS(v+(qR[i]-v)*(si+1)/nA, -6.5, 6.5));
            await _driveQ(side, qT, Math.max(120, Math.round(1500/nA)));
          }
        }
      }catch(e){ if(e && e.code==='SMOLVLA_STOP') throw e; }
    }
    if(typeof stopFn==='function' && stopFn()){ const e0=new Error('smolvla stop'); e0.code='SMOLVLA_STOP'; throw e0; }
    const img=(window.__S && typeof window.__S.viewFrame==='function')
      ? await window.__S.viewFrame('top',224,224)
      : await _smolvlaRenderFrame(side);
    if(typeof stopFn==='function' && stopFn()){ const e0=new Error('smolvla stop'); e0.code='SMOLVLA_STOP'; throw e0; }
    const r=await _post('/space/tray/scene/smolvla_action',{side:side, image:img, tcp:(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice()),
      arm_q:arm.q.slice(), source:'/space/tray/scene/top', latch_goal:true, reset_goal:!!firstStep,
      instruction:'put the optical module into the tray slot'});
    if(!r || !r.ok) throw new Error((r&&(r.err||r.reason))||'smolvla_action failed');
    if(typeof stopFn==='function' && stopFn()){ const e0=new Error('smolvla stop'); e0.code='SMOLVLA_STOP'; throw e0; }
    const tgt=(r.target_xyz||[]).map(Number);
    if(tgt.length!==3 || tgt.some(v=>!isFinite(v))) throw new Error('smolvla target_xyz invalid');
    if(noAlign && tgt[2] < 60) tgt[2] = 60;   // 演示安全高度: 无对齐从 home 起步时防模型把 TCP 压到桌面以下
    const rel=[tgt[0]-arm.base[0], tgt[1]-arm.base[1], tgt[2]-arm.base[2]];
    let q=ikSolve(arm.q.slice(), rel, 80, 2.0);
    let t=tcpOf(q,arm.base), err=Math.hypot(t[0]-tgt[0],t[1]-tgt[1],t[2]-tgt[2]);
    for(let k=0;k<3 && err>2.0;k++){ q=ikSolve(q, rel, 120, 1.5); t=tcpOf(q,arm.base);
      err=Math.hypot(t[0]-tgt[0],t[1]-tgt[1],t[2]-tgt[2]); }
    if(err>8.0) throw new Error('smolvla target 不可达: IK 残差 '+err.toFixed(1)+'mm');
    await _driveQ(side, q, durMs==null?280:+durMs);
    const tcpAfter=tcpOf(arm.q, arm.base);
    return {ok:true, kind:'smolvla', side:side, action:r.action, delta_mm:r.delta_mm,
      target_xyz:tgt, tcp_before:tcp0.map(v=>+v.toFixed(2)), tcp_after:tcpAfter.map(v=>+v.toFixed(2)),
      q:arm.q.slice(), ik_err_mm:+err.toFixed(2), state_mode:r.state_mode,
      goal_xyz:r.goal_xyz, goal_latched:r.goal_latched, nearest_sample:r.nearest_sample,
      state_stats_used:r.state_stats_used, model:r.model, scene_head:r.scene_head,
      image_hw:r.image_hw, image_source:r.image_source, infer_ms:r.infer_ms,
      out_npz:r.out_npz, evidence_image:r.evidence_image, evidence_json:r.evidence_json};
  }
  async function smolvlaDrive(side, opts){
    opts=opts||{};
    if(SMOLVLA_BUSY) throw new Error('SmolVLA busy');
    if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
    SMOLVLA_BUSY=true;
    const steps=Math.max(1,Math.min(8,+(opts.steps||1)));
    const rows=[];
    try{
      for(let i=0;i<steps;i++){
        const one=await _smolvlaStep(side, opts.dur_ms, null, i===0, !!opts.noAlign);
        rows.push(one);
        statEl.textContent='SmolVLA 看场景图 → '+side+'臂 第 '+(i+1)+'/'+steps+' 步 · action '+JSON.stringify(one.action)+' · TCP Δ'+JSON.stringify(one.delta_mm)+'mm';
      }
    } finally { SMOLVLA_BUSY=false; }
    const last=rows[rows.length-1]||{};
    return {ok:true, kind:'smolvla', action:'smolvla', side:side, steps:steps,
      actions:rows.map(x=>x.action), deltas_mm:rows.map(x=>x.delta_mm),
      tcp_before:rows.length?rows[0].tcp_before:null, tcp_after:last.tcp_after||null,
      q:last.q||null, results:rows, image_hw:last.image_hw, image_source:last.image_source,
      state_mode:last.state_mode, stat:String(statEl.textContent||'')};
  }
  const SMOLVLA_LOOP={on:false, tok:0, steps:0, last:null};
  function _smolvlaStopNow(){
    if(!SMOLVLA_LOOP.on) return false;
    SMOLVLA_LOOP.on=false; SMOLVLA_LOOP.tok++;
    try{ DRIVE_TOK.R=(DRIVE_TOK.R||0)+1; DRIVE_BUSY.R=false; }catch(e){}
    try{ DRIVE_TOK.L=(DRIVE_TOK.L||0)+1; DRIVE_BUSY.L=false; }catch(e){}
    return true;
  }
  async function smolvlaDriveLoop(side, opts){
    opts=opts||{};
    if(SMOLVLA_LOOP.on) return {ok:false, reason:'already running'};
    if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
    SMOLVLA_LOOP.on=true; SMOLVLA_LOOP.tok++; const tok=SMOLVLA_LOOP.tok;
    SMOLVLA_LOOP.steps=0; SMOLVLA_LOOP.last=null;
    SMOLVLA_BUSY=true;
    const rows=[];
    try{
      while(SMOLVLA_LOOP.on && SMOLVLA_LOOP.tok===tok){
        let one;
        try{
          one=await _smolvlaStep(side, opts.dur_ms, ()=>!SMOLVLA_LOOP.on || SMOLVLA_LOOP.tok!==tok, rows.length===0);
        }catch(e){
          if(e && e.code==='SMOLVLA_STOP') break;
          throw e;
        }
        rows.push(one);
        SMOLVLA_LOOP.steps=rows.length; SMOLVLA_LOOP.last=one;
        if(!SMOLVLA_LOOP.on || SMOLVLA_LOOP.tok!==tok) break;
        statEl.textContent='SmolVLA 连续驱动中 · '+side+'臂 第 '+rows.length+' 步 · action '
          +JSON.stringify(one.action)+' · TCP Δ'+JSON.stringify(one.delta_mm)+'mm';
      }
    } finally {
      if(SMOLVLA_LOOP.tok===tok) SMOLVLA_LOOP.on=false;
      SMOLVLA_BUSY=false;
    }
    const last=rows[rows.length-1]||{};
    return {ok:true, kind:'smolvla', action:'smolvla', side:side, steps:rows.length, stopped:true,
      actions:rows.map(x=>x.action), deltas_mm:rows.map(x=>x.delta_mm),
      tcp_before:rows.length?rows[0].tcp_before:null, tcp_after:last.tcp_after||null,
      q:last.q||null, results:rows, image_hw:last.image_hw, image_source:last.image_source,
      state_mode:last.state_mode, stat:String(statEl.textContent||'')};
  }
  window.__SMOLVLA_DRIVE=smolvlaDrive;
  window.__SMOLVLA_LOOP_DRIVE=smolvlaDriveLoop;
  window.__SMOLVLA_STOP=_smolvlaStopNow;
  window.__SMOLVLA_IS_RUNNING=function(){ return !!SMOLVLA_LOOP.on; };
  window.__SMOLVLA_LOOP_STATE=SMOLVLA_LOOP;
  /* ── INTACT / DiT 看场景图连续驱动: 真图+当前关节 → /intact_action → action_chunk[0][:6] → 限幅 → _driveQ ── */
  /* 🧠 INTACT 预测 action 可视化: 3D 箭头(当前TCP→预测TCP) + 橙球预测点 + 左上角预测面板(6关节 Δq/限幅/预测TCP/模型信息) */
  function _intactVizBits(){
    const V=window.__INTACT_VIZ_STATE||(window.__INTACT_VIZ_STATE={grp:null,arrow:null,ball:null,ring:null,active:false,pred:null,side:'R',hud:null,last:null});
    if(!V.hud){
      const d=document.createElement('div'); d.id='intactHud';
      d.style.cssText='display:none;position:fixed;left:12px;top:64px;width:372px;z-index:77;background:rgba(8,17,31,.94);border:1px solid #f59e0b;border-radius:9px;padding:8px 10px;color:#dbeafe;font:11px/1.45 ui-monospace,Menlo,Consolas,monospace;box-shadow:0 8px 24px rgba(0,0,0,.45);pointer-events:none';
      document.body.appendChild(d); V.hud=d;
    }
    if(!V.grp){
      try{
        const g=new THREE.Group(); g.name='intact_action_viz';
        const ball=new THREE.Mesh(new THREE.SphereGeometry(9,18,12), new THREE.MeshBasicMaterial({color:0xffb020, depthTest:false, transparent:true, opacity:0.95}));
        ball.renderOrder=999; g.add(ball);
        const ring=new THREE.Mesh(new THREE.TorusGeometry(16,1.8,8,32), new THREE.MeshBasicMaterial({color:0xffb020, depthTest:false, transparent:true, opacity:0.7}));
        ring.renderOrder=999; g.add(ring);
        const arrow=new THREE.ArrowHelper(new THREE.Vector3(0,0,1), new THREE.Vector3(), 50, 0xffb020, 26, 16);
        try{ arrow.line.material.depthTest=false; arrow.line.material.transparent=true; arrow.line.renderOrder=999;
             arrow.cone.material.depthTest=false; arrow.cone.material.transparent=true; arrow.cone.renderOrder=999; }catch(e){}
        g.add(arrow);
        const bball=new THREE.Mesh(new THREE.SphereGeometry(8,16,12), new THREE.MeshBasicMaterial({color:0x34d399, depthTest:false, transparent:true, opacity:0.95}));
        bball.renderOrder=999; g.add(bball);
        const bring=new THREE.Mesh(new THREE.TorusGeometry(14,1.6,8,28), new THREE.MeshBasicMaterial({color:0x34d399, depthTest:false, transparent:true, opacity:0.7}));
        bring.renderOrder=999; g.add(bring);
        const barrow=new THREE.ArrowHelper(new THREE.Vector3(0,0,1), new THREE.Vector3(), 30, 0x34d399, 20, 12);
        try{ barrow.line.material.depthTest=false; barrow.line.material.transparent=true; barrow.line.renderOrder=999;
             barrow.cone.material.depthTest=false; barrow.cone.material.transparent=true; barrow.cone.renderOrder=999; }catch(e){}
        g.add(barrow);
        scene.add(g);
        V.grp=g; V.ball=ball; V.ring=ring; V.arrow=arrow;
        V.bball=bball; V.bring=bring; V.barrow=barrow; V.bdisp=null;
      }catch(e){ console.warn('intact viz 3d', e); }
    }
    return V;
  }
  function _intactVizStop(tag){
    const V=window.__INTACT_VIZ_STATE; if(!V) return;
    V.active=false;
    try{ if(V.grp) V.grp.visible=false; }catch(e){}
    try{ if(V.hud){ const t=V.hud.querySelector('.ihTitle'); if(t) t.textContent='🧠 INTACT 预测 action'+(tag==='stop'?' · 已停止（保留最后预测）':''); } }catch(e){}
  }
  function _intactVizStep(side, info){
    const V=_intactVizBits();
    const r=(info&&info.r)||{}, arm=(typeof ARMS!=='undefined' && ARMS[side]) || null;
    const q0=(info.q0||[]).slice(0,6).map(Number), dq6=(info.dq6||[]).slice(0,6).map(Number);
    if(!arm || q0.length!==6 || dq6.length!==6) return;
    const qPred=q0.map((v,i)=>Math.max(-6.5,Math.min(6.5, v+(isFinite(dq6[i])?dq6[i]:0))));
    let tcpNow=[0,0,0], tcpPred=[0,0,0];
    try{ tcpNow=tcpOf(arm.q, arm.base).slice(0,3); }catch(e){ tcpNow=(info.tcp0||[0,0,0]).slice(0,3); }
    try{ tcpPred=tcpOf(qPred, arm.base).slice(0,3); }catch(e){ tcpPred=tcpNow.slice(); }
    V.pred=[+tcpPred[0].toFixed(2), +tcpPred[1].toFixed(2), +tcpPred[2].toFixed(2)];
    const br=(info&&info.bres)||null;
    V.bdisp=null;
    if(br && br.ok && Array.isArray(br.pred_tcp) && Array.isArray(br.tcp)){
      V.bdisp=[0,1,2].map(i=>Number(br.pred_tcp[i])-Number(br.tcp[i]));
      if(V.bdisp.some(v=>!isFinite(v))) V.bdisp=null;
    }
    V.bshadow=(br&&br.ok)?br:null;
    V.side=side; V.active=true; V.last={q0:q0, dq6:dq6, raw:(info.raw||[]).slice(0,6), qPred:qPred, pred:V.pred, r:r, tcpNow:tcpNow, bres:br};
    try{ if(V.grp) V.grp.visible=true; }catch(e){}
    const deg=v=>(v*57.2957795), sm=v=>((v>=0?'+':'')+v.toFixed(3)), dg=v=>((v>=0?'+':'')+deg(v).toFixed(1)+'°');
    const raw=(info.raw||dq6).slice(0,6).map(Number);
    const maxDq=0.45;
    let rowsHtml='';
    for(let i=0;i<6;i++){
      const a=isFinite(dq6[i])?dq6[i]:0, rw=isFinite(raw[i])?raw[i]:a;
      const pct=Math.min(100, Math.abs(a)/maxDq*50);
      const clp=Math.abs(rw-a)>1e-6;
      rowsHtml+='<div style="display:flex;align-items:center;gap:5px;margin:1px 0">'
        +'<span style="width:20px;color:#93c5fd">J'+(i+1)+'</span>'
        +'<div style="flex:1;height:9px;background:#102033;position:relative;border-radius:2px">'
        +'<div style="position:absolute;left:50%;top:0;height:9px;width:'+pct.toFixed(1)+'%;background:'+(a>=0?'#22d3ee':'#fb7185')+';transform:translateX('+(a>=0?'0':'-100%')+')"></div>'
        +'<div style="position:absolute;left:50%;top:-1px;width:1px;height:11px;background:#64748b"></div></div>'
        +'<span style="width:124px;text-align:right;color:'+(clp?'#fbbf24':'#e2e8f0')+'">'+dg(a)+' <span style="color:#64748b">/ '+(clp?('raw '+dg(rw)):'')+'</span></span></div>';
    }
    const dt=[0,1,2].map(i=>tcpPred[i]-tcpNow[i]);
    const qt=Array.isArray(r.q_target_pred)?r.q_target_pred.slice(0,6):null;
    let qtTcp=null; try{ if(qt&&qt.length===6) qtTcp=tcpOf(qt.map(Number), arm.base).map(v=>+Number(v).toFixed(1)); }catch(e){}
    const ms=(r.ms!=null?Number(r.ms):null), fms=(r.flow_ms!=null?Number(r.flow_ms):null);
    V.hud.innerHTML=
      '<div class="ihTitle" style="color:#fbbf24;font-weight:700;margin-bottom:3px">🧠 INTACT 预测 action · '+side+'臂 · 俯视224真帧</div>'
      +'<div style="color:#93c5fd;margin-bottom:2px">模型 '+(r.model||'intact_scene_vit_r')+' · k='+(r.ref_k==null?'-':r.ref_k)+' · '+(r.ref_wp||'')+' · '+(ms==null?'':('总 '+ms.toFixed(0)+'ms / 前向 '+(fms==null?'-':fms.toFixed(0)+'ms')))+'</div>'
      +'<div style="color:#94a3b8;margin-bottom:3px">关节动作头 dq6 (INTACT 场景图原生头 · 写 Three.js 驱动用; ±'+maxDq+'rad 限幅) · '+(r.dq6_clamped?'已限幅':'未限幅')+(r.out_of_domain?' · OOD':'')+(r.cycle_phase==null?'':' · phase '+r.cycle_phase)+'</div>'
      +rowsHtml
      +'<div style="margin-top:4px;color:#e2e8f0">预测 TCP(q0+Δq): ['+tcpPred.map(v=>v.toFixed(1)).join(', ')+'] mm · ΔTCP ['+dt.map(v=>(v>=0?'+':'')+v.toFixed(1)).join(', ')+'] mm</div>'
      +'<div style="color:#94a3b8">模型 q_target_pred: '+(qt?'['+qt.map(v=>Number(v).toFixed(3)).join(', ')+']'+(qtTcp?' → TCP ['+qtTcp.join(', ')+']':''):'-')+'</div>'
      +'<div style="color:#fbbf24;margin-top:2px">画面标记: 橙=关节头预测TCP(驱动) · 绿=Bishop 6Δ 预测点(影子)</div>';
    const bres=(info&&info.bres)||null;
    if(bres && bres.ok){
      const pd=(bres.pred||[]).map(Number), st=(bres.state||[]).map(Number);
      V.hud.innerHTML+='<div style="margin-top:6px;border-top:1px solid #334155;padding-top:4px">'
        +'<div style="color:#34d399;font-weight:700">Bishop 标架 Δ · '+String(bres.model||'intact_frenet')+' (影子·只读·未过门槛)</div>'
        +'<div style="color:#a7f3d0">Δs(切向) '+(pd[0]>=0?'+':'')+pd[0].toFixed(2)+' mm · ΔdN(法向N) '+(pd[1]>=0?'+':'')+pd[1].toFixed(2)+' mm · ΔdB(副法向B) '+(pd[2]>=0?'+':'')+pd[2].toFixed(2)+' mm</div>'
        +'<div style="color:#a7f3d0">ΔωN '+pd[3].toFixed(3)+' rad ('+(pd[3]*57.2958).toFixed(1)+'°) · ΔωB '+pd[4].toFixed(3)+' rad · ΔωT '+pd[5].toFixed(3)+' rad</div>'
        +'<div style="color:#94a3b8">state s/L='+(isFinite(st[0])?st[0].toFixed(3):'-')+' dN='+(bres.dN!=null?Number(bres.dN).toFixed(1):'-')+' dB='+(bres.dB!=null?Number(bres.dB).toFixed(1):'-')+' mm'+(bres.oob?' · OOD':'')+' · 预测TCP ['+(bres.pred_tcp||[]).map(v=>Number(v).toFixed(1)).join(', ')+']</div>'
        +'</div>';
    } else if(bres && bres.err){
      V.hud.innerHTML+='<div style="margin-top:6px;color:#f87171">Bishop Δ 未取到: '+String(bres.err).slice(0,120)+'</div>';
    }
    V.hud.style.display='block';
  }
  function _intactVizFrame(){
    const V=window.__INTACT_VIZ_STATE; if(!V||!V.grp||!V.pred||!V.ring) return;
    if(!V.active){ V.grp.visible=false; return; }
    const arm=(typeof ARMS!=='undefined' && ARMS[V.side]) || null; if(!arm) return;
    let cur; try{ cur=tcpOf(arm.q, arm.base).slice(0,3); }catch(e){ return; }
    const a=new THREE.Vector3(cur[0],cur[1],cur[2]), b=new THREE.Vector3(V.pred[0],V.pred[1],V.pred[2]);
    V.grp.visible=true;
    V.ball.position.copy(b); V.ring.position.copy(b);
    try{ V.ring.lookAt(new THREE.Vector3(b.x, b.y, b.z+1000)); }catch(e){}
    const dir=b.clone().sub(a), len=dir.length();
    if(len>=2.0 && V.arrow){
      dir.normalize();
      V.arrow.position.copy(a);
      V.arrow.setDirection(dir);
      V.arrow.setLength(Math.max(len, 4), Math.min(30, Math.max(8, len*0.35)), 14);
      V.arrow.visible=true;
    } else if(V.arrow){ V.arrow.visible=false; }
    if(V.bdisp){
      const bp=new THREE.Vector3(cur[0]+V.bdisp[0], cur[1]+V.bdisp[1], cur[2]+V.bdisp[2]);
      if(V.bball) V.bball.position.copy(bp);
      if(V.bring){ V.bring.position.copy(bp); try{ V.bring.lookAt(new THREE.Vector3(bp.x, bp.y, bp.z+1000)); }catch(e){} }
      const bdir=bp.clone().sub(a), blen=bdir.length();
      if(blen>=2.0 && V.barrow){
        bdir.normalize(); V.barrow.position.copy(a); V.barrow.setDirection(bdir);
        V.barrow.setLength(Math.max(blen,4), Math.min(24, Math.max(8, blen*0.35)), 12); V.barrow.visible=true;
      } else if(V.barrow){ V.barrow.visible=false; }
    } else if(V.barrow){ V.barrow.visible=false; }
  }
  /* 🛩 Bishop 6Δ 影子渲染: 只读 intact_frenet, 不驱动机械臂; 7盘摆盘时自动显示活动臂的切向/法向/副法向增量 */
  const BISHOP_VIZ={on:true, grp:null, hud:null, busy:false, lastPoll:0, sides:{R:{},L:{}}};
  function _bishopVizBits(){
    if(!BISHOP_VIZ.hud){
      const d=document.createElement('div'); d.id='bishopHud';
      d.style.cssText='display:none;position:fixed;left:12px;bottom:12px;width:396px;z-index:77;background:rgba(6,24,20,.93);border:1px solid #34d399;border-radius:9px;padding:7px 10px;color:#d1fae5;font:11px/1.45 ui-monospace,Menlo,Consolas,monospace;box-shadow:0 8px 24px rgba(0,0,0,.45);pointer-events:none';
      document.body.appendChild(d); BISHOP_VIZ.hud=d;
    }
    if(!BISHOP_VIZ.grp && typeof scene!=='undefined' && scene){
      try{
        const g=new THREE.Group(); g.name='bishop_6d_viz';
        ['R','L'].forEach(sd=>{
          const S=BISHOP_VIZ.sides[sd]||(BISHOP_VIZ.sides[sd]={});
          const ball=new THREE.Mesh(new THREE.SphereGeometry(13,18,14), new THREE.MeshBasicMaterial({color:0x34d399, depthTest:false, transparent:true, opacity:0.98}));
          ball.renderOrder=999; g.add(ball);
          const ring=new THREE.Mesh(new THREE.TorusGeometry(21,2.4,8,30), new THREE.MeshBasicMaterial({color:0x34d399, depthTest:false, transparent:true, opacity:0.85}));
          ring.renderOrder=999; g.add(ring);
          const arrow=new THREE.ArrowHelper(new THREE.Vector3(0,0,1), new THREE.Vector3(), 90, 0x34d399, 34, 22);
          try{ arrow.line.material.depthTest=false; arrow.line.material.transparent=true; arrow.line.renderOrder=999;
               arrow.cone.material.depthTest=false; arrow.cone.material.transparent=true; arrow.cone.renderOrder=999; }catch(e){}
          g.add(arrow);
          S.ball=ball; S.ring=ring; S.arrow=arrow; S.disp=null; S.visible=false;
          ball.visible=false; ring.visible=false; arrow.visible=false;
        });
        scene.add(g); BISHOP_VIZ.grp=g;
      }catch(e){ console.warn('[bishop viz 3d]', e); }
    }
    return BISHOP_VIZ;
  }
  function _bishopVizFrame(){
    const V=BISHOP_VIZ; if(!V.grp) return;
    if(!V.on){ V.grp.visible=false; return; }
    V.grp.visible=true;
    ['R','L'].forEach(sd=>{
      const S=V.sides[sd]; if(!S||!S.arrow) return;
      const arm=(typeof ARMS!=='undefined'&&ARMS[sd])||null;
      if(!arm || !S.visible || !S.disp){ S.arrow.visible=false; S.ball.visible=false; S.ring.visible=false; return; }
      let cur; try{ cur=tcpOf(arm.q, arm.base).slice(0,3); }catch(e){ return; }
      const a=new THREE.Vector3(cur[0],cur[1],cur[2]);
      /* 视觉放大 4× (仅显示; 方向不变; 速度数值/预测点仍按真实 Δ 计算): 每拍 Δ 只有几~十几 mm, 原箭头太小看不清 */
      const BISHOP_VIZ_GAIN=4.0;
      let dx=S.disp[0]*BISHOP_VIZ_GAIN, dy=S.disp[1]*BISHOP_VIZ_GAIN, dz=S.disp[2]*BISHOP_VIZ_GAIN;
      const dlen0=Math.hypot(dx,dy,dz);
      if(dlen0>260){ const k=260/dlen0; dx*=k; dy*=k; dz*=k; }
      const b=new THREE.Vector3(cur[0]+dx, cur[1]+dy, cur[2]+dz);
      S.ball.position.copy(b); S.ring.position.copy(b);
      try{ S.ring.lookAt(new THREE.Vector3(b.x, b.y, b.z+1000)); }catch(e){}
      S.ball.visible=true; S.ring.visible=true;
      const dir=b.clone().sub(a), len=dir.length();
      if(len>=2.0){
        dir.normalize(); S.arrow.position.copy(a); S.arrow.setDirection(dir);
        S.arrow.setLength(len, Math.min(80,Math.max(18,len*0.35)), 20); S.arrow.visible=true;
      } else S.arrow.visible=false;
    });
  }
  window.__BISHOP_VIZ_FRAME=_bishopVizFrame;
  window.__BISHOP_VIZ_POLL=_bishopVizPoll;
  function _bishopVizToggle(){
    BISHOP_VIZ.on=!BISHOP_VIZ.on;
    if(!BISHOP_VIZ.on){ if(BISHOP_VIZ.grp) BISHOP_VIZ.grp.visible=false; if(BISHOP_VIZ.hud) BISHOP_VIZ.hud.style.display='none'; }
    else { _bishopVizBits(); if(BISHOP_VIZ.hud) BISHOP_VIZ.hud.style.display='block'; }
    return BISHOP_VIZ.on;
  }
  window.__BISHOP_VIZ_TOGGLE=_bishopVizToggle;
  window.__BISHOP_VIZ_STATE=BISHOP_VIZ;
  function _bishopStateRing(){
    try{ const t=String((typeof statEl!=='undefined'&&statEl&&statEl.textContent)||''); if(/绿|green|翻面|flip/i.test(t)) return 'green'; }catch(e){}
    return 'red';
  }
  async function _bishopVizPoll(){
    const V=BISHOP_VIZ; if(!V.on || V.busy) return;
    if(typeof ARMS==='undefined' || !ARMS) return;
    const now=performance.now();
    if(now-V.lastPoll < 420) return;
    V.lastPoll=now; V.busy=true;
    try{
      _bishopVizBits();
      const ring=_bishopStateRing();
      let html='<div style="color:#34d399;font-weight:700;margin-bottom:2px">🛩 Bishop 标架速度 v_T/v_N/v_B · ω （intact_frenet 影子 · 只读 · 不驱动机械臂）</div>';
      for(const sd of ['R','L']){
        const arm=ARMS[sd]; if(!arm) continue;
        let pose=null; try{ pose=(typeof tcpPose6d==='function')?tcpPose6d(arm.q, arm.base):null; }catch(e){}
        if(!pose || !pose.xyz || !pose.rpy_deg) continue;
        const tcp=pose.xyz;
        const S=V.sides[sd]||(V.sides[sd]={});
        let moved=1e9;
        if(S.prevTcp) moved=Math.hypot(tcp[0]-S.prevTcp[0], tcp[1]-S.prevTcp[1], tcp[2]-S.prevTcp[2]);
        if(moved>1.2) S.lastMove=now;
        const active=(now-(S.lastMove||0))<1500 && S.prevTcp!=null;
        S.prevTcp=tcp.slice();
        if(!active){
          S.visible=false; S.disp=null;
          html+='<div style="color:#6ee7b7">'+sd+'臂: 静止（无新预测）</div>';
          continue;
        }
        let br=null, err='';
        const _ctry = (typeof CORR_LAST!=='undefined' && CORR_LAST && CORR_LAST.ok && String(CORR_LAST.side||'')===sd) ? CORR_LAST : null;
        const _payload={side:sd, tcp:tcp, rpy_deg:pose.rpy_deg, ring:ring};
        if(_ctry && Array.isArray(_ctry.source) && Array.isArray(_ctry.target)){
          _payload.src=_ctry.source; _payload.dst=_ctry.target;
          if(_ctry.ring) _payload.ring=_ctry.ring;
        }
        try{ br=await _post('/space/tray/scene/intact_frenet',_payload, 3000); }catch(e){ err=String((e&&e.message)||e); }
        if((!br || !br.ok) && _payload.ring!=='red'){
          try{ br=await _post('/space/tray/scene/intact_frenet',Object.assign({},_payload,{ring:'red'}), 3000); }catch(e){}
        }
        if(!br || !br.ok){
          S.visible=false; S.disp=null;
          html+='<div style="color:#fca5a5">'+sd+'臂: Bishop 预测失败 '+String((br&&br.err)||err||'').slice(0,80)+'</div>';
          continue;
        }
        const pd=(br.pred||[]).map(Number);
        const dtt=Number(br.dt_train||0.08)||0.08;
        const vv=(Array.isArray(br.vel)&&br.vel.length>=6)?br.vel.map(Number):pd.map(x=>x/dtt);
        let disp=[0,1,2].map(i=>Number(br.pred_tcp[i])-Number(br.tcp[i]));
        if(disp.some(v=>!isFinite(v))) disp=[0,0,0];
        const dlen=Math.hypot(disp[0],disp[1],disp[2]);
        if(dlen>160){ const k=160/dlen; disp=disp.map(v=>v*k); }
        S.disp=disp; S.visible=true; S.bres=br;
        const st0=(br.state||[])[0];
        html+='<div style="color:#a7f3d0;margin-top:2px"><b style="color:#34d399">'+sd+'臂 Bishop 速度</b> v_T(切向) '+vv[0].toFixed(1)+' mm/s · v_N(法向) '+vv[1].toFixed(1)+' mm/s · v_B(副法向) '+vv[2].toFixed(1)+' mm/s</div>'
          +'<div style="color:#a7f3d0;padding-left:14px">ω_N '+vv[3].toFixed(3)+' rad/s · ω_B '+vv[4].toFixed(3)+' rad/s · ω_T '+vv[5].toFixed(3)+' rad/s'+(br.oob?' · <span style="color:#fbbf24">OOD</span>':'')+' · s/L='+(isFinite(st0)?Number(st0).toFixed(3):'-')+' dN='+(br.dN!=null?Number(br.dN).toFixed(1):'-')+' dB='+(br.dB!=null?Number(br.dB).toFixed(1):'-')+'mm</div>'
          +'<div style="color:#6ee7b7;padding-left:14px">每拍 Δ ('+dtt.toFixed(2)+'s): Δs '+pd[0].toFixed(2)+'mm · ΔdN '+pd[1].toFixed(2)+'mm · ΔdB '+pd[2].toFixed(2)+'mm · Δω '+pd[3].toFixed(3)+'/'+pd[4].toFixed(3)+'/'+pd[5].toFixed(3)+' rad</div>';
      }
      if(V.hud){
        html+='<div style="color:#94a3b8;margin-top:3px">速度 = 每拍 Δ / Δt_train('+dtt.toFixed(2)+'s) · 绿箭头/绿球 = 当前TCP + 4.0×(Δs·T + ΔdN·N + ΔdB·B)（视觉放大4×，方向不变）· 通道 '+ring+' · 点「🛩 Bishop 渲染」开关</div>';
        V.hud.innerHTML=html; V.hud.style.display='block';
      }
    }catch(e){ console.warn('[bishop viz poll]', e); }
    finally{ V.busy=false; }
  }
  setInterval(_bishopVizPoll, 520);
  setTimeout(_bishopVizPoll, 1200);
  const INTACT_MAX_DQ=0.35;      // rad/步 (≈20°), 与 350ms 步长合速度 ≈1rad/s < 1.5rad/s;
                                  // 训练轨迹 control 步 p95 ≈ 0.72rad, 不能再用 ±0.15 (会把动作全钉成饱和步)
  const INTACT_Q_LIM=6.5;         // 场景训练 q 范围 ±6rad; 旧版锁死 [-π,π] 会让关节一路饱和顶到 ±π 卡死
  async function _intactStep(side, durMs, stopFn, firstStep, moveFn, hint){
    const arm=ARMS[side]; if(!arm) throw new Error(side+' 缺少机械臂');
    if(firstStep && statEl) try{ statEl.textContent='INTACT 对齐/首次推理预热中（首次约25s，之后约0.3s/步）…'; }catch(e){}
    const _clampQ=(v,a,b)=>Math.max(a,Math.min(b,v));
    const tcp0=(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice());
    if(typeof stopFn==='function' && stopFn()){ const e0=new Error('intact stop'); e0.code='INTACT_STOP'; throw e0; }
    // 首次启动先把机械臂平滑对齐到参考轨迹起点 (approach 姿态); 对齐不是模型驱动, 之后才让 DiT 接管.
    if(firstStep && !(hint && hint.no_align)){
      try{
        const imgA=(window.__S && typeof window.__S.viewFrame==='function')
          ? await window.__S.viewFrame('top',224,224)
          : await _smolvlaRenderFrame(side);
        const ra=await _post('/space/tray/scene/intact_action',{side:side, image:imgA, q0:arm.q.slice(),
          tcp:tcp0, source:'/space/tray/scene/top', latch_goal:true, reset_goal:true, align:true,
          next_cycle:!!(hint&&hint.next_cycle),
          pick_xyz:hint&&hint.pick_xyz, place_xyz:hint&&hint.place_xyz, start_k:hint&&hint.start_k}, 180000);
        window.__INTACT_ALIGN_DEBUG={stage:'response', ok:ra&&ra.ok, align:ra&&ra.align, ref:ra&&ra.ref_q0, keys:ra?Object.keys(ra).slice(0,8):null};
        if(ra && ra.ok && ra.align && Array.isArray(ra.ref_q0) && ra.ref_q0.length===6){
          const qS=arm.q.slice();
          const qR=ra.ref_q0.map(Number);
          const maxAbs=Math.max.apply(null, qR.map((v,i)=>Math.abs(v-qS[i])));
          const nA=Math.max(1, Math.min(10, Math.ceil((maxAbs||0)/0.35)));
          for(let si=0; si<nA; si++){
            if(typeof stopFn==='function' && stopFn()){ const e0=new Error('intact stop'); e0.code='INTACT_STOP'; throw e0; }
            const qT=qS.map((v,i)=>_clampQ(v+(qR[i]-v)*(si+1)/nA, -INTACT_Q_LIM, INTACT_Q_LIM));
            await _driveQ(side, qT, Math.max(120, Math.round(1500/nA)));
          }
        }
      }catch(e){ window.__INTACT_ALIGN_DEBUG={stage:'err', msg:String(e&&e.message||e), name:String(e&&e.name||'')}; if(e && e.code==='INTACT_STOP') throw e; }
    }
    if(typeof stopFn==='function' && stopFn()){ const e0=new Error('intact stop'); e0.code='INTACT_STOP'; throw e0; }
    const img=(window.__S && typeof window.__S.viewFrame==='function')
      ? await window.__S.viewFrame('top',224,224)
      : await _smolvlaRenderFrame(side);
    if(typeof stopFn==='function' && stopFn()){ const e0=new Error('intact stop'); e0.code='INTACT_STOP'; throw e0; }
    const r=await _post('/space/tray/scene/intact_action',{side:side, image:img, q0:arm.q.slice(),
      tcp:(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice()), source:'/space/tray/scene/top',
      latch_goal:true, reset_goal:!!firstStep,
      pick_xyz:hint&&hint.pick_xyz, place_xyz:hint&&hint.place_xyz, start_k:hint&&hint.start_k}, 180000);
    if(!r || !r.ok) throw new Error((r&&(r.err||r.reason))||'intact_action failed');
    if(typeof stopFn==='function' && stopFn()){ const e0=new Error('intact stop'); e0.code='INTACT_STOP'; throw e0; }
    const raw=(Array.isArray(r.dq6)?r.dq6:(Array.isArray(r.action_chunk0)?r.action_chunk0:(r.action||[])))
      .slice(0,6).map(Number);
    if(raw.length!==6 || raw.some(v=>!isFinite(v))) throw new Error('intact dq6 invalid');
    // 一个完整 pick-place 周期 = approach/pick/lift/over/place/retreat 6 个关键帧 (每行 1 个 dq);
    // 训练 chunk H=8 的后 2 行属于下一周期, 页面只执行前 6 行, bridge 游标每次 +6.
    const chunk=(Array.isArray(r.dq_chunk)&&r.dq_chunk.length?r.dq_chunk:[raw])
      .slice(0,Math.max(1,Math.min(8,Number(r.cycle_len)||6))).map(row=>(Array.isArray(row)?row.slice(0,6).map(Number):[]))
      .filter(row=>row.length===6 && row.every(v=>isFinite(v)));
    const rows=chunk.length?chunk:[raw];
    const q0=arm.q.slice();
    let qCur=q0.slice();
    let bres=null;
    try{
      const pose=(typeof tcpPose6d==='function')?tcpPose6d(arm.q, arm.base):null;
      if(pose && pose.rpy_deg) bres=await _post('/space/tray/scene/intact_frenet',{side:side, tcp:pose.xyz, rpy_deg:pose.rpy_deg, ring:'red'}, 6000);
    }catch(e){ bres={ok:false, err:String(e&&e.message||e)}; }
    try{ _intactVizStep(side, {r:r, q0:q0.slice(), dq6:(rows[0]||[]).slice(), raw:raw.slice(), tcp0:tcp0.slice(), bres:bres}); }catch(e){ console.warn('[intact viz]', e); }
    // 执行 DiT 预测的整段 action_chunk (每行一个相对关节增量), 而不是只取首行动一下再重采样.
    // 每行按 ≤INTACT_MAX_DQ 拆成若干子步, 保证关节速度不超限; 行间/子步间可随时停.
    const baseDur=(durMs==null?350:+durMs);
    for(let ri=0; ri<rows.length; ri++){
      if(typeof stopFn==='function' && stopFn()){ const e0=new Error('intact stop'); e0.code='INTACT_STOP'; throw e0; }
      const dr=rows[ri];
      const maxAbs=Math.max.apply(null, dr.map(Math.abs));
      const nsub=Math.max(1, Math.min(8, Math.ceil(maxAbs/INTACT_MAX_DQ)));
      for(let si=0; si<nsub; si++){
        if(typeof stopFn==='function' && stopFn()){ const e0=new Error('intact stop'); e0.code='INTACT_STOP'; throw e0; }
        const qNext=qCur.map((v,i)=>_clampQ(v+_clampQ(dr[i]/nsub,-INTACT_MAX_DQ,INTACT_MAX_DQ), -INTACT_Q_LIM, INTACT_Q_LIM));
        const subDur=Math.max(110, Math.round(baseDur/nsub));
        await _driveQ(side, qNext, subDur);
        qCur=arm.q.slice();
        if(typeof moveFn==='function') moveFn(arm);
      }
    }
    const tcpAfter=tcpOf(arm.q, arm.base);
    return {ok:true, kind:'intact', side:side,
      action:r.action, dq6:raw, chunk_steps:rows.length, ref_k:r.ref_k, ref_wp:r.ref_wp,
      cycle_phase:r.cycle_phase, cycle_done:r.cycle_done, safety_dq_max:r.safety_dq_max,
      dq6_clamped:r.dq6_clamped,
      dq6_applied:qCur.map((v,i)=>+(v-q0[i]).toFixed(4)),
      q_before:q0.map(v=>+v.toFixed(4)), q_after:arm.q.map(v=>+v.toFixed(4)),
      tcp_before:tcp0.map(v=>+v.toFixed(2)), tcp_after:tcpAfter.map(v=>+v.toFixed(2)),
      q_target_pred:r.q_target_pred, goal_q:r.goal_q, dist_to_goal_rad:r.dist_to_goal_rad,
      nearest_sample:r.nearest_sample,
      cond_dim:r.cond_dim, cond_source:r.cond_source,
      out_of_domain:r.out_of_domain, ms:r.ms, flow_ms:r.flow_ms,
      image_source:r.image_source, evidence_json:r.evidence_json};
  }
  const INTACT_LOOP={on:false, tok:0, steps:0, last:null};
  function _intactStopNow(){
    try{ _intactVizStop('stop'); }catch(e){}
    if(!INTACT_LOOP.on) return false;
    INTACT_LOOP.on=false; INTACT_LOOP.tok++;
    try{ DRIVE_TOK.R=(DRIVE_TOK.R||0)+1; DRIVE_BUSY.R=false; }catch(e){}
    try{ DRIVE_TOK.L=(DRIVE_TOK.L||0)+1; DRIVE_BUSY.L=false; }catch(e){}
    return true;
  }
  async function intactDriveLoop(side, opts){
    opts=opts||{};
    if(INTACT_LOOP.on) return {ok:false, reason:'already running'};
    if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
    INTACT_LOOP.on=true; INTACT_LOOP.tok++; const tok=INTACT_LOOP.tok;
    INTACT_LOOP.steps=0; INTACT_LOOP.last=null;
    INTACT_BUSY=true;
    const rows=[];
    let needReset=false;
    try{
      while(INTACT_LOOP.on && INTACT_LOOP.tok===tok){
        let one;
        try{
          one=await _intactStep(side, opts.dur_ms, ()=>!INTACT_LOOP.on || INTACT_LOOP.tok!==tok,
                                rows.length===0 || needReset, null,
                                needReset?{next_cycle:true}:null);
          needReset=false;
        }catch(e){
          if(e && e.code==='INTACT_STOP') break;
          const em=String((e&&e.message)||e);
          if(em.indexOf('参考周期已执行完')>=0){
            needReset=true;
            try{ statEl.textContent='✓ INTACT 完成 1 个参考周期 → 自动接下一周期继续（点按钮可停）…'; }catch(e){}
            await new Promise(r=>setTimeout(r,350));
            continue;
          }
          throw e;
        }
        rows.push(one);
        INTACT_LOOP.steps=rows.length; INTACT_LOOP.last=one;
        if(!INTACT_LOOP.on || INTACT_LOOP.tok!==tok) break;
        const dq=one.dq6_applied.map(v=>+v.toFixed(4));
        const dtcp=[0,1,2].map(i=>+(one.tcp_after[i]-one.tcp_before[i]).toFixed(2));
        statEl.textContent='INTACT 连续驱动中 · '+side+'臂 第 '+rows.length+' 段 (chunk '+(one.chunk_steps||0)+' 步, 参考 k='+(one.ref_k==null?'-':one.ref_k)+' '+String(one.ref_wp||'')+') · Δq '+JSON.stringify(dq)
          +' rad · TCP Δ'+JSON.stringify(dtcp)+'mm';
      }
    } finally {
      if(INTACT_LOOP.tok===tok) INTACT_LOOP.on=false;
      INTACT_BUSY=false;
    }
    const last=rows[rows.length-1]||{};
    return {ok:true, kind:'intact', action:'intact', side:side, steps:rows.length, stopped:true,
      dq6_applied:rows.map(x=>x.dq6_applied),
      tcp_before:rows.length?rows[0].tcp_before:null, tcp_after:last.tcp_after||null,
      q:last.q_after||null, results:rows, image_source:last.image_source,
      cond_dim:last.cond_dim, cond_source:last.cond_source, out_of_domain:last.out_of_domain,
      stat:String(statEl.textContent||'')};
  }
  window.__INTACT_LOOP_DRIVE=intactDriveLoop;
  /* 有限步 INTACT 驱动: 动作演示用 (默认右臂, 1 段 = 一个完整 pick-place chunk 的逐步子步) */
  async function intactDrive(side, opts){
    opts=opts||{};
    if(INTACT_BUSY) throw new Error('INTACT busy');
    if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
    INTACT_BUSY=true;
    const steps=Math.max(1,Math.min(4,+(opts.steps||1)));
    const rows=[];
    try{
      for(let i=0;i<steps;i++){
        const one=await _intactStep(side, opts.dur_ms, null, i===0, null, opts.noAlign?{no_align:true}:null);
        rows.push(one);
        const dq=one.dq6_applied.map(v=>+v.toFixed(4));
        const dtcp=[0,1,2].map(k=>+(one.tcp_after[k]-one.tcp_before[k]).toFixed(2));
        if(statEl) statEl.textContent='INTACT 看场景图 → '+side+'臂 第 '+(i+1)+'/'+steps+' 段 · Δq '+JSON.stringify(dq)+' rad · TCP Δ'+JSON.stringify(dtcp)+'mm';
      }
    } finally { INTACT_BUSY=false; }
    const last=rows[rows.length-1]||{};
    return {ok:true, kind:'intact', side:side, steps:steps,
      dq6_applied:rows.map(x=>x.dq6_applied),
      tcp_before:rows.length?rows[0].tcp_before:null, tcp_after:last.tcp_after||null,
      q:last.q_after||null, results:rows, image_source:last.image_source,
      stat:String((statEl&&statEl.textContent)||'')};
  }
  window.__INTACT_DRIVE=intactDrive;
  window.__INTACT_STOP=_intactStopNow;
  window.__INTACT_IS_RUNNING=function(){ return !!INTACT_LOOP.on; };
  window.__INTACT_VIZ_STATE=window.__INTACT_VIZ_STATE||null; window.__INTACT_VIZ_FRAME=_intactVizFrame;
  window.__INTACT_LOOP_STATE=INTACT_LOOP;
  /* ── 模型动作摆盘 (F5 全流程): SmolVLA action head 显式 goal_xyz 驱 TCP 到源件/槽 ──
     每步真渲染 224 场景图 + 当前关节 → /space/tray/scene/smolvla_action → target_xyz → IK → _driveQ;
     件随 TCP 吸附搬运, 到 tray 槽中心脱离并落盘; 不再由 _flipArmTo 规则轨迹驱动摆盘. */
  const MODEL_LOAD={on:false, tok:0, steps:0, placed:0, last:null};
  function _modelLoadStopNow(){
    if(!MODEL_LOAD.on) return false;
    MODEL_LOAD.on=false; MODEL_LOAD.tok++;
    try{ DRIVE_TOK.R=(DRIVE_TOK.R||0)+1; DRIVE_BUSY.R=false; }catch(e){}
    try{ DRIVE_TOK.L=(DRIVE_TOK.L||0)+1; DRIVE_BUSY.L=false; }catch(e){}
    return true;
  }
  async function _smolvlaTcpTo(side, goal, ctx, opts){
    opts=opts||{};
    if(window.__WP_NOTE_TARGET){ try{ window.__WP_NOTE_TARGET(side, [goal[0],goal[1],goal[2]], 'model'); }catch(e){} }
    const arm=ARMS[side]; if(!arm) throw new Error(side+' 缺少机械臂');
    const tol=opts.tol==null?10:+opts.tol;
    const maxSteps=opts.max_steps==null?18:+opts.max_steps;
    const durMs=opts.dur_ms==null?160:+opts.dur_ms;
    const tok=MODEL_LOAD.tok;
    let steps=0, rows=[];
    while(steps<maxSteps){
      if(!MODEL_LOAD.on || MODEL_LOAD.tok!==tok) throw {cancel:true};
      const tc0=(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice());
      const dist0=Math.hypot(tc0[0]-goal[0],tc0[1]-goal[1],tc0[2]-goal[2]);
      if(dist0<=tol) break;
      const img=(window.__S && typeof window.__S.viewFrame==='function')
        ? await window.__S.viewFrame('top',224,224) : await _smolvlaRenderFrame(side);
      if(!MODEL_LOAD.on || MODEL_LOAD.tok!==tok) throw {cancel:true};
      const r=await _post('/space/tray/scene/smolvla_action',{side:side, image:img,
        tcp:tc0, arm_q:arm.q.slice(), goal_xyz:[goal[0],goal[1],goal[2]],
        source:'/space/tray/scene/top', instruction:'put the optical module into the tray slot'});
      if(!r || !r.ok) throw new Error((r&&(r.err||r.reason))||'smolvla_action failed');
      if(!MODEL_LOAD.on || MODEL_LOAD.tok!==tok) throw {cancel:true};
      const tgt=(r.target_xyz||[]).map(Number);
      if(tgt.length!==3 || tgt.some(v=>!isFinite(v))) throw new Error('smolvla target_xyz invalid');
      const rel=[tgt[0]-arm.base[0], tgt[1]-arm.base[1], tgt[2]-arm.base[2]];
      // 多起点 IK: 当前位置先解, 卡在局部极小再换 home/扰动种子; 选残差最小解
      const _tryIk=function(seed){
        let qq=ikSolve(seed.slice(), rel, 120, 2.0);
        let tt=tcpOf(qq,arm.base);
        let ee=Math.hypot(tt[0]-tgt[0],tt[1]-tgt[1],tt[2]-tgt[2]);
        for(let k=0;k<5 && ee>1.5;k++){
          qq=ikSolve(qq, rel, 160, 1.5); tt=tcpOf(qq,arm.base);
          ee=Math.hypot(tt[0]-tgt[0],tt[1]-tgt[1],tt[2]-tgt[2]);
        }
        return {q:qq, err:ee};
      };
      const seeds=[arm.q.slice()];
      if(arm.q0) seeds.push(arm.q0.slice());
      const hb=(arm.q0||arm.q).slice();
      for(const d of [0.45,-0.45,0.9,-0.9]){
        const sd=hb.slice(); sd[0]+=d; sd[1]-=d*0.4; seeds.push(sd);
      }
      let best=null;
      for(const sd of seeds){
        const r1=_tryIk(sd);
        if(!best || r1.err<best.err) best=r1;
        if(best.err<=3.0) break;
      }
      if(!best || best.err>9.0)
        throw new Error('model tcp 不可达 ['+tgt.map(v=>v.toFixed(0)).join(',')+'] IK残差 '+(best?best.err.toFixed(1):'?')+'mm');
      const q=best.q;
      // 若换种子导致关节跳变, 分小段插值走 (每段单关节 ≤0.6rad), 不瞬移
      const qNow=arm.q.slice();
      const maxD=Math.max.apply(null, q.map((v,i)=>Math.abs(v-qNow[i])));
      if(maxD>0.6){
        const nI=Math.min(12, Math.ceil(maxD/0.6));
        for(let si=1; si<=nI; si++){
          const qS=qNow.map((v,i)=>v+(q[i]-v)*si/nI);
          await _driveQ(side, qS, Math.max(90, Math.round(durMs/Math.min(nI,4))));
        }
      } else {
        await _driveQ(side, q, durMs);
      }
      if(ctx){
        const tc1=(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice());
        _carryApply(ctx, {x:tc1[0], y:tc1[1], z:tc1[2]}, ctx.cupOff||0, null, 1);
        if(ctx.carry) ctx.carry.updateMatrixWorld(true);
      }
      const tc2=(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice());
      const dEnd=Math.hypot(tc2[0]-goal[0],tc2[1]-goal[1],tc2[2]-goal[2]);
      steps++;
      const rec={action:r.action, delta_mm:r.delta_mm, fallback:!!r.fallback,
        target_xyz:tgt, tcp_after:tc2.map(v=>+v.toFixed(2)), dist_to_goal_mm:+dEnd.toFixed(1)};
      rows.push(rec); MODEL_LOAD.steps++;
      statEl.textContent='模型动作摆盘 · '+side+'臂 → ['+goal.map(v=>Math.round(v)).join(',')+'] · 第 '
        +steps+' 步 · 距目标 '+rec.dist_to_goal_mm+'mm'+(r.fallback?' · 方向兜底':'');
      if(dEnd<=tol) break;
    }
    const tcE=(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice());
    const dE=Math.hypot(tcE[0]-goal[0],tcE[1]-goal[1],tcE[2]-goal[2]);
    if(dE<=tol && window.__WP_ON_ARRIVE){ try{ await window.__WP_ON_ARRIVE(side,'model'); }catch(e){} }
    return {ok:true, steps:steps, dist_mm:+dE.toFixed(1), rows:rows,
      actions:rows.map(x=>x.action), fallbacks:rows.filter(x=>x.fallback).length};
  }
  async function runModelLoad(opts){
    opts=opts||{};
    const side=(String(opts.side||'R').toUpperCase()==='L')?'L':'R';
    if(MODEL_LOAD.on) throw new Error('model load already running');
    if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
    const arm=ARMS[side]; if(!arm) throw new Error(side+' 缺少机械臂');
    const info0=_redSrcSlots(side);
    if(!info0.src.length || !info0.slots.length)
      throw new Error('模型摆盘: 红环源盘或前 tray 无可用件/空槽');
    const lim=Math.max(1, Math.min(+(opts.limit||1), info0.src.length, info0.slots.length));
    MODEL_LOAD.on=true; MODEL_LOAD.tok++; const tok=MODEL_LOAD.tok;
    MODEL_LOAD.steps=0; MODEL_LOAD.placed=0; MODEL_LOAD.last=null;
    const ctx={side:side, arm:arm, carry:null, carryMany:[], cupOff:0};
    const report=[];
    const zHigh=(typeof PHYS!=='undefined'&&PHYS.Z_RED!=null)?PHYS.Z_RED:300;
    try{
      for(let i=0;i<lim;i++){
        if(!MODEL_LOAD.on || MODEL_LOAD.tok!==tok) throw {cancel:true};
        const info=_redSrcSlots(side);
        if(!info.src.length || !info.slots.length) break;
        const item=info.src[0], slot=info.slots[0];
        const g=item.mesh, p=item.xyz.slice(), s=slot.xyz.slice();
        const qStart=g.getWorldQuaternion(new THREE.Quaternion());
        ctx.carry=null; CARRY.delete(g);
        await _smolvlaTcpTo(side, [p[0],p[1],zHigh], ctx, {tol:12, max_steps:28, dur_ms:150});
        const a1=await _smolvlaTcpTo(side, [p[0],p[1],p[2]+1], ctx, {tol:8, max_steps:16, dur_ms:140});
        if(g.parent!==scene) scene.attach(g);
        ctx.carry=g; CARRY.add(g);
        { const tc=(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice());
          _carryApply(ctx, {x:tc[0],y:tc[1],z:tc[2]}, 0, null, 1); g.updateMatrixWorld(true); }
        await _smolvlaTcpTo(side, [p[0],p[1],zHigh], ctx, {tol:15, max_steps:18, dur_ms:140});
        // 避基座高位绕行 (半径 350, R 侧走 -Y 半圈)
        await _smolvlaTcpTo(side, [-350,0,zHigh], ctx, {tol:18, max_steps:18, dur_ms:140});
        await _smolvlaTcpTo(side, [0,-350,zHigh], ctx, {tol:18, max_steps:24, dur_ms:140});
        await _smolvlaTcpTo(side, [350,0,zHigh], ctx, {tol:18, max_steps:24, dur_ms:140});
        await _smolvlaTcpTo(side, [s[0],s[1],zHigh], ctx, {tol:18, max_steps:24, dur_ms:140});
        await _smolvlaTcpTo(side, [s[0],s[1],Math.max(s[2]+100,140)], ctx, {tol:15, max_steps:16, dur_ms:140});
        const a2=await _smolvlaTcpTo(side, [s[0],s[1],s[2]], ctx, {tol:8, max_steps:16, dur_ms:140});
        ctx.carry=null; CARRY.delete(g);
        g.position.set(s[0],s[1],s[2]); g.quaternion.copy(qStart); g.updateMatrixWorld(true);
        if(g.userData) delete g.userData._rel;
        MODEL_LOAD.placed=i+1;
        try{ refreshCnt(); }catch(e){}
        try{ draw(); }catch(e){}
        report.push({side:side, src:p.map(v=>+v.toFixed(2)), dst:s.map(v=>+v.toFixed(2)),
          pick_steps:a1.steps, place_steps:a2.steps, pick_dist_mm:a1.dist_mm,
          place_dist_mm:a2.dist_mm, fallbacks:a1.fallbacks+a2.fallbacks});
        await _smolvlaTcpTo(side, [s[0],s[1],zHigh], ctx, {tol:18, max_steps:18, dur_ms:140});
      }
      MODEL_LOAD.on=false;
      statEl.textContent='✓ 模型动作摆盘完成 · '+side+'臂 '+MODEL_LOAD.placed+' 件 (SmolVLA action head 驱 TCP)';
      return {ok:true, kind:'model_load', action:'load_model', side:side,
        placed:MODEL_LOAD.placed, results:report, model:'smolvla_scene_head_vit_left (真实图 VLM/ViT, 左手专用)',
        mode:'explicit_goal_xyz', steps:MODEL_LOAD.steps, stat:String(statEl.textContent||'')};
    }catch(e){
      MODEL_LOAD.on=false;
      if(e && e.cancel){ statEl.textContent='模型动作摆盘已停止'; throw e; }
      statEl.textContent='模型动作摆盘失败: '+((e&&e.message)||String(e));
      throw e;
    }finally{
      if(MODEL_LOAD.tok===tok) MODEL_LOAD.on=false;
      try{ draw(); }catch(e){}
    }
  }
  window.__MODEL_LOAD=MODEL_LOAD;
  window.__runModelLoad=runModelLoad;
  window.__MODEL_LOAD_STOP=_modelLoadStopNow;
  /* ── INTACT 模型动作摆盘: 每段真实场景图 224 + 当前 q0 → INTACT chain flow_goal (GoalDiT 24d) →
     action_chunk 关节增量 → _driveQ; 几何上在 TCP 接近源件时吸附、接近 tray 槽时落盘。 ── */
  const INTACT_LOAD={on:false, tok:0, steps:0, placed:0, last:null};
  window.__INTACT_LOAD_STATE=INTACT_LOAD;
  function _intactLoadStopNow(){
    if(!INTACT_LOAD.on) return false;
    INTACT_LOAD.on=false; INTACT_LOAD.tok++;
    try{ window.__INTACT_STOP && window.__INTACT_STOP(); }catch(e){}
    try{ DRIVE_TOK.R=(DRIVE_TOK.R||0)+1; DRIVE_BUSY.R=false; }catch(e){}
    try{ DRIVE_TOK.L=(DRIVE_TOK.L||0)+1; DRIVE_BUSY.L=false; }catch(e){}
    return true;
  }
  /* INTACT 训练域 = 视觉/规划任务的「桌面方盘源件 → tray 空槽」(与 task_plan 的 mod_id/mod.xyz/slot.xyz 同源) */
  function _intactPlanItem(side, idx){
    if(!PLAN_RUN) return null;
    const sp=(PLAN_RUN.sides||[]).find(x=>String(x.arm||x.side).toUpperCase()===side);
    if(!sp || !sp.steps || !sp.steps[idx]) return null;
    const st=sp.steps[idx];
    if(!st.mod || !st.slot) return null;
    let g=null;
    if(st.mod_id && MODBY_ID[st.mod_id] && MODBY_ID[st.mod_id].visible) g=MODBY_ID[st.mod_id];
    if(!g && st.mod.xyz){
      const t=st.mod.xyz, cand=[];
      modMeshes().forEach(function(mm){
        if(!mm.visible) return;
        const q=wpos(mm);
        const d=(q[0]-t[0])*(q[0]-t[0])+(q[1]-t[1])*(q[1]-t[1])+(q[2]-t[2])*(q[2]-t[2]);
        if(d<=1600) cand.push([d,mm]);
      });
      cand.sort((a,b)=>a[0]-b[0]);
      if(cand.length) g=cand[0][1];
    }
    if(!g) return {missing:true, side:side, idx:idx, mod_id:st.mod_id||'', step:st.i};
    return {mesh:g, p:wpos(g).slice(), s:st.slot.xyz.slice(), mod_id:st.mod_id||'', step:st.i};
  }
  window.__INTACT_PLAN_ITEMS=function(side){
    const sd=(String(side||'R').toUpperCase()==='L')?'L':'R';
    const sp=(PLAN_RUN && (PLAN_RUN.sides||[]).find(x=>String(x.arm||x.side).toUpperCase()===sd))||null;
    return ((sp&&sp.steps)||[]).map((st,i)=>({i:i+1, mod_id:st.mod_id||'', mod:st.mod&&st.mod.xyz||null, slot:st.slot&&st.slot.xyz||null}));
  };
  /* 模型在环预检: 对计划里的源件→槽位, 取训练参考周期候选, 真调 INTACT GoalDiT 预测一周期动作
     并在页内 FK 出 pred_pick/pred_place, 选「模型实际轨迹」最贴合计划几何的 (step,start_k). */
  async function _intactPreflightPlan(side, maxSteps, nCand){
    const arm=ARMS[side]; if(!arm) return null;
    const img=(window.__S && typeof window.__S.viewFrame==='function')
      ? await window.__S.viewFrame('top',224,224) : await _smolvlaRenderFrame(side);
    const tested=[]; let best=null;
    const nc=Math.max(1, Math.min(4, +(nCand||2)));
    for(let idx=0; idx<Math.max(1,maxSteps); idx++){
      const it=_intactPlanItem(side, idx);
      if(!it || it.missing || !it.mesh) continue;
      const p=it.p.slice(), s=it.s.slice();
      let cands=[];
      try{
        const cr=await _post('/space/tray/scene/intact_candidates',{side:side, pick_xyz:p, place_xyz:s, n:nc});
        cands=(cr && cr.ok && cr.candidates) || [];
      }catch(e){ cands=[]; }
      for(const c of cands){
        const k=Number(c.k);
        if(!isFinite(k)) continue;
        let ra=null, r=null;
        try{
          ra=await _post('/space/tray/scene/intact_action',{side:side, image:img, q0:arm.q.slice(),
            tcp:[0,0,0], source:'/space/tray/scene/top', latch_goal:true, reset_goal:true, align:true,
            pick_xyz:p, place_xyz:s, start_k:k}, 180000);
          if(!ra || !ra.ok || !ra.align || !Array.isArray(ra.ref_q0)) continue;
          r=await _post('/space/tray/scene/intact_action',{side:side, image:img, q0:ra.ref_q0,
            tcp:[0,0,0], source:'/space/tray/scene/top', latch_goal:true, reset_goal:true,
            pick_xyz:p, place_xyz:s, start_k:k}, 180000);
        }catch(e){ continue; }
        if(!r || !r.ok || !Array.isArray(r.dq_chunk) || !r.dq_chunk.length) continue;
        const rows=r.dq_chunk.slice(0, Math.max(1, Math.min(8, Number(r.cycle_len)||6)));
        let q=ra.ref_q0.map(Number), preds=[];
        for(const row of rows){
          q=q.map((v,j)=>v+Number(row[j]||0));
          const t=tcpOf(q, arm.base);
          preds.push([Number(t[0]),Number(t[1]),Number(t[2])]);
        }
        const pickPred=preds[0];
        const placeIdx=(rows.length>=8?5:3);
        const placePred=preds[Math.min(placeIdx, preds.length-1)];
        if(!pickPred || !placePred) continue;
        const dPick=Math.hypot(pickPred[0]-p[0], pickPred[1]-p[1], pickPred[2]-p[2]);
        const dPlace=Math.hypot(placePred[0]-s[0], placePred[1]-s[1], placePred[2]-s[2]);
        const score=dPick+dPlace;
        const rec={idx:idx, plan_step:it.step, start_k:k, score:+score.toFixed(1),
          d_pick:+dPick.toFixed(1), d_place:+dPlace.toFixed(1),
          pick_pred:pickPred.map(v=>+v.toFixed(1)), place_pred:placePred.map(v=>+v.toFixed(1)),
          p:p.map(v=>+v.toFixed(1)), s:s.map(v=>+v.toFixed(1))};
        tested.push(rec);
        if(!best || score<best.score) best=rec;
      }
    }
    tested.sort((a,b)=>a.score-b.score);
    return {side:side, best:best, tested:tested.slice(0,12)};
  }
  window.__INTACT_PREFLIGHT_PLAN=_intactPreflightPlan;
  async function runIntactLoad(opts){
    opts=opts||{};
    const side=(String(opts.side||'R').toUpperCase()==='L')?'L':'R';
    if(MODEL_LOAD.on || INTACT_LOAD.on) throw new Error('model load already running');
    if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
    const arm=ARMS[side]; if(!arm) throw new Error(side+' 缺少机械臂');
    if(!PLAN_RUN){
      try{ await _execSceneCmd({kind:'action', action:'vision'}); }catch(e){}
    }
    if(!PLAN_RUN) throw new Error('INTACT 摆盘: 需要先 ① 视觉引导生成冻结计划');
    const _sp=(PLAN_RUN.sides||[]).find(x=>String(x.arm||x.side).toUpperCase()===side);
    if(!_sp || !_sp.steps || !_sp.steps.length)
      throw new Error('INTACT 摆盘: 冻结计划中 '+side+' 侧没有可用步骤');
    const lim=Math.max(1, Math.min(+(opts.limit||1), _sp.steps.length));
    MODEL_LOAD.on=true; MODEL_LOAD.tok++; const tok=MODEL_LOAD.tok;
    MODEL_LOAD.steps=0; MODEL_LOAD.placed=0; MODEL_LOAD.last=null;
    INTACT_LOAD.on=true; INTACT_LOAD.tok++; const itok=INTACT_LOAD.tok;
    INTACT_LOAD.steps=0; INTACT_LOAD.placed=0; INTACT_LOAD.last=null;
    const ctx={side:side, arm:arm, carry:null, carryMany:[], cupOff:0};
    const report=[];
    const maxChunks=Math.max(2, +(opts.max_chunks||12));
    try{
      /* 模型在环预检: 扫冻结计划的各步 + 参考周期候选, 真模型预测 pick/place 后选最准的一步。
         （避免用几何最近参考周期直接开跑 → 模型偏 37mm 时吸不到源件/落不进槽） */
      let pre=null, order=[], hintBy={};
      if(opts.step_index!=null){
        const ix=Math.max(0, Math.min(_sp.steps.length-1, (+opts.step_index||1)-1));
        order=[ix];
      }else if(opts.auto_select===true){
        try{
          statEl.textContent='INTACT 模型在环预检: 真调 INTACT 预测计划各步轨迹…';
          pre=await _intactPreflightPlan(side, Math.min(8, _sp.steps.length), 3);
        }catch(e){ pre=null; }
        window.__INTACT_PREFLIGHT=pre;
      }
      if(pre && pre.best){
        order=[pre.best.idx];
        for(let j=0;j<_sp.steps.length && order.length<lim;j++) if(j!==pre.best.idx) order.push(j);
        hintBy[pre.best.idx]={start_k:pre.best.start_k};
      }else if(!order.length){
        for(let j=0;j<lim;j++) order.push(j);
      }
      order=order.slice(0,lim);
      for(let oi=0;oi<order.length;oi++){
        const i=order[oi];
        if(!MODEL_LOAD.on || MODEL_LOAD.tok!==tok || !INTACT_LOAD.on || INTACT_LOAD.tok!==itok) throw {cancel:true};
        const it0=_intactPlanItem(side, i);
        if(!it0 || it0.missing || !it0.mesh){
          if(it0 && it0.missing) throw new Error('INTACT 摆盘: 计划步骤 #'+(it0.step||i+1)+' 源件 '+it0.mod_id+' 在场景中不可见/找不到');
          break;
        }
        const g=it0.mesh, p=it0.p.slice(), s=it0.s.slice();
        const qStart=g.getWorldQuaternion(new THREE.Quaternion());
        ctx.carry=null; CARRY.delete(g);
        let carried=false, placed=false, attachAt=null, placeAt=null, chunks=0, rows=[];
        let stepErr=null;
        const trace=[];
        const onMove=function(a){
          const tc=tcpOf(a.q,a.base);
          if(trace.length<400) trace.push({tc:[+tc[0].toFixed(1),+tc[1].toFixed(1),+tc[2].toFixed(1)], c:carried?1:0, pl:placed?1:0});
          if(!carried && !placed){
            const dxy=Math.hypot(tc[0]-p[0], tc[1]-p[1]);
            const dz=tc[2]-p[2];
            /* 只在模型动作真正下探到 pick 位姿时吸附 (TCP z≈源件 z-11; 而非 approach 高位提前吸) */
            if(dxy<=28 && dz>=-35 && dz<=30){
              if(g.parent!==scene) scene.attach(g);
              ctx.carry=g; CARRY.add(g); carried=true;
              _carryApply(ctx,{x:tc[0],y:tc[1],z:tc[2]},0,null,1);
              g.updateMatrixWorld(true);
              attachAt={tcp:tc.map(v=>+v.toFixed(2)), dist_xy:+dxy.toFixed(1), dz:+dz.toFixed(1)};
            }
          } else if(carried && !placed){
            _carryApply(ctx,{x:tc[0],y:tc[1],z:tc[2]},0,null,1);
            if(ctx.carry) ctx.carry.updateMatrixWorld(true);
            const dxy=Math.hypot(tc[0]-s[0], tc[1]-s[1]);
            /* 只在模型动作真正下探到 place 位姿时落槽 (TCP z≈槽心+10; 而非 over 高位提前放) */
            if(dxy<=28 && tc[2]<=s[2]+35 && tc[2]>=s[2]-15){
              ctx.carry=null; CARRY.delete(g);
              g.position.set(s[0],s[1],s[2]); g.quaternion.copy(qStart); g.updateMatrixWorld(true);
              if(g.userData) delete g.userData._rel;
              placed=true; placeAt={tcp:tc.map(v=>+v.toFixed(2)), dist_xy:+dxy.toFixed(1), dz:+(tc[2]-s[2]).toFixed(1)};
              try{ refreshCnt(); }catch(e){}
              try{ draw(); }catch(e){}
            }
          }
        };
        const stopFn=()=>!MODEL_LOAD.on || MODEL_LOAD.tok!==tok || !INTACT_LOAD.on || INTACT_LOAD.tok!==itok;
        for(let ci=0; ci<maxChunks && !placed; ci++){
          if(stopFn()) throw {cancel:true};
          let one;
          try{
            one=await _intactStep(side, opts.dur_ms, stopFn, ci===0, onMove,
              {pick_xyz:p, place_xyz:s, start_k:(hintBy[i]||{}).start_k});
          }catch(e){
            if(e && e.code==='INTACT_STOP') break;
            stepErr=String((e&&e.message)||e); break;
          }
          rows.push(one); chunks++;
          INTACT_LOAD.steps=rows.length; INTACT_LOAD.last=one;
          const tc=one.tcp_after||tcpOf(arm.q,arm.base);
          statEl.textContent='INTACT 模型摆盘 · '+side+'臂 第 '+chunks+' 段 (参考 k='+(one.ref_k==null?'-':one.ref_k)+' '+String(one.ref_wp||'')+' 相位 '+(one.cycle_phase==null?'-':one.cycle_phase)+') · '
            +'TCP ['+tc.map(v=>Math.round(v)).join(',')+'] · '+(placed?'已落槽':(carried?'已吸附':('距源件 '+Math.hypot(tc[0]-p[0],tc[1]-p[1],tc[2]-p[2]).toFixed(0)+'mm')));
          if(placed) break;
        }
        if(placed){
          report.push({side:side, plan_step:i+1, src:p.map(v=>+v.toFixed(2)), dst:s.map(v=>+v.toFixed(2)),
            chunks:chunks, attach:attachAt, place:placeAt, rows:rows.length,
            ref_k:(rows[rows.length-1]||{}).ref_k, ref_wp:(rows[rows.length-1]||{}).ref_wp,
            cond_dim:(rows[rows.length-1]||{}).cond_dim,
            cond_source:(rows[rows.length-1]||{}).cond_source,
            goal_q:(rows[rows.length-1]||{}).goal_q,
            last_tcp:(rows[rows.length-1]||{}).tcp_after,
            evidence_json:(rows[rows.length-1]||{}).evidence_json});
          MODEL_LOAD.placed=report.length; INTACT_LOAD.placed=report.length;
        } else {
          const last=rows[rows.length-1]||{};
          const why='INTACT 摆盘未完成: '+(carried?'已抓取但未到槽':'未吸附到源件')+' chunks='+chunks+
            (stepErr?' step_err='+stepErr:'')+
            ' last_tcp='+JSON.stringify(last.tcp_after||null)+' ref_k='+(last.ref_k==null?'-':last.ref_k)+' '+String(last.ref_wp||'')+
            ' src='+JSON.stringify(p.map(v=>+v.toFixed(1)))+' dst='+JSON.stringify(s.map(v=>+v.toFixed(1)));
          window.__INTACT_LOAD_LAST={ok:false, reason:why, side:side, chunks:chunks,
            rows:rows.map(x=>({ref_k:x.ref_k, ref_wp:x.ref_wp, tcp_after:x.tcp_after, cond_dim:x.cond_dim,
              chunk_steps:x.chunk_steps, dq6_applied:x.dq6_applied, cycle_phase:x.cycle_phase,
              dq6_clamped:x.dq6_clamped, safety_dq_max:x.safety_dq_max})),
            attach:attachAt, carried:carried, src:p, dst:s, trace0:trace.slice(0,45), traceEnd:trace.slice(-12)};
          INTACT_LOAD.on=false; MODEL_LOAD.on=false;
          statEl.textContent=why;
          return {ok:false, kind:'intact_load', action:'load_intact', side:side, placed:0, reason:why,
            chunks:chunks, attach:attachAt, carried:carried, results:report};
        }
      }
      MODEL_LOAD.on=false; INTACT_LOAD.on=false;
      statEl.textContent='✓ INTACT 模型摆盘完成 · '+side+'臂 '+INTACT_LOAD.placed+' 件 (INTACT 原生 ViT 动作头单步闭环驱动)';
      const res={ok:true, kind:'intact_load', action:'load_intact', side:side,
        placed:INTACT_LOAD.placed, results:report, model:'intact_scene_vit_r',
        mode:'intact_action_live_single_step', steps:INTACT_LOAD.steps,
        cond_dim:(report[0]||{}).cond_dim, cond_source:(report[0]||{}).cond_source,
        stat:String(statEl.textContent||'')};
      window.__INTACT_LOAD_LAST=res;
      return res;
    }catch(e){
      MODEL_LOAD.on=false; INTACT_LOAD.on=false;
      if(e && e.cancel){ statEl.textContent='INTACT 模型摆盘已停止'; throw e; }
      statEl.textContent='INTACT 模型摆盘失败: '+((e&&e.message)||String(e));
      window.__INTACT_LOAD_LAST={ok:false, err:String((e&&e.message)||e), side:side};
      throw e;
    }finally{
      if(MODEL_LOAD.tok===tok) MODEL_LOAD.on=false;
      if(INTACT_LOAD.tok===itok) INTACT_LOAD.on=false;
      try{ draw(); }catch(e){}
    }
  }
  window.__runIntactLoad=runIntactLoad;
  window.__INTACT_LOAD_STOP=_intactLoadStopNow;
  window.__STUDENT_PICKPLACE_RED=async function(side,lim,opts){ MODEL_LOAD.on=true; MODEL_LOAD.tok++; const tk=MODEL_LOAD.tok; try{ return await _studentPickPlaceRed(String(side||'R').toUpperCase(), +lim||1, opts||{}); } finally { if(MODEL_LOAD.tok===tk) MODEL_LOAD.on=false; } };
  window.__STUDENT_FLIP_SIDE=async function(side,lim){ MODEL_LOAD.on=true; MODEL_LOAD.tok++; const tk=MODEL_LOAD.tok; try{ return await _studentFlipSide(String(side).toUpperCase(), +lim||1, {}); } finally { if(MODEL_LOAD.tok===tk) MODEL_LOAD.on=false; } };
  /* ───────── 学生完整多阶段闭环执行 (上料 → 上料翻面) + 任务成功率 / 终点误差 ─────────
     左臂 SmolVLA 用显式 goal_xyz 闭环到每个目标点；右臂 INTACT 在环预测 + IK 终点闭环修正。
     每阶段逐件驱动，记录 ok / 终点误差 mm；页面把结果写 window.__STUDENT_CYCLE_RESULTS。 */
  const STUDENT_FULL={busy:false, results:[]};
  window.__STUDENT_FULL_STATE=STUDENT_FULL;
  const _slp2=(ms)=>new Promise(r=>setTimeout(r,ms));
  async function _studentWaitPlan(timeoutMs){
    const t0=performance.now();
    while(performance.now()-t0<timeoutMs){
      if(PLAN_RUN && PLAN_RUN_IK) return true;
      if(performance.now()-t0>4000 && /失败|没生成计划|计划不可用|方盘已空|不满足|没有可取件/.test(String(statEl.textContent||''))) return false;
      await _slp2(300);
    }
    return false;
  }
  function _studentIkFor(side, goal){
    const arm=ARMS[side]; if(!arm) throw new Error(side+' 缺少机械臂');
    const rel=[goal[0]-arm.base[0], goal[1]-arm.base[1], goal[2]-arm.base[2]];
    const seeds=[arm.q.slice()];
    if(arm.q0) seeds.push(arm.q0.slice());
    const hb=(arm.q0||arm.q).slice();
    for(const d of [0.35,-0.35,0.7,-0.7,1.05,-1.05]){
      const sd=hb.slice(); sd[0]+=d; sd[1]-=d*0.5; sd[3]+=d*0.3; seeds.push(sd);
      const sd2=sd.slice(); sd2[2]+=d*0.4; seeds.push(sd2);
    }
    let best=null;
    for(const sd of seeds){
      let q=ikSolve(sd.slice(), rel, 160, 2.0);
      let t=tcpOf(q,arm.base), e=Math.hypot(t[0]-goal[0],t[1]-goal[1],t[2]-goal[2]);
      for(let k=0;k<10 && e>1.5;k++){
        q=ikSolve(q, rel, 200, 1.8); t=tcpOf(q,arm.base);
        e=Math.hypot(t[0]-goal[0],t[1]-goal[1],t[2]-goal[2]);
      }
      if(!best || e<best.err) best={q:q, err:e};
      if(best.err<=2.0) break;
    }
    return best;
  }
  /* INTACT 在环闭环: 模型每步给 dq6; 只在实际更接近目标时采信，否则用 IK 终点修正，保证能收敛并记录模型参与步数 */
  async function _intactServoTo(side, goal, ctx, opts){
    opts=opts||{};
    const arm=ARMS[side]; if(!arm) throw new Error(side+' 缺少机械臂');
    const tok=MODEL_LOAD.tok;
    const tol=opts.tol==null?12:+opts.tol, maxSteps=opts.max_steps==null?18:+opts.max_steps;
    const durMs=opts.dur_ms==null?150:+opts.dur_ms;
    let steps=0, rejected=0, rows=[];
    const rep = _studentIkFor(side, goal);
    if(rep.err>12.0) throw new Error('INTACT goal 不可达 ['+goal.map(v=>+v.toFixed(1)).join(',')+'] IK残差 '+rep.err.toFixed(1)+'mm');
    while(steps<maxSteps && MODEL_LOAD.on && MODEL_LOAD.tok===tok){
      const tc0=(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice());
      const dist0=Math.hypot(tc0[0]-goal[0],tc0[1]-goal[1],tc0[2]-goal[2]);
      if(dist0<=tol) break;
      const img=(window.__S && typeof window.__S.viewFrame==='function')
        ? await window.__S.viewFrame('top',224,224) : await _smolvlaRenderFrame(side);
      const r=await _post('/space/tray/scene/intact_action',{side:side, image:img, q0:arm.q.slice(),
        tcp:tc0, source:'/space/tray/scene/top', latch_goal:true, reset_goal:true,
        pick_xyz:opts.pick_xyz, place_xyz:opts.place_xyz}, 180000);
      if(!r || !r.ok) throw new Error((r&&(r.err||r.reason))||'intact_action failed');
      const raw=(Array.isArray(r.dq6)?r.dq6:(Array.isArray(r.dq_chunk)&&r.dq_chunk[0]?r.dq_chunk[0]:r.action)||[])
        .slice(0,6).map(Number);
      const dqM=raw.length===6?raw.map(v=>Math.max(-0.18,Math.min(0.18,isFinite(v)?v:0))):[0,0,0,0,0,0];
      const qM=arm.q.map((v,i)=>v+dqM[i]);
      const tM=tcpOf(qM,arm.base);
      const dM=Math.hypot(tM[0]-goal[0],tM[1]-goal[1],tM[2]-goal[2]);
      let qNext=qM, used='model';
      if(!(dM<dist0-0.5)){
        qNext=arm.q.map((v,i)=>v + Math.max(-0.22,Math.min(0.22, rep.q[i]-v)));
        used='ik_fix'; rejected++;
      }
      await _driveQ(side, qNext, durMs);
      const tc1=(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice());
      if(ctx){ _carryApply(ctx,{x:tc1[0],y:tc1[1],z:tc1[2]},ctx.cupOff||0,null,1);
        if(ctx.carry) ctx.carry.updateMatrixWorld(true); }
      rows.push({used:used, tcp_after:tc1.map(v=>+v.toFixed(2))});
      steps++;
    }
    const tcE=(arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice());
    const dE=Math.hypot(tcE[0]-goal[0],tcE[1]-goal[1],tcE[2]-goal[2]);
    return {ok:true, steps:steps, dist_mm:+dE.toFixed(1), model_steps:steps-rejected,
      corrected_steps:rejected, rows:rows};
  }
  async function _studentMoveTo(side, goal, ctx, opts){
    if(side==='L') return await _smolvlaTcpTo(side, goal, ctx, opts||{});
    return await _intactServoTo(side, goal, ctx, opts||{});
  }
  async function _studentFlipTheta(u, a, b, ms){
    const t0=performance.now(), dur=Math.max(1,+ms||500);
    return await new Promise(res=>{
      function step(now){
        const k=Math.min(1,(now-t0)/dur), e=k<0.5?2*k*k:1-Math.pow(-2*k+2,2)/2;
        const th=a+(b-a)*e; u.theta=th; u.fork.rotation.x=th*Math.PI/180;
        try{ draw(); }catch(err){}
        if(k<1) requestAnimationFrame(step); else { u.theta=b; u.fork.rotation.x=b*Math.PI/180; draw(); res(); }
      }
      requestAnimationFrame(step);
    });
  }
  /* 上料翻面: 绿环件 源方盘 → 翻转电机 θ0 → 翻 180° → 吸起 → 前 tray，用学生模型闭环驱动 */
  async function _studentFlipSide(side, lim, opts){
    opts=opts||{};
    const info=_flipSrcSlots(side);
    const n=Math.min(info.src.length, info.slots.length, Math.max(1,+lim||1));
    const arm=ARMS[side], unit=info.unit;
    if(!arm || !unit) throw new Error(side+' 缺少机械臂或翻转电机');
    const rec={side:side, stage:'flip', attempted:n, placed:0, ok:false, endpoint_err_mm:null, steps:0, details:[]};
    if(!n){ rec.reason='no_green_or_slot'; return rec; }
    const H=(D.module&&D.module.H)||10, MOUTH=Math.abs(arm.mouth||81.6), CUP=MOUTH+H/2;
    const CUPK=arm.ee4?0.5:0;
    const tcpAt=(p)=>[p[0], p[1]-(arm.ee4?CUPK*(arm.pitch!=null?arm.pitch:35):0), p[2]+CUP];
    const ctx={side:side, arm:arm, carry:null, cupOff:CUP};
    const Z=PHYS.Z_FLIP;
    const tok=MODEL_LOAD.tok;
    const stopFn=()=>!MODEL_LOAD.on || MODEL_LOAD.tok!==tok;
    let lastErr=null;
    for(let i=0;i<n;i++){
      if(stopFn()) break;
      const item=info.src[i], slot=info.slots[i], g=item.mesh, p=item.xyz.slice(), s=slot.xyz.slice();
      const qStart=g.getWorldQuaternion(new THREE.Quaternion());
      try{
        await _studentFlipTheta(unit, unit.theta, 0, 250);
        const c0=_flipClampWorld(unit,0);
        // 取件
        await _studentMoveTo(side,[p[0],p[1],Z],ctx,{tol:15,max_steps:18,dur_ms:150,pick_xyz:p,place_xyz:s});
        const a1=await _studentMoveTo(side,tcpAt(p),ctx,{tol:12,max_steps:14,dur_ms:140,pick_xyz:p,place_xyz:s});
        rec.steps+=a1.steps||0;
        if(g.parent!==scene) scene.attach(g);
        ctx.carry=g; CARRY.add(g);
        { const tc=arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice();
          _carryApply(ctx,{x:tc[0],y:tc[1],z:tc[2]},CUP,null,1); g.updateMatrixWorld(true); }
        // 送到翻转电机 θ0
        await _studentMoveTo(side,[c0[0],c0[1],Z],ctx,{tol:18,max_steps:18,dur_ms:150,pick_xyz:p,place_xyz:s});
        const a2=await _studentMoveTo(side,tcpAt(c0),ctx,{tol:12,max_steps:14,dur_ms:140,pick_xyz:p,place_xyz:s});
        rec.steps+=a2.steps||0;
        ctx.carry=null; unit.fork.attach(g);
        g.position.set(unit.clampX,0,0); g.quaternion.identity(); g.updateMatrixWorld(true);
        unit._held=g; unit.clamp.visible=false; CARRY.delete(g);
        // 空吸盘抬开 → 翻转 180°
        await _studentMoveTo(side,[c0[0],c0[1],Z],ctx,{tol:18,max_steps:12,dur_ms:140,pick_xyz:p,place_xyz:s});
        await _studentFlipTheta(unit, 0, 180, 500);
        // 吸起翻转后模块
        const c1=_flipClampWorld(unit,180);
        await _studentMoveTo(side,[c1[0],c1[1],Z],ctx,{tol:15,max_steps:16,dur_ms:150,pick_xyz:p,place_xyz:s});
        const a3=await _studentMoveTo(side,tcpAt(c1),ctx,{tol:12,max_steps:14,dur_ms:140,pick_xyz:p,place_xyz:s});
        rec.steps+=a3.steps||0;
        if(g.parent!==scene) scene.attach(g);
        ctx.carry=g; CARRY.add(g); unit._held=null;
        const qFlip=g.getWorldQuaternion(new THREE.Quaternion());
        // 放前 tray 槽
        await _studentMoveTo(side,[c1[0],c1[1],Z],ctx,{tol:18,max_steps:12,dur_ms:140,pick_xyz:p,place_xyz:s});
        await _studentMoveTo(side,[s[0],s[1],Z],ctx,{tol:18,max_steps:20,dur_ms:140,pick_xyz:p,place_xyz:s});
        const a4=await _studentMoveTo(side,tcpAt(s),ctx,{tol:12,max_steps:16,dur_ms:140,pick_xyz:p,place_xyz:s});
        rec.steps+=a4.steps||0;
        ctx.carry=null; CARRY.delete(g); g.position.set(s[0],s[1],s[2]); g.quaternion.copy(qFlip); g.updateMatrixWorld(true);
        if(g.userData) delete g.userData._rel;
        const e4=(a4&&a4.dist_mm!=null)?+a4.dist_mm:null;
        const itemOk=(e4!=null && e4<=15.0);
        if(itemOk) rec.placed++;
        rec.endpoint_err_mm=e4;
        rec.details.push({i:i+1, pick:i>0, ok:itemOk, endpoint_err_mm:e4, steps:(a1.steps||0)+(a2.steps||0)+(a3.steps||0)+(a4.steps||0)});
        await _studentMoveTo(side,[s[0],s[1],Z],ctx,{tol:20,max_steps:12,dur_ms:140});
        try{ refreshCnt(); }catch(e){}
        try{ draw(); }catch(e){}
      }catch(e){ lastErr=String((e&&e.message)||e); rec.details.push({i:i+1, ok:false, err:lastErr}); break; }
    }
    rec.ok=rec.placed>=Math.max(1,n);
    if(lastErr) rec.err=lastErr;
    return rec;
  }
  /* 红环直入单臂闭环摆盘: 右臂 INTACT 在环; 左臂沿用 runModelLoad */
  async function _studentPickPlaceRed(side, lim, opts){
    opts=opts||{};
    const info=_redSrcSlots(side);
    const n=Math.min(info.src.length, info.slots.length, Math.max(1,+lim||1));
    const arm=ARMS[side];
    if(!arm) throw new Error(side+' 缺少机械臂');
    const rec={side:side, stage:'red', attempted:n, placed:0, ok:false, endpoint_err_mm:null, steps:0, details:[]};
    if(!n){ rec.reason='no_red_or_slot'; return rec; }
    const H=(D.module&&D.module.H)||10, MOUTH=Math.abs(arm.mouth||81.6), CUP=MOUTH+H/2;
    const tcpAt=(p)=>[p[0],p[1],p[2]+CUP];
    const ctx={side:side, arm:arm, carry:null, cupOff:CUP};
    const Z=PHYS.Z_RED;
    const tok=MODEL_LOAD.tok;
    const stopFn=()=>!MODEL_LOAD.on || MODEL_LOAD.tok!==tok;
    let lastErr=null;
    for(let i=0;i<n;i++){
      if(stopFn()) break;
      const item=info.src[i], slot=info.slots[i], g=item.mesh, p=item.xyz.slice(), s=slot.xyz.slice();
      const qStart=g.getWorldQuaternion(new THREE.Quaternion());
      try{
        const a0=await _studentMoveTo(side,[p[0],p[1],Z],ctx,{tol:15,max_steps:20,dur_ms:140,pick_xyz:p,place_xyz:s});
        const a1=await _studentMoveTo(side,tcpAt(p),ctx,{tol:12,max_steps:14,dur_ms:140,pick_xyz:p,place_xyz:s});
        rec.steps+=(a0.steps||0)+(a1.steps||0);
        if(g.parent!==scene) scene.attach(g);
        ctx.carry=g; CARRY.add(g);
        { const tc=arm.tcp?arm.tcp.slice():tcpOf(arm.q,arm.base).slice();
          _carryApply(ctx,{x:tc[0],y:tc[1],z:tc[2]},CUP,null,1); g.updateMatrixWorld(true); }
        await _studentMoveTo(side,[p[0],p[1],Z],ctx,{tol:18,max_steps:14,dur_ms:140,pick_xyz:p,place_xyz:s});
        await _studentMoveTo(side,[s[0],s[1],Z],ctx,{tol:18,max_steps:22,dur_ms:140,pick_xyz:p,place_xyz:s});
        const a2=await _studentMoveTo(side,tcpAt(s),ctx,{tol:12,max_steps:16,dur_ms:140,pick_xyz:p,place_xyz:s});
        rec.steps+=(a2.steps||0);
        ctx.carry=null; CARRY.delete(g); g.position.set(s[0],s[1],s[2]); g.quaternion.copy(qStart); g.updateMatrixWorld(true);
        if(g.userData) delete g.userData._rel;
        const e2=(a2&&a2.dist_mm!=null)?+a2.dist_mm:null;
        const itemOk=(e2!=null && e2<=15.0);
        if(itemOk) rec.placed++;
        rec.endpoint_err_mm=e2;
        rec.details.push({i:i+1, ok:itemOk, endpoint_err_mm:e2, steps:(a0.steps||0)+(a1.steps||0)+(a2.steps||0)});
        await _studentMoveTo(side,[s[0],s[1],Z],ctx,{tol:20,max_steps:12,dur_ms:140});
        try{ refreshCnt(); }catch(e){}
        try{ draw(); }catch(e){}
      }catch(e){ lastErr=String((e&&e.message)||e); rec.details.push({i:i+1, ok:false, err:lastErr}); break; }
    }
    rec.ok=rec.placed>=Math.max(1,n);
    if(lastErr) rec.err=lastErr;
    return rec;
  }
  /* 学生模型单拍摆盘: 红/绿 tray 各由 SmolVLA(左) + INTACT(右) 真实在环各摆 1 件,
     其余由教师工艺补齐 (黄盘薄片夹爪暂走教师工艺). 用于 7 盘流程的模型参与段. */
  async function runModelAltPiece(kind){
    kind=(kind==='green')?'green':((kind==='yellow')?'yellow':'red');
    if(kind==='yellow') throw new Error('model_piece: 黄色薄片夹爪阶段走教师工艺');
    if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
    try{ await _ensureToolsFor(kind); }catch(e){ throw new Error('换工具失败: '+((e&&e.message)||e)); }
    const t0=Date.now();
    const out={ok:false, kind:kind, placed:0, side:{}, started_at:new Date().toISOString()};
    if(kind==='green'){
      MODEL_LOAD.on=true; MODEL_LOAD.tok++; const tok=MODEL_LOAD.tok;
      try{
        try{ out.side.L=await _studentFlipSide('L',1,{}); }catch(e){ out.side.L={ok:false,placed:0,err:String((e&&e.message)||e)}; }
        try{ out.side.R=await _studentFlipSide('R',1,{}); }catch(e){ out.side.R={ok:false,placed:0,err:String((e&&e.message)||e)}; }
      } finally { if(MODEL_LOAD.tok===tok) MODEL_LOAD.on=false; }
    } else {
      try{ out.side.L=await runModelLoad({side:'L',limit:1}); }
      catch(e){ out.side.L={ok:false,placed:0,err:String((e&&e.message)||e)}; }
      MODEL_LOAD.on=true; MODEL_LOAD.tok++; const tok=MODEL_LOAD.tok;
      try{ out.side.R=await _studentPickPlaceRed('R',1,{}); }
      catch(e){ out.side.R={ok:false,placed:0,err:String((e&&e.message)||e)}; }
      finally { if(MODEL_LOAD.tok===tok) MODEL_LOAD.on=false; }
    }
    const _pl=(o)=>o?Number((o.placed!=null?o.placed:((o.results&&o.results.length)||0))||0):0;
    out.placed=_pl(out.side.L)+_pl(out.side.R);
    out.ok=out.placed>=1;
    out.elapsed_s=+((Date.now()-t0)/1000).toFixed(1);
    out.models={left:'smolvla_scene_head_vit_left', right:'intact_scene_vit_r'};
    /* 模型摆盘结束把双臂回初始姿态: 教师工艺接续时从 tray 低位姿态直接规划会撞立柱 */
    try{ ['R','L'].forEach(k=>window.__S&&window.__S.resetArm&&window.__S.resetArm(k)); }catch(e){}
    window.__MODEL_PIECE_LAST=out;
    try{ statEl.textContent='模型单拍完成 · '+kind+' · L '+(out.side.L&&out.side.L.placed||0)+' / R '+(out.side.R&&out.side.R.placed||0)+' · '+out.elapsed_s+'s'; }catch(e){}
    return out;
  }
  window.__runModelAltPiece=runModelAltPiece;
  async function runStudentFullCycle(opts){
    opts=opts||{};
    if(STUDENT_FULL.busy) throw new Error('student full cycle busy');
    if(typeof _sceneBusy==='function' && _sceneBusy()) throw new Error('scene busy: 动作进行中');
    STUDENT_FULL.busy=true;
    const lim=Math.max(1, Math.min(2, +(opts.limit||1)));
    const t0=Date.now();
    const out={ok:false, ts:Date.now(), limit:lim, stages:{}, summary:{}};
    const _recErr=(name,e)=>String((e&&e.message)||e);
    try{
      try{ resetScene(); }catch(e){}
      await _slp2(450);
      let planOk=false;
      try{
        if(!(PLAN_RUN && PLAN_RUN_IK)){
          statEl.textContent='🧑‍🎓 学生完整闭环：① 视觉引导生成冻结计划…';
          PLAN_RUN=null; PLAN_RUN_IK=null; runVision();
          planOk=await _studentWaitPlan(60000);
        } else planOk=true;
      }catch(e){ planOk=false; }
      out.plan_ok=planOk;
      // 阶段 1: ② 上料 (红环直入) —— 左 SmolVLA / 右 INTACT 各自闭环
      statEl.textContent='🧑‍🎓 学生完整闭环 1/2：② 上料（左 SmolVLA / 右 INTACT）…';
      let redL=null, redR=null;
      try{ redL=await runModelLoad({side:'L', limit:lim}); }
      catch(e){ out.stages.red_L={ok:false, err:_recErr('redL',e)};
        await _slp2(900);
        try{ redL=await runModelLoad({side:'L', limit:lim}); }catch(e2){ out.stages.red_L={ok:false, err:_recErr('redL',e2)}; }
      }
      try{
        MODEL_LOAD.on=true; MODEL_LOAD.tok++; const rtok=MODEL_LOAD.tok;
        redR=await _studentPickPlaceRed('R', lim, opts);
        if(MODEL_LOAD.tok===rtok) MODEL_LOAD.on=false;
      }catch(e){ redR={ok:false, side:'R', err:_recErr('redR',e)}; }
      if(redR){
        const pl=(redR.placed||0);
        out.stages.red_R={ok:!!(redR.ok && pl>=1), placed:pl, attempted:lim,
          endpoint_err_mm:(redR.endpoint_err_mm!=null?+Number(redR.endpoint_err_mm).toFixed(1):null),
          steps:redR.steps||0, model:'intact_scene_vit_r(在环+IK闭环)', details:redR.details||undefined};
        if(redR.err) out.stages.red_R.err=redR.err;
        if(redR.reason) out.stages.red_R.reason=redR.reason;
      }
      if(redL){
        const r=(redL.results||[])[0]||{};
        const e=(r.place_dist_mm!=null)?+r.place_dist_mm:null;
        out.stages.red_L={ok:!!(redL.placed>=1 && e!=null && e<=15.0), placed:redL.placed||0,
          attempted:lim, endpoint_err_mm:e, steps:redL.steps||0, model:'smolvla_scene_head_vit_left'};
      }
      // 阶段 2: ⑦ 上料翻面 (绿环翻转) —— 左 SmolVLA / 右 INTACT 闭环
      statEl.textContent='🧑‍🎓 学生完整闭环 2/2：⑦ 上料翻面（左 SmolVLA / 右 INTACT）…';
      MODEL_LOAD.on=true; MODEL_LOAD.tok++; const ftok=MODEL_LOAD.tok;
      MODEL_LOAD.steps=0; MODEL_LOAD.last=null;
      let flipL=null, flipR=null;
      try{ flipL=await _studentFlipSide('L', lim, opts); }catch(e){ flipL={ok:false, side:'L', err:_recErr('flipL',e)}; }
      try{ flipR=await _studentFlipSide('R', lim, opts); }catch(e){ flipR={ok:false, side:'R', err:_recErr('flipR',e)}; }
      if(MODEL_LOAD.tok===ftok) MODEL_LOAD.on=false;
      out.stages.flip_L=flipL; out.stages.flip_R=flipR;
      // 验收: 任务成功率 / 终点误差
      const keys=['red_L','red_R','flip_L','flip_R'];
      let succ=0, att=0, errs=[], placed=0;
      keys.forEach(k=>{
        const st=out.stages[k]||{};
        att += (st.attempted!=null?st.attempted:1);
        const pl=st.placed||0; placed+=pl; if(st.ok) succ+=(st.attempted!=null?st.attempted:1);
        if(st.endpoint_err_mm!=null && isFinite(+st.endpoint_err_mm)) errs.push(+st.endpoint_err_mm);
        if(st.details) st.details.forEach(d=>{ if(d.endpoint_err_mm!=null) errs.push(+d.endpoint_err_mm); });
      });
      out.summary={success_rate: att>0?+(succ/att).toFixed(3):0, successes:succ, attempts:att, placed:placed,
        endpoint_err_avg_mm: errs.length?+(errs.reduce((a,b)=>a+b,0)/errs.length).toFixed(2):null,
        endpoint_err_max_mm: errs.length?+Math.max.apply(null,errs).toFixed(2):null};
      out.ok=(succ>0 && succ===att);
      out.elapsed_s=+( (Date.now()-t0)/1000 ).toFixed(1);
    }finally{
      try{ if(MODEL_LOAD.on){ MODEL_LOAD.on=false; MODEL_LOAD.tok++; } }catch(e){}
      STUDENT_FULL.busy=false;
      out.ts_end=Date.now();
      STUDENT_FULL.results.push(out);
      if(STUDENT_FULL.results.length>20) STUDENT_FULL.results.shift();
      try{ localStorage.setItem('zmax_student_full_cycle_v1', JSON.stringify(STUDENT_FULL.results.slice(-10))); }catch(e){}
      try{ if(typeof draw==='function') draw(); }catch(e){}
    }
    return out;
  }
  window.__STUDENT_FULL_CYCLE=runStudentFullCycle;
  async function _execSceneCmd(c){
    const kind=String(c.kind||'').toLowerCase();
    const side=(String(c.side||'R').toUpperCase()==='L')?'L':'R';
    if(kind==='smolvla'){
      if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
      return await smolvlaDrive(side,{steps:c.steps, dur_ms:c.dur_ms});
    }
    if(kind==='model_load'){
      return await runModelLoad({side:side, limit:c.limit, dur_ms:c.dur_ms});
    }
    if(kind==='joint' || kind==='q'){
      if(REDLOAD.on || FLIPLOAD.on || (PLAY&&PLAY.on)) throw new Error('scene busy: 工艺动作进行中');
      let q=(Array.isArray(c.q)?c.q:[]).map(v=>+v);
      if(q.length!==6 || q.some(v=>!isFinite(v))) throw new Error('joint q[6] invalid');
      if(c.deg) q=q.map(v=>v*Math.PI/180);
      await _driveQ(side, q, c.dur_ms==null?120:+c.dur_ms);
      return {ok:true, kind:'joint', side, q:ARMS[side].q.slice(), tcp:ARMS[side].tcp, deg:true};
    }
    if(kind==='tcp'){
      if(REDLOAD.on || FLIPLOAD.on || (PLAY&&PLAY.on)) throw new Error('scene busy: 工艺动作进行中');
      const arm=ARMS[side]; const xyz=(c.xyz||[]).map(Number);
      if(xyz.length!==3 || xyz.some(v=>!isFinite(v))) throw new Error('tcp xyz[3] invalid');
      const rel=[xyz[0]-arm.base[0], xyz[1]-arm.base[1], xyz[2]-arm.base[2]];
      let q=ikSolve(arm.q.slice(), rel, 80, 2.0);
      let t=tcpOf(q, arm.base), err=Math.hypot(t[0]-xyz[0],t[1]-xyz[1],t[2]-xyz[2]);
      for(let r=0;r<3 && err>2.0;r++){ q=ikSolve(q, rel, 120, 1.5); t=tcpOf(q,arm.base);
        err=Math.hypot(t[0]-xyz[0],t[1]-xyz[1],t[2]-xyz[2]); }
      if(err>6.0) throw new Error('tcp 不可达: IK 残差 '+err.toFixed(1)+'mm');
      await _driveQ(side, q, c.dur_ms==null?200:+c.dur_ms);
      return {ok:true, kind:'tcp', side, q:q.slice(), tcp:t, err_mm:+err.toFixed(2)};
    }
    if(kind==='nav'){
      const act=String(c.action||'status').toLowerCase();
      if(act==='status'){
        return {ok:true, kind:'nav', action:'status', state:navState(), stat:String(statEl.textContent||'')};
      }
      if(_sceneBusy()) throw new Error('scene busy: 工艺/驱动动作进行中');
      NAV_BUSY=true;
      try{
        if(act==='move'){
          const route=await _navMove(c.cart, c.target, {speed:c.speed});
          const st=String(statEl.textContent||'');
          return {ok:true, kind:'nav', action:'move', route:route, state:navState(), stat:st};
        }
        if(act==='swap'){
          await _navSwap();
          return {ok:true, kind:'nav', action:'swap', state:navState(), stat:String(statEl.textContent||'')};
        }
        if(act==='load_blue' || act==='load'){
          await _navLoadBlue();
          return {ok:true, kind:'nav', action:'load_blue', state:navState(), stat:String(statEl.textContent||'')};
        }
        if(act==='unload_red' || act==='unload'){
          await _navUnloadRed();
          return {ok:true, kind:'nav', action:'unload_red', state:navState(), stat:String(statEl.textContent||'')};
        }
        throw new Error('unknown nav action: '+act);
      } finally { NAV_BUSY=false; }
    }
    if(kind==='action'){
      const action=String(c.action||'').toLowerCase();
      function _zmaxRtSnap(){
        let occ=null, sp=(typeof D!=='undefined'&&D&&D.tray&&D.tray.spec)||{}, ring=null, tools=null, empty=[], busy=false, rdet=null;
        try{ occ=trayOccupancy(); }catch(e){}
        const o=(occ&&(occ.R||occ.L))||{};
        const total=(sp&&sp.nX&&sp.nY)?(Number(sp.nX)*Number(sp.nY)):30;
        try{ ring=trayActiveRing(); }catch(e){}
        try{ rdet=_trayRingDetail(); }catch(e){}
        try{ tools=window.__TOOLCHANGER?window.__TOOLCHANGER.state():null; }catch(e){}
        try{ const gp=graySwapPlan(); empty=(gp&&gp.empty)||[]; }catch(e){}
        try{ busy=!!_sceneBusy(); }catch(e){}
        const b=Number((o&&o.busy)||0);
        return {tray_busy:b, tray_free:Number((o&&o.free)||0), tray_total:total,
                tray_full:!!(total>0 && b>=total), tray_ring:ring,
                tray_ring_counts:(rdet&&rdet.counts)||{},
                tray_ring_off:((rdet&&rdet.slots)||[]).filter(function(x){return x&&x.ring!==ring;}).slice(0,8),
                mixed_eject:(window.__MIXED_EJECT||null),
                empty_pans:empty.length,
                empty_pan_ids:empty.map(function(x){return (x&&x.id)||x;}).slice(0,8),
                tools:tools, busy:busy,
                state:(window.__STATE_GET?window.__STATE_GET():null),
                teacher_status:(window.__TEACHER_STATUS||null),
                stat:String(statEl.textContent||'')};
      }
      if(action==='stop'){
        REDLOAD.tok++; REDLOAD.on=false; FLIPLOAD.tok++; FLIPLOAD.on=false;
        if(PLAY) PLAY.on=false;
        try{ window.__SMOLVLA_STOP && window.__SMOLVLA_STOP(); }catch(e){}
        try{ window.__INTACT_STOP && window.__INTACT_STOP(); }catch(e){}
        try{ window.__MODEL_LOAD_STOP && window.__MODEL_LOAD_STOP(); }catch(e){}
        try{ window.__INTACT_LOAD_STOP && window.__INTACT_LOAD_STOP(); }catch(e){}
        try{ _flipAbort(); }catch(e){}
        statEl.textContent='已停止 (VEH.5.271 指令)';
        return {ok:true, action:'stop', stat:statEl.textContent};
      }
      if(action==='reset'){
        REDLOAD.tok++; REDLOAD.on=false; FLIPLOAD.tok++; FLIPLOAD.on=false; if(PLAY) PLAY.on=false;
        try{ window.__SMOLVLA_STOP && window.__SMOLVLA_STOP(); }catch(e){}
        try{ window.__INTACT_STOP && window.__INTACT_STOP(); }catch(e){}
        try{ window.__MODEL_LOAD_STOP && window.__MODEL_LOAD_STOP(); }catch(e){}
        try{ window.__INTACT_LOAD_STOP && window.__INTACT_LOAD_STOP(); }catch(e){}
        try{ _flipAbort(); }catch(e){}
        try{ if(typeof resetScene==='function') await resetScene(); else { await _smoothArmsHome(null); } }catch(e){}
        try{ draw(true); }catch(e){}
        return {ok:true, action:'reset', stat:statEl.textContent};
      }
      if(action==='vision'){
        if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
        PLAN_RUN=null; PLAN_RUN_IK=null; ROUNDTASK=null; ROUNDIKS=null;
        if(c.no_plan){
          /* 规则模式正常运行: 只跑环前/环后两路 YOLO 检测+槽位映射, 不等待 plan/IK
             (tray/方盘/翻转电机位置固定已知, 摆盘走固定轨迹); 断点会在 run_frames 命中 */
          try{
            const yj=await visionYoloScan();
            const VR=VISION_RESULT||{}, st=VR.stats||{};
            const nmod=(VR.src&&VR.src.R?VR.src.R.length:0)+(VR.src&&VR.src.L?VR.src.L.length:0);
            const msg='YOLO 视觉完成 · '+nmod+' 件 · '+Math.round(st.ms||0)+' ms';
            try{ statEl.textContent=msg; }catch(e){}
            try{ draw(true); }catch(e){}
            return {ok:true, action:'vision', yolo:true, no_plan:true, frozen:false,
                    n_mod:nmod, stats:st, frames:st.frames||null,
                    weights:st.weights||null, stat:msg};
          }catch(e){
            const em='YOLO 视觉失败: '+String((e&&e.message)||e);
            try{ statEl.textContent=em; }catch(_e){}
            return {ok:false, action:'vision', yolo:true, no_plan:true, frozen:false,
                    err:em, stat:em};
          }
        }
        runVision();
        const t0=performance.now(); let st='';
        while(performance.now()-t0 < 40000){
          await _slp(120); st=String(statEl.textContent||'');
          if(PLAN_RUN) break;
          if(st.indexOf('失败')>=0 || st.indexOf('不可用')>=0 || st.indexOf('方盘已空')>=0) break;
        }
        const ok=!!PLAN_RUN;
        const r=ROUNDTASK&&ROUNDTASK.round||{};
        return {ok, action:'vision', frozen:ok,
                n_mod:(r.n_mod!=null?r.n_mod:null), steps:r.steps_per_side||null,
                stat:String(statEl.textContent||''), err: ok?undefined:String(statEl.textContent||'视觉引导未生成计划')};
      }
      if(action==='load_model'){
        if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
        return await runModelLoad({side:side, limit:c.limit, dur_ms:c.dur_ms});
      }
      if(action==='load_intact'){
        if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
        const sreq=(c.side?String(c.side).toUpperCase():'');
        if(sreq==='L') return await runModelLoad({side:'L', limit:c.limit, dur_ms:c.dur_ms});
        /* 右手 INTACT (真图 ViT 原生动作头, 单步闭环) */
        const rres=await runIntactLoad({side:'R', limit:c.limit, dur_ms:c.dur_ms,
          max_chunks:c.max_chunks, auto_select:false});
        if(!rres || !rres.ok) return Object.assign({}, rres||{ok:false, reason:'INTACT 右臂摆盘失败'},
          {kind:'dual_load', dual:true, right:rres||null, left:null, side:'R+L'});
        /* 左手 SmolVLA (真实图 VLM/ViT action head) */
        const lres=await runModelLoad({side:'L', limit:c.limit, dur_ms:c.dur_ms});
        return {ok:!!lres.ok, kind:'dual_load', action:'load_intact', dual:true,
          side:'R+L', placed:((rres.placed||0)+(lres.placed||0)),
          right:{placed:rres.placed, results:rres.results, model:rres.model||'intact_scene_vit_r'},
          left:{placed:lres.placed, results:lres.results, model:lres.model},
          results:{R:rres.results||[], L:lres.results||[]}};
      }
      if(action==='load_red' || action==='load_green'){
        if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
        window.__LAST_LOAD_ERR=null;
        const opt={}; if(c.limit!=null) opt.limit=Math.max(0,+c.limit|0);
        if(action==='load_red') await runRedLoad(opt); else await runFlipLoad(opt);
        const st=String(statEl.textContent||'');
        const done=(action==='load_red'?REDLOAD.done:FLIPLOAD.done)||{R:0,L:0};
        const total=(action==='load_red'?REDLOAD.total:FLIPLOAD.total)||{R:0,L:0};
        const ok=st.indexOf('✓')===0 && !window.__LAST_LOAD_ERR;
        return {ok, action, done, total, limit:(opt.limit!=null?opt.limit:null), stat:st,
                err: ok?undefined:(window.__LAST_LOAD_ERR||st)};
      }
      if(action==='flip' || action==='flip_motor' || action==='set_flip'){
        const d=Math.max(0, Math.min(180, +(c.theta!=null?c.theta:(c.deg!=null?c.deg:90))));
        if(typeof setFlipTheta!=='function') throw new Error('setFlipTheta unavailable');
        setFlipTheta(d);
        const us=(window.__DBG&&window.__DBG.FLIP_UNITS)||[];
        return {ok:true, action:'flip', theta:d, units:us.map(u=>({id:u.id, theta:u.theta})),
                stat:String(statEl.textContent||'')};
      }
      if(action==='handover' || action==='swap_pan' || action==='change_pan'){
        if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
        const r=await runHandover({ring:(c.ring||c.kind||c.piece_kind||'')});
        const ok=!!(r && r.ok);
        return {ok, action:'handover', skipped:!!(r&&r.skipped), detail:r||null,
                stat:String(statEl.textContent||''),
                err: ok?undefined:((r&&r.err)||'handover failed')};
      }
      if(action==='toolchange' || action==='change_tool' || action==='tool_change'){
        if(TOOLCHANGER.busy) throw new Error('toolchanger busy');
        const sides=Array.isArray(c.sides)?c.sides.map(s=>String(s).toUpperCase()):undefined;
        let tgt=c.target_type||c.target||undefined;
        if(tgt==='S') tgt='single'; else if(tgt==='Q') tgt='ee4'; else if(tgt==='T') tgt='thin';
        const r=await toolChange(sides, tgt);
        if(r==='busy') throw new Error('toolchanger busy');
        return {ok:true, action:'toolchange', state:(window.__TOOLCHANGER?window.__TOOLCHANGER.state():null),
                result:r, stat:String(statEl.textContent||'')};
      }
      if(action==='scene_state' || action==='runtime_state'){
        return Object.assign({ok:true, action:'scene_state'}, _zmaxRtSnap());
      }
      if(action==='alt_piece' || action==='alt'){
        if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
        const kind=String(c.piece_kind||c.kind||c.ring||'red').toLowerCase();
        if(['red','green','yellow'].indexOf(kind)<0) throw new Error('alt_piece kind must be red|green|yellow');
        window.__LAST_LOAD_ERR=null;
        window.__SS_ALT_PIECE=true;
        let ok=false;
        try{ ok=await runAltPiece(kind); } finally { window.__SS_ALT_PIECE=false; }
        return Object.assign({ok:!!ok, action:'alt_piece', kind:kind,
          vision:(window.__LAST_ALT_VISION||null),
          plan_srv:(window.__LAST_ALT_PLAN||null),
          err:(ok?undefined:(window.__LAST_LOAD_ERR||String(statEl.textContent||'无可取件')))}, _zmaxRtSnap());
      }
      if(action==='model_piece'){
        if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
        const kind=String(c.piece_kind||c.kind||c.ring||'red').toLowerCase();
        if(['red','green'].indexOf(kind)<0) throw new Error('model_piece kind must be red|green');
        try{ await ensureSourcePans(kind); }catch(e){ console.warn('[model] ensureSourcePans', e); }
        const mr=await runModelAltPiece(kind);
        return Object.assign({ok:!!(mr&&mr.ok), action:'model_piece', kind:kind,
          placed:(mr&&mr.placed)||0, model_result:mr,
          err:(mr&&mr.ok?undefined:((mr&&mr.err)||'model_piece placed 0'))}, _zmaxRtSnap());
      }
      if(action==='tray_swap'){
        if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
        if(typeof window.__runTraySwap!=='function') throw new Error('runTraySwap unavailable');
        const ok=await window.__runTraySwap();
        return Object.assign({ok:!!ok, action:'tray_swap',
          err:(ok?undefined:String(statEl.textContent||'tray swap failed'))}, _zmaxRtSnap());
      }
      if(action==='prepare_yellow'){
        if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
        if(typeof window.__PREP_YELLOW!=='function') throw new Error('prepareYellowPans unavailable');
        const ok=await window.__PREP_YELLOW();
        return Object.assign({ok:!!ok, action:'prepare_yellow',
          err:(ok?undefined:String(statEl.textContent||'prepare yellow failed'))}, _zmaxRtSnap());
      }
      if(action==='record_start'){
        if(!window.__TEACHER_REC) throw new Error('teacher recorder unavailable');
        window.__TEACHER_REC.start();
        return {ok:true, action:'record_start', rec:(window.__TEACHER_REC.state?window.__TEACHER_REC.state():null)};
      }
      if(action==='record_stop'){
        if(!window.__TEACHER_REC) throw new Error('teacher recorder unavailable');
        await window.__TEACHER_REC.stop();
        return {ok:true, action:'record_stop', rec:(window.__TEACHER_REC.state?window.__TEACHER_REC.state():null),
                stat:String(statEl.textContent||'')};
      }
      if(action==='student_cycle'){
        if(_sceneBusy()) throw new Error('scene busy: 动作进行中');
        if(typeof window.__STUDENT_FULL_CYCLE!=='function') throw new Error('student full cycle unavailable');
        const cyc=await window.__STUDENT_FULL_CYCLE({limit:Number(c.limit||1)});
        return Object.assign({ok:!!(cyc&&cyc.summary), action:'student_cycle', cycle:cyc}, _zmaxRtSnap());
      }
      if(action==='teacher' || action==='teacher_start' || action==='teacher_stop'){
        const b=document.getElementById('bTeacher'); if(!b) throw new Error('bTeacher unavailable');
        const active=String(b.textContent||'').indexOf('停止')>=0;
        const wantStop=(action==='teacher_stop')||(action==='teacher'&&String(c.op||'').toLowerCase()==='stop');
        if(wantStop){ if(active){ const bs=document.getElementById('bStudent'); if(bs) bs.click(); else b.click(); } }
        else if(!active) b.click();
        await _slp(120);
        return Object.assign({ok:true, action:wantStop?'teacher_stop':'teacher_start',
          teacher_active:(String(b.textContent||'').indexOf('停止')>=0)}, _zmaxRtSnap());
      }
      if(action==='student' || action==='student_start' || action==='student_stop'){
        const b=document.getElementById('bStudent'); if(!b) throw new Error('bStudent unavailable');
        const active=String(b.textContent||'').indexOf('停止')>=0;
        const wantStop=(action==='student_stop')||(action==='student'&&String(c.op||'').toLowerCase()==='stop');
        if((wantStop&&active)||(!wantStop&&!active)) b.click();
        await _slp(120);
        return Object.assign({ok:true, action:wantStop?'student_stop':'student_start',
          student_active:(String(b.textContent||'').indexOf('停止')>=0)}, _zmaxRtSnap());
      }
      throw new Error('unknown action: '+action);
    }
    throw new Error('unknown cmd kind: '+kind);
  }
  async function _pollCmd(){
    if(LAST.busy) return;   /* 取命令的 fetch 本身有 2.5s 超时, 不会永久堵住; 执行长指令期间本来就不轮询 */
    LAST.busy=true; LAST.busyAt=Date.now(); window.__POLLB=1;
    try{
      let _ac=null, _tm=null;
      try{
        if(typeof AbortController!=='undefined'){
          _ac=new AbortController(); _tm=setTimeout(function(){ try{_ac.abort();}catch(e){} }, 2500);
        }
        const r0=await fetch('/space/tray/scene/cmd.json?since='+LAST.id+'&client='+encodeURIComponent(CLIENT)+'&role='+encodeURIComponent(ROLE||''),{cache:'no-store',signal:(_ac?_ac.signal:undefined)});
        if(!r0.ok) return;
        var r=r0;
      }catch(e){ return; }
      finally{ if(_tm) clearTimeout(_tm); }
      if(!r.ok) return;
      const j=await r.json(), c=j&&j.cmd;
      // 服务重启后指令序号从 1 重排: 页面缓存的 since 比服务端 seq 大 ⇒ 清 since 重新收
      if(j && typeof j.seq==='number' && j.seq < LAST.id){ LAST.id=0; window.__SCENE_CMD_LAST=0; return; }
      if(!c || !c.id || c.id<=LAST.id) return;
      LAST.id=c.id; window.__SCENE_CMD_LAST=LAST.id;
      await _post('/space/tray/scene/cmd_ack',{id:c.id,status:'running'});
      let out={ok:false,err:'no result'};
      try{ out=await _execSceneCmd(c); }
      catch(e){ out={ok:false,err:String((e&&e.message)||e)}; }
      LAST.lastRes={id:c.id, at:Date.now(), cmd:c, out}; LAST.lastAt=Date.now();
      window.__SCENE_CMD_LAST_RES=LAST.lastRes;
      await _post('/space/tray/scene/cmd_ack',{id:c.id,status:out.ok?'done':'error',ok:!!out.ok,result:out,err:out.ok?null:(out.err||'failed')});
    }catch(e){ /* 服务重启中: 下个周期重试 */ }
    finally{ LAST.busy=false; window.__POLLB=0; window.__POLL_AT=Date.now(); window.__POLLID=LAST.id; }
  }
  setInterval(_pollCmd, 80);
  let _postBusy=false, _lastStateAt=0;
  async function _pushState(){
    if(_postBusy) return; _postBusy=true; window.__POSTB=1;
    try{
      const q=function(k){ const a=ARMS[k]; if(!a) return null; const p6=tcpPose6d(a.q,a.base);
        return {q:a.q.map(v=>+v.toFixed(5)), q_deg:a.q.map(v=>+(v*180/Math.PI).toFixed(2)),
          tcp:a.tcp?a.tcp.map(v=>+v.toFixed(2)):null, mouth:Math.abs(a.mouth||0),
          rpy_deg:p6.rpy_deg, quat_wxyz:p6.quat_wxyz, tool_axis:p6.tool_axis}; };
      const body={ts:Date.now(), client:CLIENT, role:ROLE, visible:(QS.get('hmi')==='1'?false:(IS_STATE_PAGE?true:(document.visibilityState!=='hidden'))), rt_version:5, hidden:!!document.hidden, keepalive:IS_STATE_PAGE,
        action:String(statEl.textContent||''), busy:_sceneBusy(),
        driving:{R:!!DRIVE_BUSY.R,L:!!DRIVE_BUSY.L}, R:q('R'), L:q('L'),
        active:{red:!!REDLOAD.on, flip:!!FLIPLOAD.on, play:!!(PLAY&&PLAY.on)},
        wp:(window.__WP_GET_CURRENT?window.__WP_GET_CURRENT():null),
        mv:(window.__MVS2||null),
        fly:(window.__FLY_W?{n:window.__FLY_W.n, ev:(window.__FLY_W.ev||[]).slice(-8)}:null),
        perf:(window.__FLY_W?{fps:window.__FLY_W.fps, rec:!!window.__FLY_W.recOn, recMs:window.__FLY_W.recMs, recN:window.__FLY_W.recN}:null),
        stat:(function(){ try{ return String(statEl.textContent||'').slice(0,160); }catch(e){ return ''; } })(),
        err:(function(){ try{ return _ERRLOG.slice(-4); }catch(e){ return []; } })(),
        lastCmd:LAST.lastRes?{id:LAST.lastRes.id, ok:!!(LAST.lastRes.out&&LAST.lastRes.out.ok), action:LAST.lastRes.out&&LAST.lastRes.out.action}:null};
      const _ps_t0=performance.now();
      let res={};
      try{ res=await _post('/space/tray/scene/arm_state', body, 2500); }
      catch(e){ window.__PUSHST={ok:false, ms:Math.round(performance.now()-_ps_t0), err:String((e&&e.message)||e).slice(0,60), at:Date.now()}; return; }
      window.__PUSHST={ok:!!(res&&res.ok), ms:Math.round(performance.now()-_ps_t0), at:Date.now(),
        ignored:(res&&res.ignored)?String(res.ignored).slice(0,40):null};
      window.__HMI_WATCH = !!(res && res.hmi_watching);
      _lastStateAt=Date.now();
      if(res && (res.role==='teacher' || res.role==='student') && res.role!==ROLE){
        ROLE=res.role; window.__SCENE_ROLE=ROLE;
      }
      _roleBadge();
      const passive = !!(res && res.ignored);
      window.__SCENE_PASSIVE = passive;
      window.__SCENE_PASSIVE_INFO = passive ? res : null;
      let pw = document.getElementById('scenePassiveWarn');
      if(passive){
        if(!pw){
          pw=document.createElement('div'); pw.id='scenePassiveWarn';
          pw.style.cssText='position:fixed;left:50%;top:8px;transform:translateX(-50%);z-index:99999;background:#b91c1c;color:#fff;padding:8px 14px;border-radius:8px;font:600 13px/1.4 sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.35);max-width:80vw;text-align:center';
          document.body.appendChild(pw);
        }
        pw.textContent='⚠ 本页是副场景页（同角色的另一个场景页是执行页）· 本页只读 · 教师页 = ?role=teacher，学生页 = ?role=student';
        pw.style.display='block';
      } else if(pw){ pw.style.display='none'; }
    }catch(e){}
    finally{ _postBusy=false; window.__POSTB=0; window.__POST_AT=Date.now(); }
  }
  setInterval(_pushState, 250);
  document.addEventListener('visibilitychange', ()=>{ try{ _pushState(); }catch(e){} try{ if(!document.hidden) draw(true); }catch(e){} });
  window.addEventListener('pagehide', ()=>{ try{
    const body={ts:Date.now(), client:CLIENT, role:ROLE, visible:false, rt_version:5};
    if(navigator.sendBeacon) navigator.sendBeacon('/space/tray/scene/arm_state', new Blob([JSON.stringify(body)],{type:'application/json'}));
  }catch(e){} });
  _pollCmd(); _pushState();
  /* ── HMI 同步: 执行页持续发布当前 3D 主画面 + 8 路相机帧 (HMI 父页跨浏览器镜像) ── */
  let _LIVE_BUSY=false, _LIVE_CV=null, _LIVE_N=0;
  function _liveCaptureMain(){
    try{
      if(!_WR){ try{ renderViewFrame('chest', 320, 180); }catch(e){} }
      if(!_WR) return null;
      const cv=renderer.domElement; if(!cv || !cv.width) return null;
      const W=880, H=Math.max(120, Math.round(W*cv.height/cv.width));
      if(_WR_SIZE[0]!==W || _WR_SIZE[1]!==H){ _WR.setSize(W,H,false); _WR_SIZE=[W,H]; }
      _WR.setClearColor(0x05080c,1);
      const hid=[]; try{ [VIS_MARKS,CORR,WP_GRP,YOLO_LAYER].forEach(g=>{ if(g){ hid.push([g,g.visible]); g.visible=false; } }); }catch(e){}
      const oldAsp=cam.aspect; cam.aspect=W/H; cam.updateProjectionMatrix();
      _WR.render(scene, cam);
      cam.aspect=oldAsp; cam.updateProjectionMatrix();
      hid.forEach(function(pair){ try{ pair[0].visible=pair[1]; }catch(e){} });
      return _WR.domElement.toDataURL('image/jpeg', 0.65);
    }catch(e){ return null; }
  }
  function _publishLiveFrames(force){
    if(_LIVE_BUSY) return;
    if(!force){
      if(QS.get('hmi')==='1') return;
      if(window.__SCENE_PASSIVE) return;
      if(!window.__HMI_WATCH) return;        /* HMI 没在看就不抓帧: 不再空转 9 路离屏渲染 */
      if(window.__VISION_RUNNING) return;    /* 视觉引导期间让出主线程, 避免拖慢 5 路 800x450 抓帧+YOLO */
      const role0=window.__SCENE_ROLE||'';
      if(role0!=='teacher' && role0!=='student') return;
    }
    const role=window.__SCENE_ROLE||'teacher';
    _LIVE_BUSY=true;
    setTimeout(async function(){
      try{
        const main=_liveCaptureMain();
        const cams={};
        ['chest','top','headL','headR','ringF','ringB','flipL','flipR'].forEach(function(k){
          try{ const u=renderViewFrame(k,240,135); if(u) cams[k]=u; }catch(e){}
        });
        _LIVE_N++;
        await _post('/space/tray/scene/live_frames',{ts:Date.now(), client:CLIENT, role:role,
          path:location.pathname, src:location.search, main:main, cams:cams, n:_LIVE_N});
      }catch(e){}
      finally{ _LIVE_BUSY=false; }
    }, 0);
  }
  setInterval(function(){ _publishLiveFrames(false); }, 450);
  setTimeout(function(){ _publishLiveFrames(false); }, 900);
  window.__SCENE_LIVE={publish:function(force){ _publishLiveFrames(!!force); return {passive:!!window.__SCENE_PASSIVE, role:window.__SCENE_ROLE}; },
                       capture:function(){ return _liveCaptureMain(); }};
  window.__SCENE_CMD={get lastId(){return LAST.id;}, get result(){return LAST.lastRes;},
    poll:()=>_pollCmd(), pushState:()=>_pushState(),
    drive:(side,q,dur)=>_driveQ(side,q,dur), exec:(c)=>_execSceneCmd(c)};
})();
/* ─────────── 🎯 轨迹航点 3D 渲染 UI ───────────
   数据: /space/plan/task_plan → sides[].steps[].wps (每个 wps 含 xyz/rpy_deg/quat_wxyz/tool_axis/grip)
   显示: 当前步 6 个航点(同点合并标记 + 序号标签) + 顺序连线/箭头; 可选全部步淡显。
   交互: 旧动作序列行点击 → 自动同步当前步; 面板可切步/点行高亮/复制当前步。
   ───────────────────────────────────────────── */
(() => {
  const WP_COL={approach:'#38bdf8',pick:'#10b981',lift:'#84cc16',over:'#f59e0b',place:'#fb7185',retreat:'#94a3b8'};
  const WP_HEX={approach:0x38bdf8,pick:0x10b981,lift:0x84cc16,over:0xf59e0b,place:0xfb7185,retreat:0x94a3b8};
  const wEsc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const wNum=v=>Number(v).toFixed(2).replace(/\.00$/,'').replace(/(\.\d)0$/,'$1');
  const panel=document.getElementById('wpp'), btn=document.getElementById('bWps');
  const sel=document.getElementById('wpSel'), listEl=document.getElementById('wpList');
  const tagEl=document.getElementById('wpStepTag'), titleEl=document.getElementById('wpTitle');
  const nowEl=document.getElementById('wpNow');
  const hintEl=document.getElementById('wpHint');
  const chkAll=document.getElementById('wpAll');
  const state={plan:null,entries:[],cur:-1,active:0,on:false,show:true,labels:true,all:false,sel:null,
    mode:'plan',pauseOn:false,paused:false,live:{side:'R',bySide:{R:[],L:[]},active:0,t:0,tag:'',seqMode:false,preloaded:{R:false,L:false}}};
  if(!panel||!btn||!sel||!listEl) return;
  btn.classList.toggle('on', state.show);
  try{ TRACE_GRP.visible=!!state.show; }catch(e){}
  function wpClearGrp(){
    while(WP_GRP.children.length){
      const o=WP_GRP.children.pop();
      if(o.geometry) o.geometry.dispose();
      if(o.material){ const ms=Array.isArray(o.material)?o.material:[o.material];
        ms.forEach(m=>{ if(m.map) m.map.dispose(); m.dispose(); }); }
    }
  }
  function wpBadgeSprite(text,color,secondColor){
    const W=120,H=120,c=document.createElement('canvas'); c.width=W; c.height=H;
    const g=c.getContext('2d'); g.clearRect(0,0,W,H);
    const css=n=>'#'+Number(n).toString(16).padStart(6,'0');
    g.beginPath(); g.arc(W/2,H/2,50,0,Math.PI*2); g.fillStyle=css(color); g.fill();
    g.lineWidth=8; g.strokeStyle=secondColor!=null?css(secondColor):'rgba(255,255,255,.95)'; g.stroke();
    g.fillStyle='#fff'; g.font='bold 44px system-ui,"Noto Sans CJK SC",sans-serif';
    g.textAlign='center'; g.textBaseline='middle'; g.fillText(String(text),W/2,H/2+2);
    const tex=new THREE.CanvasTexture(c); tex.anisotropy=4;
    const sp=new THREE.Sprite(new THREE.SpriteMaterial({map:tex,transparent:true,depthTest:false,depthWrite:false,sizeAttenuation:false}));
    sp.scale.set(0.044,0.044,1); sp.renderOrder=1012; sp.userData={noFit:true};
    return sp;
  }
  function wpSphere(p,color,r,opacity,order){
    const m=new THREE.Mesh(new THREE.SphereGeometry(r,18,12),
      new THREE.MeshBasicMaterial({color:color,transparent:true,opacity:opacity,depthTest:false,depthWrite:false}));
    m.position.copy(p); m.renderOrder=order; m.userData={noFit:true}; return m;
  }
  function wpTube(a,b,color){
    const d=new THREE.Vector3().subVectors(b,a), len=d.length();
    if(len<0.5) return;
    const mid=new THREE.Vector3().addVectors(a,b).multiplyScalar(0.5);
    const q=new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),d.clone().normalize());
    const cyl=new THREE.Mesh(new THREE.CylinderGeometry(3.2,3.2,len,8),
      new THREE.MeshBasicMaterial({color:color,transparent:true,opacity:.95,depthTest:false,depthWrite:false}));
    cyl.position.copy(mid); cyl.quaternion.copy(q); cyl.renderOrder=1000; cyl.userData={noFit:true};
    WP_GRP.add(cyl);
    const cone=new THREE.Mesh(new THREE.ConeGeometry(10,22,10),
      new THREE.MeshBasicMaterial({color:color,transparent:true,opacity:.98,depthTest:false,depthWrite:false}));
    cone.position.copy(a).lerp(b,0.58); cone.quaternion.copy(q); cone.renderOrder=1001; cone.userData={noFit:true};
    WP_GRP.add(cone);
  }
  function wpTagHex(tag){
    const s=String(tag||'').toLowerCase();
    if(s.indexOf('pick')>=0) return 0x22c55e;
    if(s.indexOf('place')>=0) return 0xec4899;
    if(s.indexOf('lift')>=0||s.indexOf('retract')>=0||s.indexOf('park')>=0) return 0x14b8a6;
    if(s.indexOf('over')>=0||s.indexOf('toclamp')>=0) return 0xf59e0b;
    if(s.indexOf('retreat')>=0) return 0x94a3b8;
    return 0x0b7f8b;
  }
  function wpCurView(){
    if(state.mode==='live'){
      const lp=state.live.bySide[state.live.side]||[];
      if(lp.length){
        const wps=lp.map((p,i)=>({n:p.n||p.tag||('move'+(i+1)), tag:p.tag||p.n||null, xyz:p.xyz, rpy_deg:p.rpy_deg||null,
          quat_wxyz:p.quat_wxyz||null, tool_axis:p.tool_axis||null, yaw_deg:p.yaw_deg!=null?p.yaw_deg:null,
          grip:p.grip!=null?p.grip:null, live:true}));
        return {live:true, side:state.live.side, wps:wps,
          active:Math.max(0,Math.min(wps.length-1, state.live.active|0))};
      }
    }
    const e=state.entries[state.cur];
    if(!e) return null;
    return {live:false, side:e.side, e:e, st:e.st, wps:e.st.wps||[],
      active:Math.max(0,Math.min((e.st.wps||[]).length-1, state.active|0))};
  }
  function wpRender(){
    wpClearGrp();
    const v=wpCurView();
    try{ TRACE_GRP.visible=!!state.show; }catch(e){}
    WP_GRP.visible = !!(state.show && v);
    if(!v){ return; }
    const wps=v.wps;
    /* 同坐标航点合并成一个标记 (如 approach/lift、over/retreat 坐标完全相同) */
    const groups=[], byKey={};
    const seqMode=!!(v.live && state.live.seqMode);
    wps.forEach((w,i)=>{
      const k=seqMode?('i'+i):((w.xyz||[]).map(v=>Number(v).toFixed(1)).join('|'));
      if(!byKey[k]){ byKey[k]={xyz:w.xyz,items:[]}; groups.push(byKey[k]); }
      byKey[k].items.push({w,i});
    });
    const cx=groups.reduce((s,g)=>s+g.xyz[0],0)/Math.max(1,groups.length);
    const cy=groups.reduce((s,g)=>s+g.xyz[1],0)/Math.max(1,groups.length);
    groups.forEach((gr,gi)=>{
      const p=new THREE.Vector3(gr.xyz[0],gr.xyz[1],gr.xyz[2]);
      const cols=gr.items.map(it=>v.live?wpTagHex(it.w.n):(WP_HEX[it.w.n]||0x64748b));
      const hasSel=!v.live && state.sel!=null && gr.items.some(it=>it.i===state.sel);
      const isActive=gr.items.some(it=>it.i===v.active);
      if(gr.items.length===1){
        WP_GRP.add(wpSphere(p,cols[0],13,.97,1006));
        WP_GRP.add(wpSphere(p,cols[0],20,.18,1004));
        WP_GRP.add(wpSphere(p,0xffffff,4.2,.95,1008));
      } else {
        WP_GRP.add(wpSphere(p,cols[0],12,.97,1006));
        WP_GRP.add(wpSphere(p,cols[0],20,.16,1004));
        const ring=new THREE.Mesh(new THREE.TorusGeometry(20,2.8,8,28),
          new THREE.MeshBasicMaterial({color:cols[1],transparent:true,opacity:.98,depthTest:false,depthWrite:false}));
        ring.position.copy(p); ring.rotation.x=Math.PI/2; ring.renderOrder=1007; ring.userData={noFit:true};
        WP_GRP.add(ring);
        WP_GRP.add(wpSphere(p,0xffffff,4.2,.95,1008));
      }
      if(hasSel){ WP_GRP.add(wpSphere(p,0xffffff,27,.16,1003)); }
      if(isActive){
        const ar=new THREE.Mesh(new THREE.TorusGeometry(29,3.0,10,36),
          new THREE.MeshBasicMaterial({color:0xffffff,transparent:true,opacity:.98,depthTest:false,depthWrite:false}));
        ar.position.copy(p); ar.rotation.x=Math.PI/2; ar.renderOrder=1015; ar.userData={noFit:true};
        WP_GRP.add(ar);
        const ar2=new THREE.Mesh(new THREE.TorusGeometry(35,1.6,8,36),
          new THREE.MeshBasicMaterial({color:0x0b7f8b,transparent:true,opacity:.9,depthTest:false,depthWrite:false}));
        ar2.position.copy(p); ar2.rotation.x=Math.PI/2; ar2.renderOrder=1014; ar2.userData={noFit:true};
        WP_GRP.add(ar2);
      }
      if(false && state.labels){
        const txt=gr.items.map(it=>it.i+1).join('·');
        const sp=wpBadgeSprite(txt,cols[0],gr.items.length>1?cols[1]:null);
        let ox=gr.xyz[0]-cx, oy=gr.xyz[1]-cy, ol=Math.hypot(ox,oy);
        if(ol<5){ const ang=gi*Math.PI/2; ox=Math.cos(ang); oy=Math.sin(ang); ol=1; }
        ox/=ol; oy/=ol;
        const top=!gr.items.some(it=>it.w.n==='pick'||it.w.n==='place'||/pick|place/i.test(it.w.n||''));
        const lp=new THREE.Vector3(gr.xyz[0]+ox*95, gr.xyz[1]+oy*95, gr.xyz[2]+(top?55:-55));
        sp.position.copy(lp);
        WP_GRP.add(sp);
        const lgeo=new THREE.BufferGeometry().setFromPoints([p.clone(), lp.clone()]);
        const lln=new THREE.Line(lgeo,new THREE.LineBasicMaterial({color:cols[0],transparent:true,opacity:.65,depthTest:false}));
        lln.renderOrder=1009; lln.userData={noFit:true}; WP_GRP.add(lln);
      }
    });
    for(let i=0;i<wps.length-1;i++){
      const a=wps[i].xyz, b=wps[i+1].xyz;
      if(!a||!b) continue;
      const pa=new THREE.Vector3(a[0],a[1],a[2]), pb=new THREE.Vector3(b[0],b[1],b[2]);
      const col=v.live?wpTagHex(wps[i+1].n):(WP_HEX[wps[i+1].n]||0x0b7f8b);
      wpTube(pa,pb,col);
    }
    /* 可选: 其它步只画淡线 + 小点, 便于看整体路线 */
    if(state.all && !v.live){
      state.entries.forEach((en,ei)=>{
        if(ei===state.cur) return;
        const pts=(en.st.wps||[]).map(w=>new THREE.Vector3(w.xyz[0],w.xyz[1],w.xyz[2]));
        if(pts.length<2) return;
        const col=en.side==='R'?0x0ea5e9:0xec4899;
        const geo=new THREE.BufferGeometry().setFromPoints(pts);
        const line=new THREE.Line(geo,new THREE.LineBasicMaterial({color:col,transparent:true,opacity:.22,depthTest:false}));
        line.renderOrder=980; line.userData={noFit:true}; WP_GRP.add(line);
        const geo2=new THREE.BufferGeometry().setFromPoints(pts);
        const ptsObj=new THREE.Points(geo2,new THREE.PointsMaterial({color:col,size:6,sizeAttenuation:true,
          transparent:true,opacity:.55,depthTest:false,depthWrite:false}));
        ptsObj.renderOrder=981; ptsObj.userData={noFit:true}; WP_GRP.add(ptsObj);
      });
    }
    /* 左右手都显示轨迹: 当前手按步骤着色, 另一只手用其专属色 (R 蓝 / L 橙) 叠加显示 */
    if(v.live && state.mode==='live'){
      ['R','L'].forEach(side=>{
        if(side===v.side) return;
        const lp=state.live.bySide[side]||[];
        if(!lp.length) return;
        const col=side==='R'?0x0ea5e9:0xf97316;
        const pts=lp.map(p=>new THREE.Vector3(p.xyz[0],p.xyz[1],p.xyz[2]));
        if(pts.length>=2){ for(let i=0;i<pts.length-1;i++) wpTube(pts[i],pts[i+1],col); }
        pts.forEach((p,i)=>{ const last=i===pts.length-1; WP_GRP.add(wpSphere(p,col,last?12:7,last?0.98:0.85,last?1006:1003)); });
      });
    }
    draw(true);
  }
  function wpNowText(){
    if(!nowEl) return;
    const v=wpCurView();
    const wps=(v&&v.wps)||[];
    const i=Math.max(0,Math.min(wps.length-1, v?v.active:0));
    const w=wps[i];
    if(!w){ nowEl.textContent='当前目标 —'; return; }
    nowEl.innerHTML=(v.live?'▶ 执行目标(吸取点) ':'▶ 当前目标 ')+'<b>'+(i+1)+' '+wEsc(w.n)+'</b> · ['+(w.xyz||[]).map(wNum).join(', ')+'] mm'+
      (v.live && w.tcp_xyz ? (' · TCP ['+w.tcp_xyz.map(wNum).join(', ')+'] mm') : '')+
      (state.paused?' · ⏸ 已暂停 等待继续':'');
  }
  function wpPauseUI(){
    const b=document.getElementById('wpPause'); if(!b) return;
    if(state.paused){
      b.textContent='▶ 继续'; b.classList.add('on');
      b.title='已到节点 ['+(state.live.tag||'')+'] 暂停 · 点此继续';
    }else{
      b.textContent='⏸ 到点暂停'; b.classList.toggle('on',state.pauseOn);
      b.title=state.pauseOn?'到点暂停已开: 每到一个目标节点停下, 点此继续':'点击开启: 每到一个目标节点暂停';
    }
  }
  async function wpOnArrive(side, tag){
    if(!state.pauseOn) return;
    state.paused=true; if(tag) state.live.tag=tag;
    wpPauseUI(); wpNowText();
    const t0=performance.now();
    while(state.paused){
      await new Promise(r=>setTimeout(r,80));
      const busy=(typeof REDLOAD!=='undefined'&&REDLOAD.on)||(typeof FLIPLOAD!=='undefined'&&FLIPLOAD.on)||
        (typeof MODEL_LOAD!=='undefined'&&MODEL_LOAD.on)||(typeof INTACT_LOAD!=='undefined'&&INTACT_LOAD.on)||
        (typeof PLAY!=='undefined'&&PLAY.on);
      if(!busy || performance.now()-t0>1800000){ state.paused=false; break; }
    }
    wpPauseUI(); wpNowText();
  }
  window.__WP_ON_ARRIVE=wpOnArrive;
  function wpApplyActiveClasses(){
    const v=wpCurView(); const act=v?v.active:state.active;
    listEl.querySelectorAll('.witem').forEach((el,idx)=>el.classList.toggle('active', idx===act));
  }
  function wpSetActive(i, silent){
    const v=wpCurView(); if(!v) return;
    const wps=v.wps;
    if(!wps.length) return;
    i=Math.max(0,Math.min(wps.length-1, Number(i)||0));
    if(v.active===i){
      if(v.live) state.live.active=i; else state.active=i;
      wpNowText(); return;
    }
    if(v.live) state.live.active=i; else state.active=i;
    wpApplyActiveClasses();
    wpNowText();
    if(!silent) wpRender();
  }
  function wpMatchesKf(kf,w){
    if(!kf||!w) return false;
    if(kf.wp!==w.n) return false;
    const a=kf.xyz, b=w.xyz;
    if(!a||!b) return true;
    return Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2])<=5.0;
  }
  function wpNextEntrySameSide(side, afterStep){
    const cand=state.entries.filter(x=>x.side===side && Number(x.step)>Number(afterStep));
    cand.sort((a,b)=>Number(a.step)-Number(b.step));
    return cand.length?cand[0]:null;
  }
  function wpRenderPanel(){
    const v=wpCurView();
    if(!v){ listEl.innerHTML='<div class="wtitle">暂无轨迹数据</div>'; wpNowText(); return; }
    if(v.live){
      const side=v.side, wps=v.wps;
      state.live.active=Math.max(0,Math.min(wps.length-1,state.live.active|0));
      const backEl=document.getElementById('wpBack'); if(backEl) backEl.style.display='inline-block';
      tagEl.textContent='实时执行 · '+side;
      const nw=wps[state.live.active]||{};
      titleEl.innerHTML='<b>执行轨迹 · '+wEsc(side)+' 臂</b> · 当前 '+wEsc(nw.n||'')+
        '<br><span style="color:#64748b">动作真实目标点 (上料/模型路径) · 到达后自动下一点</span>';
      listEl.innerHTML=wps.map((w,i)=>{
        const col='#'+('000000'+wpTagHex(w.n).toString(16)).slice(-6);
        const xyz=(w.xyz||[]).map(wNum).join(', ');
        return '<div class="witem'+(state.live.active===i?' active':'')+'" data-i="'+i+'">'+
          '<span class="wd" style="background:'+col+'"></span>'+
          '<span class="wn">'+(i+1)+' '+wEsc(w.n)+'</span>'+
          '<span class="wmeta"><span class="wxyz">['+xyz+'] mm</span></span>'+
          '<span class="wg">live</span></div>';
      }).join('');
      listEl.querySelectorAll('.witem').forEach(el=>el.onclick=()=>{
        state.live.active=Number(el.dataset.i); wpRenderPanel(); wpRender();
      });
      wpApplyActiveClasses();
      wpNowText();
      return;
    }
    const e=v.e;
    const st=e.st, wps=st.wps||[];
    const backEl=document.getElementById('wpBack'); if(backEl) backEl.style.display='none';
    state.active=Math.max(0,Math.min(Math.max(0,wps.length-1),state.active|0));
    const sideN=state.entries.filter(x=>x.side===e.side).length;
    tagEl.textContent=e.side+' · 第 '+(st.i!=null?st.i:e.step)+' 步 / '+sideN+' 步';
    const md=st.mod||{}, sl=st.slot||{};
    titleEl.innerHTML='<b>'+wEsc(e.side)+' 步 '+wEsc(st.i)+'</b> · '+wEsc(st.what||st.mod_id||'')+
      '<br><span style="color:#64748b">'+wEsc(st.mod_id||'')+' · 抓取 ['+(md.xyz||[]).map(wNum).join(', ')+
      '] · 落放 '+wEsc(sl.id||'')+' ['+(sl.xyz||[]).map(wNum).join(', ')+']</span>';
    listEl.innerHTML=wps.map((w,i)=>{
      const c=WP_COL[w.n]||'#94a3b8', xyz=(w.xyz||[]).map(wNum).join(', ');
      const rpy=(w.rpy_deg||[]).map(wNum).join(', '), q=(w.quat_wxyz||[]).map(wNum).join(', ');
      const grip=(w.grip==null?0:w.grip);
      return '<div class="witem'+(state.sel===i?' on':'')+(state.active===i?' active':'')+'" data-i="'+i+'">'+
        '<span class="wd" style="background:'+c+'"></span>'+
        '<span class="wn">'+(i+1)+' '+wEsc(w.n)+'</span>'+
        '<span class="wmeta"><span class="wxyz">['+xyz+'] mm</span>'+
        (w.rpy_deg?'<br><span class="wrpy">rpy ['+rpy+']°</span>':'')+
        (q?' · q ['+q+']':'')+'</span>'+
        '<span class="wg'+(grip?' on':'')+'">grip '+grip+'</span></div>';
    }).join('');
    listEl.querySelectorAll('.witem').forEach(el=>el.onclick=()=>{
      state.sel=Number(el.dataset.i); wpRenderPanel(); wpRender();
    });
    wpNowText();
  }
  function wpTick(){
    if(!state.on) return;
    if(state.mode==='live') return;
    const e=state.entries[state.cur]; if(!e) return;
    const wps=e.st.wps||[]; if(!wps.length) return;
    const side=e.side;
    /* ① 页面播放/仿真: 当前 IK 关键帧的目标就是正在逼近的航点; kf 前进 → 高亮自然跳下一点 */
    try{
      const sd=(typeof SIDES!=='undefined'&&Array.isArray(SIDES))?(SIDES.find(x=>x.arm===side)||null):null;
      if(sd && sd.kf && sd.kf.length && typeof PLAY!=='undefined' && PLAY.on && !sd.done){
        const k=Math.max(0,Math.min(sd.kf.length-1, sd.k|0));
        const f=Number(sd.f||0);
        /* advance(): k 是当前段起点 a, 下一关键帧是目标 b; 段末 k 自增后目标再跳下一点 */
        const ti=(k===0 && f<=1e-4)?0:Math.min(sd.kf.length-1,k+1);
        const tgt=sd.kf[ti];
        if(tgt){
          const curStep=Number(e.step), tgtStep=Number(tgt.step);
          if(tgtStep!==curStep){
            const ei=state.entries.findIndex(x=>x.side===side && Number(x.step)===tgtStep);
            if(ei>=0 && tgtStep>curStep){
              state.cur=ei; state.sel=null; state.active=0;
              const ne=state.entries[ei], nw=(ne.st.wps||[]).findIndex(w=>wpMatchesKf(tgt,w));
              if(nw>=0) state.active=nw;
              sel.value=String(ei);
              wpRenderPanel(); wpRender();
              return;
            }
          }
          const idx=wps.findIndex(w=>wpMatchesKf(tgt,w));
          if(idx>=0){
            if(idx!==state.active) wpSetActive(idx,false);
            return;
          }
        }
      }
    }catch(err){}
    /* ② 真机/镜像/模型驱动: 按该侧机械臂当前 TCP 判断到达; 到点(<=18mm)即跳到下一点 */
    let arm=null;
    try{ arm=(typeof ARMS!=='undefined')?ARMS[side]:null; }catch(err){}
    let tcp=(arm && arm.tcp && arm.tcp.length>=3)?arm.tcp:null;
    if(!tcp && arm && typeof tcpOf==='function'){ try{ tcp=tcpOf(arm.q,arm.base); }catch(err){} }
    if(!tcp) return;
    const i=Math.max(0,Math.min(wps.length-1,state.active|0));
    const p=wps[i]&&wps[i].xyz;
    if(!p) return;
    const d=Math.hypot(tcp[0]-p[0],tcp[1]-p[1],tcp[2]-p[2]);
    if(d<=18.0){
      if(i<wps.length-1){ wpSetActive(i+1,false); }
      else if(typeof PLAY!=='undefined' && PLAY.on){
        const ne=wpNextEntrySameSide(side,e.step);
        if(ne){
          const ei=state.entries.indexOf(ne);
          if(ei>=0){ state.cur=ei; state.sel=null; state.active=0; sel.value=String(ei); wpRenderPanel(); wpRender(); }
        }
      }
    }
  }
  function wpSetPanel(on){
    state.on=!!on;
    panel.classList.toggle('on',state.on);
    btn.classList.toggle('on',state.on);
    if(state.on) wpRenderPanel();
    wpRender();
  }
  function wpUpdateCur(i){
    if(!state.entries.length) return;
    state.mode='plan';
    state.cur=(i+state.entries.length)%state.entries.length;
    state.sel=null; state.active=0;
    sel.value=String(state.cur);
    wpRenderPanel(); wpRender(); wpTick();
  }
  sel.onchange=()=>{ if(sel.value!==''){ state.mode='plan'; state.cur=+sel.value; state.sel=null; state.active=0; wpRenderPanel(); wpRender(); wpTick(); } };
  document.getElementById('wpPrev').onclick=()=>wpUpdateCur(state.cur-1);
  document.getElementById('wpNext').onclick=()=>wpUpdateCur(state.cur+1);
  document.getElementById('wpClose').onclick=()=>{
    state.show=false; btn.classList.remove('on');
    try{ TRACE_GRP.visible=false; }catch(e){}
    wpSetPanel(false);
  };
  { const bb=document.getElementById('wpBack'); if(bb) bb.onclick=()=>{
      state.mode='plan'; state.sel=null; wpRenderPanel(); wpRender(); wpTick();
  }; }
  btn.onclick=()=>{
    state.show=!state.show;
    btn.classList.toggle('on', state.show);
    try{ TRACE_GRP.visible=!!state.show; }catch(e){}
    wpRender();
    try{ if(typeof draw==='function') draw(true); }catch(e){}
    try{ if(typeof statEl!=='undefined' && statEl) statEl.textContent = state.show ? '🎯 轨迹航点: 显示轨迹' : '🎯 轨迹航点: 不显示轨迹'; }catch(e){}
    if(state.show && !state.entries.length && !(state.live.bySide.R.length||state.live.bySide.L.length)){ loadWpPlan(); }
  };
  chkAll.onchange=()=>{ state.all=!!chkAll.checked; wpRender(); };
  { const pb=document.getElementById('wpPause'); if(pb) pb.onclick=()=>{
      if(state.paused){ state.paused=false; wpPauseUI(); wpNowText(); return; }
      state.pauseOn=!state.pauseOn; wpPauseUI(); wpNowText();
  }; }
  wpPauseUI();
  document.getElementById('wpCopy').onclick=()=>{
    const v=wpCurView(); if(!v) return;
    if(v.live){
      const lines=['# 实时执行轨迹 · '+v.side];
      (v.wps||[]).forEach((w,i)=>lines.push((i+1)+'. '+w.n+' xyz=['+(w.xyz||[]).join(', ')+']'));
      try{ navigator.clipboard.writeText(lines.join('\n')); }catch(err){}
      hintEl.textContent='已复制执行轨迹'; setTimeout(()=>{ hintEl.textContent='球点=航点 · 圆环=当前目标'; },1600);
      return;
    }
    const e=state.entries[state.cur]; if(!e) return;
    const st=e.st;
    const lines=['# '+e.side+' 步 '+(st.i!=null?st.i:'')+' · '+(st.what||'')+' · mod='+(st.mod_id||'')];
    (st.wps||[]).forEach((w,i)=>{
      lines.push((i+1)+'. '+w.n+' xyz=['+(w.xyz||[]).join(', ')+']'+
        ' rpy=['+(w.rpy_deg||[]).join(', ')+']'+
        ' quat_wxyz=['+(w.quat_wxyz||[]).join(', ')+']'+
        ' tool_axis=['+(w.tool_axis||[]).join(', ')+']'+
        ' yaw_deg='+(w.yaw_deg!=null?w.yaw_deg:0)+' grip='+(w.grip!=null?w.grip:0));
    });
    const txt=lines.join('\n');
    try{ navigator.clipboard.writeText(txt); }catch(err){}
    hintEl.textContent='已复制当前步轨迹'; setTimeout(()=>{ hintEl.textContent='球点=航点 · 圆环=当前目标'; },1600);
  };
  function wpSelect(side, step){
    if(!state.entries.length) return;
    const i=state.entries.findIndex(e=>e.side===side && Number(e.step)===Number(step));
    if(i<0) return;
    state.mode='plan';
    if(state.cur===i && state.on){ state.sel=null; wpRenderPanel(); wpRender(); return; }
    state.cur=i; state.sel=null; state.active=0; sel.value=String(i);
    if(!state.on) wpSetPanel(true); else { wpRenderPanel(); wpRender(); }
    wpTick();
  }
  window.wpSelectStep=wpSelect;
  window.__WP_GRP=WP_GRP;
  window.__WP_DEBUG={state:state, tick:wpTick,
    arm:side=>(typeof ARMS!=='undefined'?ARMS[side]:null)};
  window.__WP_NOTE_TARGET=function(side, xyz, tag, tcpXyz){
    side=(String(side||'R').toUpperCase()==='L')?'L':'R';
    try{ if(window.__TAKT_STEP) window.__TAKT_STEP(side, tag); }catch(e){}
    if(!Array.isArray(xyz)||xyz.length<3) return;
    const sideNow=(state.entries[state.cur]&&state.entries[state.cur].side)||'R';
    if(state.mode!=='live'){
      state.mode='live'; state.live.side=sideNow; state.live.bySide={R:[],L:[]}; state.live.active=0;
    }
    let arr=state.live.bySide[side]||(state.live.bySide[side]=[]);
    const tg=String(tag||'move');
    const pt=xyz.slice(0,3).map(Number);
    if(!pt.every(v=>isFinite(v))) return;
    const tcpArr=(Array.isArray(tcpXyz)&&tcpXyz.length>=3)?tcpXyz.slice(0,3).map(Number):null;
    /* 预计算完整步骤列表 (如 R 红环上料 6 航点×N 件): 按顺序定位当前航点, 不清空/不追加, 不跳步 */
    if(state.live.preloaded && state.live.preloaded[side]){
      const ref=tcpArr||pt;
      let idx=-1, best=1e9;
      const cur=Math.max(0,state.live.active|0);
      for(let k=cur;k<arr.length;k++){
        if(arr[k].tag!==tg) continue;
        const qp=arr[k].tcp_xyz||arr[k].xyz;
        const d=Math.hypot(qp[0]-ref[0],qp[1]-ref[1],qp[2]-ref[2]);
        if(d<best){ best=d; idx=k; }
        if(d<2.5) break;
      }
      if(idx<0){
        for(let k=0;k<arr.length;k++){
          if(arr[k].tag!==tg) continue;
          const qp=arr[k].tcp_xyz||arr[k].xyz;
          const d=Math.hypot(qp[0]-ref[0],qp[1]-ref[1],qp[2]-ref[2]);
          if(d<best){ best=d; idx=k; }
          if(d<2.5) break;
        }
      }
      if(idx>=0){
        if(state.live.side===side || !(state.live.bySide[state.live.side]||[]).length){
          state.live.side=side; state.live.active=idx;
        }
        state.live.tag=tg; state.live.t=performance.now();
        if(state.on){ wpRenderPanel(); wpRender(); }
        return;
      }
    }
    if(!(state.live.preloaded && state.live.preloaded[side]) && /\bpick(?:Red|4)?$/i.test(tg)) arr.length=0;
    if(!(state.live.preloaded && state.live.preloaded[side]) && tg==='model' && (!arr.length || arr[arr.length-1].tag!=='model')) arr.length=0;
    const last=arr[arr.length-1];
    if(last && last.tag===tg && Math.hypot(last.xyz[0]-pt[0],last.xyz[1]-pt[1],last.xyz[2]-pt[2])<0.5) return;
    arr.push({tag:tg, n:tg, xyz:pt, tcp_xyz:tcpArr, t:performance.now()});
    if(!(state.live.preloaded && state.live.preloaded[side]) && arr.length>14) arr.splice(0, arr.length-14);
    const disp=state.live.bySide[state.live.side]||[];
    if(state.live.side===side) state.live.active=arr.length-1;
    else if(!disp.length){ state.live.side=side; state.live.active=arr.length-1; }
    state.live.tag=tg; state.live.t=performance.now();
    if(state.on){ wpRenderPanel(); wpRender(); }
  };
  window.__WP_PRELOAD_LIVE=function(side, wps, openPanel, opts){
    side=(String(side||'R').toUpperCase()==='L')?'L':'R';
    if(!Array.isArray(wps)||!wps.length) return false;
    const arr=wps.map(w=>({
      tag:String(w.tag||w.n||'move'), n:String(w.n||w.tag||'move'),
      xyz:(w.xyz||[]).slice(0,3).map(Number),
      tcp_xyz:(w.tcp_xyz||w.xyz||[]).slice(0,3).map(Number),
      rpy_deg:Array.isArray(w.rpy_deg)?w.rpy_deg.slice(0,3):null,
      quat_wxyz:Array.isArray(w.quat_wxyz)?w.quat_wxyz.slice():null,
      tool_axis:Array.isArray(w.tool_axis)?w.tool_axis.slice():null,
      grip:(w.grip!=null?w.grip:null), t:performance.now()
    }));
    state.mode='live'; state.live.side=side;
    if(!state.live.bySide) state.live.bySide={R:[],L:[]};
    state.live.bySide[side]=arr;
    state.live.active=0; state.live.tag=arr[0].tag; state.live.t=performance.now();
    state.live.seqMode=!!(opts && opts.seq);
    if(state.live.seqMode && hintEl) hintEl.textContent='编号=执行顺序 · 圆环=即将执行';
    state.live.preloaded[side]=true;
    if(openPanel!==false && !state.on){ try{ wpSetPanel(true); }catch(e){} }
    if(state.on){ wpRenderPanel(); wpRender(); }
    return true;
  };
  window.__WP_CLEAR_PRELOAD=function(side){
    if(side==null){ state.live.preloaded={R:false,L:false}; return; }
    side=(String(side).toUpperCase()==='L')?'L':'R';
    state.live.preloaded[side]=false;
  };
  window.__WP_OPEN=function(){ try{ if(!state.on) wpSetPanel(true); }catch(e){} };
  window.__WP_NOTE_TARGET_POSE=function(side, xyz, tag, rpy, quat, axis){
    side=(String(side||'R').toUpperCase()==='L')?'L':'R';
    const arr=state.live.bySide[side]||[];
    if(!arr.length) return;
    const tg=String(tag||'move');
    const pt=(xyz||[]).slice(0,3).map(Number);
    let it=null;
    for(let i=arr.length-1;i>=0;i--){
      const qp=arr[i].tcp_xyz||arr[i].xyz;
      if(arr[i].tag===tg && Math.hypot(qp[0]-pt[0],qp[1]-pt[1],qp[2]-pt[2])<2){ it=arr[i]; break; }
    }
    if(!it && arr[arr.length-1].tag===tg) it=arr[arr.length-1];
    if(!it) return;
    if(rpy) it.rpy_deg=rpy.map(v=>+Number(v).toFixed(2));
    if(quat) it.quat_wxyz=quat.map(v=>+Number(v).toFixed(5));
    if(axis) it.tool_axis=axis.map(v=>+Number(v).toFixed(4));
    if(it.yaw_deg==null && it.rpy_deg) it.yaw_deg=it.rpy_deg[2];
  };
  window.__WP_GET_CURRENT=function(){
    const v=wpCurView();
    if(!v || !v.wps || !v.wps.length) return {ok:false};
    const i=Math.max(0,Math.min(v.wps.length-1, v.active|0));
    const w=v.wps[i]||{};
    return {ok:true, mode:v.live?'live':'plan', live:!!v.live, side:v.side,
      step:v.live?null:(v.e&&v.e.step), step_i:v.live?null:(v.e&&v.e.st&&v.e.st.i),
      kind:v.live?null:(v.e&&v.e.st&&v.e.st.kind), mod_id:v.live?null:(v.e&&v.e.st&&v.e.st.mod_id),
      slot_id:v.live?null:(v.e&&v.e.st&&v.e.st.slot&&v.e.st.slot.id),
      active_index:i, wp_index:i, wp_name:w.n||null, name:w.n||null,
      xyz:w.xyz||null, tcp_xyz:w.tcp_xyz||w.xyz||null, rpy_deg:w.rpy_deg||null, quat_wxyz:w.quat_wxyz||null,
      tool_axis:w.tool_axis||null, yaw_deg:w.yaw_deg!=null?w.yaw_deg:null,
      grip:w.grip!=null?w.grip:null,
      source:v.live?'scene.live_target':'task_plan',
      tag:v.live?(state.live.tag||w.n||null):null,
      paused:!!state.paused, updated_ms:Date.now()};
  };
  setInterval(wpTick, 80);
  async function loadWpPlan(){
    try{
      const r=await fetch('/space/plan/task_plan',{cache:'no-store'});
      const j=await r.json();
      if(!r.ok||!j||!j.ok) throw new Error((j&&j.err)||('HTTP '+r.status));
      state.plan=j; state.entries=[];
      (j.sides||[]).forEach(sp=>{
        const side=sp.side||sp.arm||'R';
        (sp.steps||[]).forEach(st=>{
          if(st.kind==='mod' && st.wps && st.wps.length) state.entries.push({side:side,step:st.i,st:st});
        });
      });
      if(!state.entries.length) throw new Error('没有 mod 轨迹步骤');
      sel.innerHTML=state.entries.map((e,idx)=>{
        const st=e.st, sl=st.slot||{}, rc=sl.rc||[0,0];
        const what=st.what||((st.pan_label||'')+' 槽'+((st.k||0)+1)+' → '+(st.tray_label||'T')+' r'+((rc[0]||0)+1)+'c'+((rc[1]||0)+1));
        return '<option value="'+idx+'">'+wEsc(e.side)+' · '+String(st.i).padStart(2,'0')+' · '+wEsc(what)+'</option>';
      }).join('');
      let idx=state.entries.findIndex(e=>e.side==='R' && Number(e.step)===1);
      if(idx<0) idx=0;
      state.cur=idx; state.sel=null; state.active=0; sel.value=String(idx);
      wpSetPanel(true);
      wpTick();
    }catch(err){
      titleEl.textContent='轨迹加载失败: '+String((err&&err.message)||err);
      hintEl.textContent='稍后刷新重试';
    }
  }
  loadWpPlan();
})();
/* ─────────── 👩‍🏫 教师 / 学生 自动循环 ───────────
   教师: 无限循环 ①视觉引导 → ②上料 → 刷新(重载页面) → ①视觉引导 → ⑦上料翻面 → 刷新
   刷新使用 location.reload() 重置场景; 状态存 localStorage, 重载后自动接续 */
(() => {
  const KEY = 'zmax_scene_teacher_v1'+(IS_M900?'_900':'');
  const RESUME_KEY = 'zmax_scene_teacher_resume_v1'+(IS_M900?'_900':'');
  const btnT = document.getElementById('bTeacher'), btnS = document.getElementById('bStudent');
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  let STATE = null, RUNNING = false;
  /* ── 状态空间融合调试: 策略模型(SmolVLA左 + INTACT右) × 规则算法(固定轨迹教师工艺) ──
     仅 scene_marvin_900_state 页启用; 基线 scene_marvin_900 行为不变.
     fusion 模式: 模型先试 → 门限(落槽数/左mm/右mm/耗时/颜色纯净) → 通过则规则补齐; 不通过则规则兜底整拍.
     policy 模式: 纯策略, 门限不过即失败停止; rule 模式: 纯规则基线. */
  const FUSION={active:false, mode:'rule', gate:{left_mm:15, right_mm:15, min_placed:2, timeout_s:900},
    model_per_tray:0, trayHits:{}, log:[], hist:[], stats:{steps:0,policy_pass:0,policy_fail:0,rule_fallback:0,rule_only:0,policy_only:0,policy_placed:0,rule_ran:0,total_ms:0},
    oneBusy:false, last:null, session:'fus_'+Date.now().toString(36), uiReady:false, fold:false, _lastModelPoll:0};
  window.__FUSION=FUSION;
  const _fusCname=(k)=>k==='red'?'红色':(k==='green'?'绿色':(k==='yellow'?'黄色':String(k)));
  const _fusEsc=(s)=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  function _fusSideSummary(res){
    if(!res) return {ok:false, placed:0, err_mm:null, err:'no_result', steps:null};
    const placed=Number(res.placed!=null?res.placed:((res.results&&res.results.length)||0))||0;
    const es=[];
    if(Array.isArray(res.results)) res.results.forEach(r=>{
      if(r.place_dist_mm!=null) es.push(Number(r.place_dist_mm));
      if(r.pick_dist_mm!=null) es.push(Number(r.pick_dist_mm));
    });
    if(res.endpoint_err_mm!=null) es.push(Number(res.endpoint_err_mm));
    if(Array.isArray(res.details)) res.details.forEach(x=>{ if(x.endpoint_err_mm!=null) es.push(Number(x.endpoint_err_mm)); });
    const okEs=es.filter(Number.isFinite);
    return {ok:!!res.ok, placed:placed, err_mm:okEs.length?Math.max.apply(null,okEs):null, err:res.err||null, steps:res.steps||null};
  }
  function fusionGateEval(kind, mr, perr){
    const gate=FUSION.gate||{};
    const L=_fusSideSummary(mr&&mr.side&&mr.side.L);
    const R=_fusSideSummary(mr&&mr.side&&mr.side.R);
    const placed=Number((mr&&mr.placed)||0);
    const reasons=[];
    if(perr) reasons.push('exception:'+perr);
    if(!mr) reasons.push('no_result');
    else if(!mr.ok && placed<=0) reasons.push('policy_placed_0');
    const minP=Math.max(1,Number(gate.min_placed||1));
    if(placed<minP) reasons.push('placed '+placed+'<'+minP);
    const lm=(gate.left_mm!=null && String(gate.left_mm)!=='')?Number(gate.left_mm):null;
    const rm=(gate.right_mm!=null && String(gate.right_mm)!=='')?Number(gate.right_mm):null;
    if(lm!=null && isFinite(lm)){
      if(L.placed>0 && (L.err_mm==null || L.err_mm>lm)) reasons.push('left_err '+(L.err_mm==null?'?':L.err_mm)+'mm>'+lm);
      else if(L.placed<=0) reasons.push('left_not_placed'+(L.err?('('+L.err+')'):''));
    }
    if(rm!=null && isFinite(rm)){
      if(R.placed>0 && (R.err_mm==null || R.err_mm>rm)) reasons.push('right_err '+(R.err_mm==null?'?':R.err_mm)+'mm>'+rm);
      else if(R.placed<=0) reasons.push('right_not_placed'+(R.err?('('+R.err+')'):''));
    }
    if(gate.timeout_s!=null && mr && mr.elapsed_s!=null && Number(mr.elapsed_s)>Number(gate.timeout_s))
      reasons.push('policy_timeout '+mr.elapsed_s+'s>'+gate.timeout_s+'s');
    let ring=null; try{ ring=trayActiveRing(); }catch(e){}
    if(ring==='mixed') reasons.push('tray_mixed');
    else if(ring && ring!==kind) reasons.push('tray_ring_after='+ring);
    return {pass:reasons.length===0, reason:reasons.join('; '), reasons:reasons, left:L, right:R,
            placed:placed, min_placed:minP, elapsed_s:(mr&&mr.elapsed_s)||null, tray_ring_after:ring};
  }
  function _fusPolicySummary(mr, perr){
    if(perr) return {ok:false, placed:0, err:perr};
    if(!mr) return null;
    return {ok:!!mr.ok, placed:Number(mr.placed)||0, elapsed_s:(mr.elapsed_s!=null?mr.elapsed_s:null),
      kind:mr.kind||'model_piece', models:mr.models||null,
      side:{L:_fusSideSummary(mr.side&&mr.side.L), R:_fusSideSummary(mr.side&&mr.side.R)}};
  }
  function _fusRecord(rec){
    rec.ts=rec.ts||Date.now(); rec.iso=new Date(rec.ts).toISOString(); rec.session=rec.session||FUSION.session;
    const st=FUSION.stats;
    st.steps++;
    st.total_ms+=Number(rec.elapsed_ms||0);
    if(rec.decision==='policy+rule'){ st.policy_pass++; st.rule_ran++; }
    else if(rec.decision==='rule_fallback'){ st.policy_fail++; st.rule_ran++; }
    else if(rec.decision==='policy'){ st.policy_only++; if(rec.gate&&rec.gate.pass) st.policy_pass++; else st.policy_fail++; }
    else if(rec.decision==='rule'){ st.rule_only++; st.rule_ran++; }
    if(rec.policy&&rec.policy.placed) st.policy_placed+=Number(rec.policy.placed)||0;
    FUSION.log.push(rec); if(FUSION.log.length>150) FUSION.log.shift();
    FUSION.last=rec; window.__FUSION_LAST=rec;
    try{ fetch('/space/state-space/fusion_log',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(rec)}).catch(()=>{}); }catch(e){}
    try{ renderFusionPanel(); }catch(e){}
    return rec;
  }
  async function fusionStep(kind, ctx){
    ctx=ctx||{};
    const t0=Date.now();
    const mode=ctx.mode||FUSION.mode||'fusion';
    const done=Number(ctx.done!=null?ctx.done:((STATE&&Number(STATE.traysDone))||0))||0;
    const trayNo=done+1;
    const modelCapable=(kind==='red'||kind==='green');
    let useModel=IS_STATE_PAGE && modelCapable && mode!=='rule';
    if(useModel && mode==='fusion' && !ctx.forceModel){
      const used=Number(FUSION.trayHits[done]||0);
      const quota=Math.max(0,Number(FUSION.model_per_tray!=null?FUSION.model_per_tray:0));
      if(used>=quota){ useModel=false; }
      else { FUSION.trayHits[done]=used+1; }
    }
    if(!useModel){
      let ok=false; try{ ok=await runAltPiece(kind); }
      catch(e){ window.__LAST_LOAD_ERR=String((e&&e.message)||e); ok=false; }
      const rec={tray:trayNo, kind:kind, mode:mode, decision:'rule',
        reason:(kind==='yellow'?'yellow_rule_only':(mode==='rule'?'mode_rule':(modelCapable?'tray_quota':'unsupported'))),
        rule_ok:!!ok, ok:!!ok, elapsed_ms:Date.now()-t0,
        tray_after:(function(){try{return trayActiveRing();}catch(e){return null;}})()};
      if(!ok) rec.err=window.__LAST_LOAD_ERR||String((statEl&&statEl.textContent)||'');
      return _fusRecord(rec).ok;
    }
    let mr=null, perr=null;
    try{
      if(typeof window.__runModelAltPiece!=='function') throw new Error('runModelAltPiece unavailable');
      mr=await window.__runModelAltPiece(kind);
    }
    catch(e){ perr=String((e&&e.message)||e); }
    const gate=fusionGateEval(kind, mr, perr);
    const pol=_fusPolicySummary(mr, perr);
    if(mode==='policy'){
      const ok=!!(mr && mr.ok && gate.pass);
      if(!ok) window.__LAST_LOAD_ERR='融合·纯策略未通过门限: '+(gate.reason||'gate_fail');
      const rec={tray:trayNo, kind:kind, mode:mode, decision:'policy', gate:gate, policy:pol,
        rule_ok:null, ok:ok, reason:gate.reason||'', elapsed_ms:Date.now()-t0, tray_after:gate.tray_ring_after};
      return _fusRecord(rec).ok;
    }
    if(gate.pass){
      let ruleOk=true, skipped=false;
      let fullBefore=false; try{ fullBefore=_trayBusyFull(); }catch(e){}
      if(fullBefore){ skipped=true; }
      else {
        try{ ruleOk=await runAltPiece(kind); }
        catch(e){ window.__LAST_LOAD_ERR=String((e&&e.message)||e); ruleOk=false; }
      }
      let fullAfter=false; try{ fullAfter=_trayBusyFull(); }catch(e){}
      const ok=(skipped?true:(ruleOk||fullAfter));
      const rec={tray:trayNo, kind:kind, mode:mode, decision:'policy+rule', gate:gate, policy:pol,
        rule_ok:skipped?null:!!ruleOk, rule_skipped_full:skipped, ok:ok, reason:gate.reason||'',
        elapsed_ms:Date.now()-t0, tray_after:(function(){try{return trayActiveRing();}catch(e){return null;}})()};
      if(!ok) rec.err=window.__LAST_LOAD_ERR||String((statEl&&statEl.textContent)||'');
      return _fusRecord(rec).ok;
    }
    let rok=false;
    try{ rok=await runAltPiece(kind); }
    catch(e){ window.__LAST_LOAD_ERR=String((e&&e.message)||e); rok=false; }
    const rec={tray:trayNo, kind:kind, mode:mode, decision:'rule_fallback', gate:gate, policy:pol, policy_err:perr,
      rule_ok:!!rok, ok:!!rok, reason:gate.reason||'', elapsed_ms:Date.now()-t0,
      tray_after:(function(){try{return trayActiveRing();}catch(e){return null;}})()};
    if(!rok) rec.err=window.__LAST_LOAD_ERR||String((statEl&&statEl.textContent)||'');
    return _fusRecord(rec).ok;
  }
  function _fusReadPrefs(){
    try{
      const o=JSON.parse(localStorage.getItem('zmax_scene_fusion_prefs_v2')||'null');
      if(o){
        if(o.mode==='fusion'||o.mode==='policy'||o.mode==='rule') FUSION.mode=o.mode;
        if(o.gate) Object.assign(FUSION.gate,o.gate);
        if(o.model_per_tray!=null && isFinite(Number(o.model_per_tray))) FUSION.model_per_tray=Math.max(0,Math.min(50,Number(o.model_per_tray)));
        if(o.session) FUSION.session=o.session;
      }
    }catch(e){}
  }
  function _fusSavePrefs(){
    try{ localStorage.setItem('zmax_scene_fusion_prefs_v2',JSON.stringify({mode:FUSION.mode, gate:FUSION.gate, model_per_tray:FUSION.model_per_tray, session:FUSION.session})); }catch(e){}
  }
  function _fusPickKind(sel){
    if(sel && sel!=='auto') return sel;
    let ring=null; try{ ring=trayActiveRing(); }catch(e){}
    if(ring==='red'||ring==='green'||ring==='yellow') return ring;
    const done=Number((STATE&&STATE.traysDone)||0);
    return TEACHER_PLAN[Math.min(6,Math.max(0,done))] || FIRST_KIND || 'red';
  }
  function _fusSetMsg(t){ try{ const el=document.getElementById('fusMsg'); if(el) el.textContent=String(t||''); }catch(e){} }
  function _fusFmtLine(rec){
    const d=(rec.decision||'').padEnd(13,' ');
    const g=rec.gate||null;
    let s=((rec.iso||'').slice(11,19))+' T'+(rec.tray!=null?rec.tray:'-')+' '+String(rec.kind||'').padEnd(6,' ')+' '+String(rec.mode||'').padEnd(7,' ')+' '+d;
    if(g) s+=' gate:'+(g.pass?'PASS':'FAIL['+(g.reason||'')+']');
    const pl=rec.policy||{};
    if(rec.policy||rec.policy_err){
      const ls=(pl.side&&pl.side.L)||{}, rs=(pl.side&&pl.side.R)||{};
      s+=' | policy L'+(ls.placed||0)+'/'+(ls.err_mm!=null?ls.err_mm:'-')+'mm R'+(rs.placed||0)+'/'+(rs.err_mm!=null?rs.err_mm:'-')+'mm';
      if(rec.policy_err) s+=' err='+rec.policy_err;
    }
    if(rec.rule_ok!=null) s+=' | rule:'+(rec.rule_ok?'ok':'FAIL');
    s+=' | '+((rec.ok)?'OK':'FAIL')+' '+(rec.elapsed_ms||0)+'ms';
    if(rec.reason && !g) s+=' ('+rec.reason+')';
    if(rec.err) s+=' err='+rec.err;
    return s;
  }
  function renderFusionPanel(){
    if(!IS_STATE_PAGE) return;
    const job=FUSION.job||{};
    const st=(job&&job.fusion_stats)||FUSION.stats||{};
    const se=document.getElementById('fusStats');
    if(se) se.textContent='拍数 '+st.steps+' · 策略通过 '+st.policy_pass+' · 策略兜底/失败 '+st.policy_fail
      +' · 策略落槽 '+st.policy_placed+' · 规则拍 '+st.rule_ran+' · 平均 '+(st.steps?Math.round(Number(st.total_ms||0)/st.steps):0)+'ms';
    const le=document.getElementById('fusLog');
    if(le){
      const all=(FUSION.hist||[]).slice(-40);
      le.textContent=all.length?all.map(_fusFmtLine).join('\n'):'（暂无融合调试记录）';
      le.scrollTop=le.scrollHeight;
    }
    const re=document.getElementById('fusRun');
    if(re){
      if(job && job.running){
        re.textContent='状态空间任务运行中 · job#'+(job.job_id||'')+' · 第'+Math.min(7,Number(job.trays_done||0)+1)+'盘 · '+(job.phase||'')+' · 模式 '+(job.fusion_mode||FUSION.mode);
      } else if(job && job.job_id){
        re.textContent='状态空间任务 '+(job.ok?'完成':'结束')+' · job#'+job.job_id+' · '+(job.phase||'')+(job.error?(' · '+job.error):'');
      } else {
        re.textContent='空闲'+(FUSION.oneBusy?' · 单拍执行中':'')+' · 模式 '+FUSION.mode;
      }
    }
    const ses=document.getElementById('fusSession');
    if(ses) ses.textContent='session '+((job&&job.fusion_session)||FUSION.session);
  }
  async function refreshFusionRuntime(){
    if(!IS_STATE_PAGE) return;
    try{
      const r=await fetch('/space/state-space/runtime',{cache:'no-store'});
      const j=await r.json();
      const tj=(j&&j.teacher_job)||(j&&j.job)||{};
      FUSION.job=tj;
      const el=document.getElementById('fusConn');
      if(el){
        const sj=(j&&j.student_job)||{};
        const tOn=!!(tj&&tj.running);
        const sOn=!!(j&&(j.student_running!=null?j.student_running:sj.running));
        const tc=!!(j&&(j.teacher_scene_connected!=null?j.teacher_scene_connected:tj.connected));
        el.textContent='状态空间 runtime · 教师页'+(tc?'已连接':'未连接')+'/任务'+(tOn?'运行':'空闲')
          +' · 学生任务'+(sOn?'运行':'空闲')+' · 通道'+(j&&j.lanes_separate?'分离':'共享');
      }
      const b=document.getElementById('bState');
      if(b){
        if(tj && tj.running){
          b.textContent='融合 7 盘 '+Math.min(6,Number(tj.trays_done||0))+'/7 · '+(tj.phase||'');
          b.dataset.busy='1';
        } else if(!(b.dataset && b.dataset.busy==='1' && /刷新|复位中/.test(b.textContent||''))){
          b.textContent=(tj && tj.phase==='done' && tj.ok)?'融合 7 盘 ✓':'融合 7 盘';
          b.dataset.busy='0';
        }
      }
    }catch(e){}
    try{
      const lr=await fetch('/space/state-space/fusion_log?limit=40',{cache:'no-store'});
      const lj=await lr.json();
      if(lj && Array.isArray(lj.records)) FUSION.hist=lj.records.slice(-40);
    }catch(e){}
    try{
      const now=Date.now();
      const el=document.getElementById('fusModels');
      if(el && FUSION.mode==='rule'){
        el.textContent='常规算法 · YOLO视觉 + 规划/固定轨迹上料（不调用 SmolVLA / INTACT）';
      } else if(now-(FUSION._lastModelPoll||0)>5000){
        FUSION._lastModelPoll=now;
        const pm=Promise.all([
          fetch('/space/model/api/smolvla/status',{cache:'no-store'}).then(r=>r.json()).catch(()=>({ok:false})),
          fetch('/space/model/api/intact/status',{cache:'no-store'}).then(r=>r.json()).catch(()=>({ok:false}))
        ]).then(a=>{
          const el2=document.getElementById('fusModels'); if(!el2) return;
          const s=a[0]||{}, it=a[1]||{};
          el2.textContent='调试模型服务 · SmolVLA:'+(s.ok?(s.loaded?'已加载':'待机'):'不可用')+' · INTACT:'+(it.ok?(it.loaded?'已加载':'待机'):'不可用')+'（默认不调用）';
        });
        FUSION._modelPoll=pm;
      }
    }catch(e){}
    renderFusionPanel();
  }
  function buildFusionPanel(){
    if(!IS_STATE_PAGE || FUSION.uiReady) return;
    FUSION.uiReady=true;
    _fusReadPrefs();
    try{
      if(!localStorage.getItem('zmax_scene_fusion_prefs_v2')) _fusSavePrefs();
    }catch(e){}
    const style=document.createElement('style');
    style.textContent=`
#fusionPanel{position:fixed;left:204px;bottom:24px;width:690px;max-width:calc(100vw - 224px);z-index:60;
  background:rgba(255,255,255,.97);border:1px solid #93c5fd;border-radius:10px;box-shadow:0 8px 26px rgba(15,23,42,.22);
  font:12px/1.45 system-ui,"Noto Sans CJK SC",sans-serif;color:#0f172a}
#fusionPanel .fh{display:flex;align-items:center;gap:8px;padding:6px 10px;background:#eff6ff;border-bottom:1px solid #dbeafe;border-radius:10px 10px 0 0}
#fusionPanel .fh b{font-size:12.5px;color:#1d4ed8}
#fusionPanel .fh a{color:#0b7f8b;text-decoration:none;font-size:11px}
#fusionPanel .fh a:hover{text-decoration:underline}
#fusionPanel .fb{padding:8px 10px}
#fusionPanel .fr{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-bottom:6px}
#fusionPanel select,#fusionPanel input{font:inherit;font-size:11.5px;padding:3px 5px;border:1px solid #cbd5e1;border-radius:5px;background:#fff;color:#0f172a}
#fusionPanel input[type=number]{width:46px}
#fusionPanel button.fb1{font:inherit;font-size:11.5px;padding:4px 8px;border:1px solid #93c5fd;border-radius:5px;background:#fff;color:#1d4ed8;cursor:pointer}
#fusionPanel button.fb1:hover{background:#eff6ff}
#fusionPanel button.fbGo{background:#0b7f8b;border-color:#0b7f8b;color:#fff}
#fusionPanel .fstats{font-size:11px;color:#334155;margin:2px 0 4px;white-space:normal}
#fusionPanel .fconn{font-size:11px;color:#0f766e;margin-bottom:2px}
#fusionPanel .fmodels{font-size:11px;color:#7c3aed;margin-bottom:2px}
#fusionPanel .flog{margin:4px 0 0;padding:6px 8px;background:#0f172a;color:#e2e8f0;border-radius:6px;
  font:11px/1.4 ui-monospace,SFMono-Regular,Menlo,monospace;max-height:150px;overflow:auto;white-space:pre-wrap;word-break:break-all}
#fusionPanel .fmsg{font-size:11px;color:#475569;margin-top:4px;min-height:15px}
#fusionPanel #fusRun{font-size:11px;color:#b45309}
`;
    document.head.appendChild(style);
    const wrap=document.createElement('div'); wrap.id='fusionPanel';
    wrap.innerHTML=`
<div class="fh">
  <b>状态空间 · 7盘摆盘（默认 YOLO+规划算法）</b>
  <a href="/space/state-space" target="_blank">/space/state-space ↗</a>
  <a href="/space/tray/scene_marvin_900?role=teacher" target="_blank">基线 scene_marvin_900 ↗</a>
  <span id="fusSession" style="font-size:10.5px;color:#94a3b8;margin-left:auto"></span>
  <button class="fb1" id="fusFold" title="收起/展开">收起</button>
</div>
<div class="fb" id="fusBody">
  <div class="fr">
    <span>模式</span>
    <select id="fusMode" title="默认仅规则算法: YOLO视觉+规划算法完成7盘, 不调用 SmolVLA/INTACT; 其他两项仅调试">
      <option value="rule">仅规则算法（默认 · YOLO+规划）</option>
      <option value="fusion">策略+规则融合（调试）</option>
      <option value="policy">仅策略模型（调试）</option>
    </select>
    <span>件种</span>
    <select id="fusKind" title="单拍调试的拉环颜色; 自动=按当前 tray/盘序">
      <option value="auto">自动</option>
      <option value="red">红色</option>
      <option value="green">绿色</option>
      <option value="yellow">黄色</option>
    </select>
    <span>左≤</span><input id="fusGateL" type="number" min="1" max="200" step="1" title="SmolVLA 左臂 pick/place 距离门限 mm">
    <span>mm 右≤</span><input id="fusGateR" type="number" min="1" max="200" step="1" title="INTACT 右臂终点误差门限 mm">
    <span>mm 最少落槽</span><input id="fusGateN" type="number" min="1" max="4" step="1" title="策略单拍至少落槽件数">
    <span>限时≤</span><input id="fusGateT" type="number" min="1" max="1200" step="10" title="策略单拍耗时门限 s, 超过则规则兜底"><span>s 每盘策略拍</span><input id="fusPerTray" type="number" min="0" max="50" step="1" title="7盘循环中每盘前 N 拍先尝试策略模型, 其余规则">
  </div>
  <div class="fr">
    <button class="fb1 fbGo" id="fusGo1" title="按当前模式真实执行 1 拍 (融合=模型+门限+规则补齐/兜底)">融合 1 拍</button>
    <button class="fb1 fbGo" id="fusGo7" title="刷新复位 → 按当前模式完整跑 7 盘 (红4→绿2→黄1)">融合 7 盘</button>
    <button class="fb1" id="fusStop">停止</button>
    <button class="fb1" id="fusClear">清空显示</button>
    <span id="fusRun">空闲</span>
  </div>
  <div class="fconn" id="fusConn">状态空间 runtime 连接中…</div>
  <div class="fmsg" id="fusScope">默认执行: 状态空间 /space/state-space/runtime/flow 调度常规算法 (YOLO视觉 → 规划/固定轨迹上料 → 换盘/换黄盘), 不调用 SmolVLA/INTACT; 策略模型可在模式里选“调试”</div>
  <div class="fmodels" id="fusModels">策略服务连接中…</div>
  <div class="fstats" id="fusStats"></div>
  <pre class="flog" id="fusLog"></pre>
  <div class="fmsg" id="fusMsg"></div>
</div>`;
    document.body.appendChild(wrap);
    const _b7x=document.getElementById('bState'); if(_b7x) _b7x.title='7盘摆盘: 整页刷新复位 → 默认 YOLO+规划算法完整执行红4→绿2→黄1 (不调用 SmolVLA/INTACT)';
    const $=id=>document.getElementById(id);
    $('fusMode').value=FUSION.mode;
    $('fusGateL').value=FUSION.gate.left_mm;
    $('fusGateR').value=FUSION.gate.right_mm;
    $('fusGateN').value=FUSION.gate.min_placed;
    $('fusGateT').value=FUSION.gate.timeout_s;
    $('fusPerTray').value=FUSION.model_per_tray;
    const readUI=()=>{
      FUSION.mode=$('fusMode').value||'fusion';
      const L=Number($('fusGateL').value), R=Number($('fusGateR').value), N=Number($('fusGateN').value), P=Number($('fusPerTray').value), T=Number($('fusGateT').value);
      FUSION.gate.left_mm=(isFinite(L)&&L>0)?L:15;
      FUSION.gate.right_mm=(isFinite(R)&&R>0)?R:15;
      FUSION.gate.min_placed=(isFinite(N)&&N>=1)?Math.round(N):2;
      FUSION.gate.timeout_s=(isFinite(T)&&T>0)?T:450;
      FUSION.model_per_tray=(isFinite(P)&&P>=0)?Math.min(50,Math.round(P)):1;
      _fusSavePrefs();
    };
    window.__FUSION_READ_UI=readUI;
    ['fusMode','fusGateL','fusGateR','fusGateN','fusGateT','fusPerTray'].forEach(id=>{
      const el=$(id); if(el) el.addEventListener('change',()=>{ readUI(); renderFusionPanel(); });
    });
    $('fusFold').onclick=()=>{
      FUSION.fold=!FUSION.fold;
      const b=$('fusBody'); if(b) b.style.display=FUSION.fold?'none':'block';
      $('fusFold').textContent=FUSION.fold?'展开':'收起';
    };
    $('fusGo1').onclick=async()=>{ readUI(); await runFusionOne(); };
    $('fusGo7').onclick=()=>{
      readUI();
      if((FUSION.job&&FUSION.job.running) || (window.__SS_RUNTIME_UI&&window.__SS_RUNTIME_UI.teacher_running)){
        _fusSetMsg('状态空间任务运行中，先停止'); return;
      }
      try{ localStorage.setItem('zmax_7tray_state_run','1'); }catch(e){}
      $('fusGo7').textContent='刷新复位中…'; $('fusGo7').disabled=true;
      location.reload();
    };
    $('fusStop').onclick=()=>{
      _fusSetMsg('发送状态空间停止…');
      fetch('/space/state-space/runtime/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({abort_scene:true})})
        .then(r=>r.json()).then(j=>{ _fusSetMsg('状态空间停止已发送: '+(j&&j.ok?'ok':'fail')); setTimeout(refreshFusionRuntime,500); })
        .catch(e=>_fusSetMsg('停止失败: '+String((e&&e.message)||e)));
    };
    $('fusClear').onclick=()=>{ FUSION.log=[]; FUSION.hist=[]; renderFusionPanel(); _fusSetMsg('显示日志已清空（服务端 jsonl 保留）'); };
    fetch('/space/state-space/fusion_log?limit=30',{cache:'no-store'}).then(r=>r.json()).then(j=>{
      if(j&&Array.isArray(j.records)){ FUSION.hist=j.records.slice(-30); renderFusionPanel(); }
    }).catch(()=>{});
    setInterval(refreshFusionRuntime, 2000);
    refreshFusionRuntime();
    renderFusionPanel();
  }
  async function runFusionOne(){
    if(!IS_STATE_PAGE) return null;
    if((FUSION.job&&FUSION.job.running) || (window.__SS_RUNTIME_UI&&window.__SS_RUNTIME_UI.teacher_running)){
      _fusSetMsg('状态空间任务运行中，先停止再单拍'); return null;
    }
    if(FUSION.oneBusy) return null;
    if(typeof window.__FUSION_READ_UI==='function') window.__FUSION_READ_UI();
    FUSION.oneBusy=true;
    const sel=document.getElementById('fusKind');
    const kind=sel?sel.value:'auto';
    const body={fusion:true, fusion_mode:FUSION.mode, gate:FUSION.gate, model_per_tray:1,
                max_steps:1, max_trays:1, task:'fusion_debug', session:FUSION.session, vision_timeout:1800};
    if(kind && kind!=='auto'){ body.sequence=[kind,kind,kind,kind,kind,kind,kind]; body.kind=kind; }
    _fusSetMsg('提交状态空间 1 拍 · 件种 '+(kind==='auto'?'自动':_fusCname(kind))+' · 模式 '+FUSION.mode+' …');
    try{
      const r=await fetch('/space/state-space/runtime/flow',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      const j=await r.json();
      if(j&&j.ok){
        _fusSetMsg('状态空间已接管 1 拍 · job#'+(j.job_id||'')+' · 模式下发 (视觉→模型/门限/规则) …');
        setTimeout(refreshFusionRuntime,800);
      } else {
        _fusSetMsg('状态空间拒绝启动: '+((j&&j.err)||('HTTP '+r.status)));
      }
      return j;
    }catch(e){ _fusSetMsg('提交失败: '+String((e&&e.message)||e)); return null; }
    finally{ FUSION.oneBusy=false; renderFusionPanel(); }
  }
  function startFusionRun(){
    if(!IS_STATE_PAGE) return 'not_state_page';
    if((FUSION.job&&FUSION.job.running) || (window.__SS_RUNTIME_UI&&window.__SS_RUNTIME_UI.teacher_running)) return 'running';
    if(typeof window.__FUSION_READ_UI==='function') window.__FUSION_READ_UI();
    FUSION.active=false;
    FUSION.session='fus_'+Date.now().toString(36);
    _fusSavePrefs();
    /* 7盘完整运行: 规则模式也走正常运行时的 YOLO 环前/环后检测; 固定位姿已知, 检测后不等 plan/IK */
    const body={fusion:true, fusion_mode:FUSION.mode, gate:FUSION.gate,
                model_per_tray:FUSION.model_per_tray, max_trays:7, max_steps:420, task:'fusion_state', session:FUSION.session, vision_timeout:1800};
    _fusSetMsg('提交状态空间 7 盘融合 · 模式 '+FUSION.mode+' · 每盘策略拍 '+FUSION.model_per_tray+' · 门限 左'+FUSION.gate.left_mm+'mm/右'+FUSION.gate.right_mm+'mm/最少'+FUSION.gate.min_placed+'件/限时'+FUSION.gate.timeout_s+'s …');
    fetch('/space/state-space/runtime/flow',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
      .then(r=>r.json()).then(j=>{
        if(j&&j.ok){ _fusSetMsg('状态空间已接管 7 盘融合 flow · job#'+(j.job_id||'')+' · 等待后端下发动作'); setTimeout(refreshFusionRuntime,800); }
        else { _fusSetMsg('状态空间拒绝启动: '+((j&&j.err)||'unknown')); }
      }).catch(e=>_fusSetMsg('提交失败: '+String((e&&e.message)||e)));
    renderFusionPanel();
    return 'submitted_backend';
  }
  window.__FUSION_ONE=runFusionOne;
  window.__FUSION_START=startFusionRun;
  window.__FUSION_GATE=fusionGateEval;
  window.__FUSION_SAVE_PREFS=_fusSavePrefs;
  window.__START_FUSION_RUN=startFusionRun;
  window.__STATE_GET=function(){ return STATE; };
  window.__TEACHER_STATUS = window.__TEACHER_STATUS || {phase:'idle',proc:0,action:'',alt:'',round:1,trayNo:1,on:false,ts:0};
  function setTS(o){ const st=window.__TEACHER_STATUS; Object.assign(st, o||{}); st.ts=Date.now(); }
  function teacherUI(on){
    if(!btnT) return;
    btnT.textContent = on ? '停止教师' : '教师';
    btnT.style.borderColor = on ? '#b91c1c' : '#0f766e';
    btnT.style.color = on ? '#b91c1c' : '#0f766e';
    btnT.style.opacity = '';
    btnT.title = on ? '点击停止教师循环' : (IS_M900 ? '教师: 点击启动 4 盘红 → 2 盘绿 → 1 盘黄（共 7 盘），前 6 盘满盘自动换到红车右侧，第 7 盘黄盘装满后停止' : '教师: 点击启动 4 盘绿 → 2 盘红 → 1 盘黄（共 7 盘），前 6 盘满盘自动换到红车右侧，第 7 盘黄盘装满后停止');
  }
  function stopTeacher(){
    window.__TEACHER_LOCAL_MODE=false;
    try{ FUSION.active=false; }catch(e){}
    if(STATE) STATE.on = false;
    clearState();
    try{ localStorage.removeItem(RESUME_KEY); }catch(e){}
    stopLoads();
    try{ recStopFlush(); }catch(e){}
    teacherUI(false);
    setTS({phase:'idle',proc:0,action:'教师已停止',on:false});
    tui('👩‍🏫 教师已停止');
  }
  function readState(){ try{ const o = JSON.parse(localStorage.getItem(KEY) || 'null'); return (o && o.on) ? o : null; }catch(e){ return null; } }
  function saveState(){ try{ if(STATE && STATE.on) localStorage.setItem(KEY, JSON.stringify(STATE)); else localStorage.removeItem(KEY); }catch(e){} }
  function clearState(){ try{ localStorage.removeItem(KEY); }catch(e){} }
  function tui(t){ try{ statEl.textContent = t; }catch(e){} }
  function stopLoads(){
    try{ if(REDLOAD && REDLOAD.on){ REDLOAD.tok++; REDLOAD.on = false; } }catch(e){}
    try{ if(FLIPLOAD && FLIPLOAD.on){ FLIPLOAD.tok++; FLIPLOAD.on = false; } }catch(e){}
  }
  /* ── 教师轨迹记录: 仅动作阶段 (REDLOAD/FLIPLOAD.on) 采样 224 顶视真帧 + 双侧 q/tcp/grip ── */
  let REC_BUF=[], REC_TIMER=null, REC_BUSY=false, REC_FORCE=false;
  async function recFlush(){
    if(REC_BUSY || !REC_BUF.length) return;
    REC_BUSY=true;
    try{
      while(REC_BUF.length){
        const batch = REC_BUF.splice(0, 10);
        try{
          const r = await fetch('/space/tray/scene/teacher_record', {method:'POST', headers:{'Content-Type':'application/json'},
            body:JSON.stringify({samples:batch})});
          if(!r.ok) throw new Error('HTTP '+r.status);
        }catch(e){
          REC_BUF = batch.concat(REC_BUF);
          console.warn('[teacher] record flush err', e);
          break;
        }
      }
    } finally { REC_BUSY=false; }
  }
  function _recCorrSnap(){
    const out={};
    try{
      const states=window.__FUTURE_CORR_STATES||{};
      ['R','L'].forEach(sd=>{
        const st=states[sd];
        if(!st || !Array.isArray(st.pts) || st.pts.length<2) return;
        const pts=st.pts, n=pts.length, step=Math.max(1, Math.ceil(n/32));
        const samp=[];
        for(let i=0;i<n;i+=step){
          const p=pts[i]; samp.push([Math.round(p[0]*10)/10, Math.round(p[1]*10)/10, Math.round(p[2]*10)/10]);
        }
        const lp=pts[n-1];
        if(samp.length && (n-1)%step!==0) samp.push([Math.round(lp[0]*10)/10, Math.round(lp[1]*10)/10, Math.round(lp[2]*10)/10]);
        out[sd]={corridor_id:st.corridor_id||null, n:n,
          total_mm:Math.round((st.total||0)*10)/10,
          progress_mm:Math.round((st.progress||0)*10)/10,
          truncated:!!st.truncated, cut_mm:st.truncated_cut_mm||null,
          hidden:!!st.hidden, pts:samp};
      });
    }catch(e){}
    return out;
  }
  function _recSafetySnap(){
    const out={};
    try{ const st=window.__SAFETY_STATUS?window.__SAFETY_STATUS():null; if(st) out.safety=st; }catch(e){}
    try{ const op=window.__OPERATOR_STATUS?window.__OPERATOR_STATUS():null;
      if(op) out.operator={phase:op.phase, y:op.y, latch:!!op.latch, alarm_l:!!op.alarm_l,
        corr_seen:!!op.corr_seen, stop_seen:!!op.stop_seen, left_safe_stop:op.left_safe_stop||null}; }catch(e){}
    return out;
  }
  function recTick(){
    if(!((STATE && STATE.on) || REC_FORCE)) return;
    if(!(REDLOAD.on || FLIPLOAD.on)) return;
    if(!window.__S || typeof window.__S.armQ!=='function') return;
    const qR=window.__S.armQ('R'), qL=window.__S.armQ('L');
    const tR=window.__S.armTcp('R'), tL=window.__S.armTcp('L');
    if(!qR || !qL) return;
    let img=null;
    try{ img=window.__S.viewFrame('top',224,224); }catch(e){}
    if(typeof img!=='string' || !img.startsWith('data:')) return;
    const ss=_recSafetySnap();
    REC_BUF.push({ep:(STATE&&STATE.ep)||1, ts:Date.now()/1000,
      R:{q:qR, tcp:tR, grip:((window.__SCENE_GRIP||{}).R)||0},
      L:{q:qL, tcp:tL, grip:((window.__SCENE_GRIP||{}).L)||0},
      corr:_recCorrSnap(), safety:ss.safety||null, operator:ss.operator||null, img:img});
    if(REC_BUF.length>=10) recFlush();
  }
  function recStart(){ if(!REC_TIMER) REC_TIMER=setInterval(()=>{ try{ recTick(); }catch(e){} }, 350); }
  function recStop(){ if(REC_TIMER){ clearInterval(REC_TIMER); REC_TIMER=null; } }
  async function recStopFlush(){ recStop(); await recFlush(); }
  window.__TEACHER_REC = { start:()=>{ REC_FORCE=true; recStart(); },
    stop:async()=>{ REC_FORCE=false; await recStopFlush(); },
    flush:recFlush, state:()=>({buf:REC_BUF.length, on:!!REC_TIMER, state:STATE}) };
  async function waitPlan(timeoutMs){
    const t0 = performance.now();
    while(performance.now() - t0 < timeoutMs){
      if(!STATE || !STATE.on) return false;
      if(PLAN_RUN && PLAN_RUN_IK) return true;
      const st = (statEl.textContent || '');
      if(performance.now() - t0 > 4000 && /失败|没生成计划|计划不可用|方盘已空|不满足|没有可取件/.test(st)) return false;
      await sleep(300);
    }
    return false;
  }
  async function doVision(round, label){
    tui('👩‍🏫 教师 第' + round + '轮 · ' + label + ' …');
    PLAN_RUN = null; PLAN_RUN_IK = null;
    runVision();
    const ok = await waitPlan(60000);
    if(!STATE || !STATE.on) return false;
    tui('👩‍🏫 教师 第' + round + '轮 · ' + label + (ok ? ' 完成，计划已冻结' : ' 未生成计划'));
    return ok;
  }
  async function doLoad(round, label, fn, R){
    tui('👩‍🏫 教师 第' + round + '轮 · ' + label + ' …');
    let tl = 0;
    try{ tl = parseInt(localStorage.getItem('zmax_teacher_limit_v1') || '0', 10) || 0; }catch(e){}
    const o={}; if(tl>0) o.limit=tl;
    if(/翻面/.test(String(label||''))){
      try{ const fs=String(localStorage.getItem('zmax_teacher_flip_side_v1')||'').toUpperCase(); if(fs) o.side=fs; }catch(e){}
    }
    try{ await ((tl > 0 || o.side) ? fn(o) : fn()); }catch(e){ console.warn('[teacher] ' + label + ' error', e); }
    await sleep(400);
    if(!STATE || !STATE.on) return false;
    if(R && R.err) console.warn('[teacher] ' + label + ' err', R.err);
    tui('👩‍🏫 教师 第' + round + '轮 · ' + label + ' 完成');
    return true;
  }
  function _trayBusyFull(){
    try{
      const sp=D.tray.spec, occ=trayOccupancy(), o=occ['R']||occ['L'];
      if(!sp||!o) return false;
      return o.busy >= sp.nX*sp.nY;
    }catch(e){ return false; }
  }
  async function runTraySwap(){
    /* 教师模式 tray 装满后:
       ① 满 tray 自动移到红车顶部右侧空位 (世界 y=+550, 原 L 侧已删的垛位);
       ② 再从红车左侧备料垛 (世界 y=-50, stacks.R) 取最上层 1 只空 tray 换到黄桌桌面中心.
       换 tray 盘时操作女工接近一次并多停留 → 左臂规划到的安全通道被截断成一小段,
       左臂走到截断尽头等待, 女工离开后恢复完整通道再继续; 右臂不受影响. */
    try{
      const full=TRAYBY_ID['R_tray1']||TRAYBY_ID['L_tray1'];
      if(!full || !CART3) return false;
      const supply=CART3.stacks&&CART3.stacks.R;
      if(!supply || !supply.length){
        statEl.textContent='教师 tray 已满，但红车左侧无空 tray 可换';
        return false;
      }
      try{
        if(typeof window.__OPERATOR_ON_TRAY_SWAP==='function'){
          window.__OPERATOR_ON_TRAY_SWAP('tray_swap');
        }
      }catch(e){}
      const deskObj=TRAYS.find(x=>x.group===full)||TRAYS[0];
      const TT=(deskObj&&deskObj.size&&deskObj.size[2])||10;
      const home=(deskObj&&deskObj.pos)?deskObj.pos.slice():[530,250,5];
      const slotL=CART3.stacks.L||[];
      const target=[CART3.pos[0], CART3.pos[1]+300, TT/2+slotL.length*TT];
      const fresh=supply.pop();
      CART3.trays.R=supply.length?supply[supply.length-1]:null;
      statEl.textContent='教师 tray 已满 → 满 tray 移到红车顶部右侧空位 …';
      await flyMoves([{g:full, to:target, noKids:false, hw:[280,200], dz:0, tol:10}], 900);
      try{ adoptKids(full,[280,200],0,10); }catch(e){}
      full.userData.role='cartTray'; full.userData.cart=CART3; full.userData.cy=-300; full.userData.stack='fullTray';
      if(!CART3.stacks.L) CART3.stacks.L=[];
      CART3.stacks.L.push(full);
      if(CART3.trays) CART3.trays.L=full;
      statEl.textContent='满 tray 已到红车右侧空位 → 左侧空 tray 换到黄桌 …';
      await flyMoves([{g:fresh, to:home, noKids:true, hw:[280,200], dz:0, tol:10}], 900);
      fresh.rotation.set(0,0,(typeof TROT==='number'?TROT:0));
      fresh.userData.home=[home[0],home[1],home[2]]; fresh.userData.role='deskTray'; fresh.userData.cart=null;
      fresh.visible=true;
      TRAYBY_ID['R_tray1']=fresh; TRAYBY_ID['L_tray1']=fresh;
      if(deskObj){ deskObj.group=fresh; deskObj.pos=home; }
      Object.keys(TRAY_IDX).forEach(function(k){ if(TRAY_IDX[k]===full) delete TRAY_IDX[k]; });
      try{ TRAY_IDX[home.map(v=>Math.round(v*10)/10).join('|')]=fresh; }catch(e){}
      ORIG_TRAY={R:fresh,L:fresh};
      try{ refreshCnt(); }catch(e){}
      statEl.textContent='✓ 教师换 tray: 满盘 → 红车右侧空位; 红车左侧空 tray → 黄桌 (左垛 '+CART3.stacks.R.length+' 层, 右垛 '+CART3.stacks.L.length+' 层)';
      return true;
    }catch(e){
      console.warn('[teacher] tray swap error', e);
      statEl.textContent='教师换 tray 失败: '+((e&&e.message)||e);
      return false;
    }
  }

  /* 教师黄色阶段: 红色阶段结束 → 把灰桌 2 个盘位 G_tab0/G_tab1 与
     右臂方向架子车 R 最后面那摞黄色拉环满盘 (x=-1210, y=-500) 的两只顶层盘互换,
     并把这两个盘位登记为 ring='yellow' (之后 graySwapPlan 会自动从 R 车黄摞补黄盘). */
  async function prepareYellowPans(){
    /* 灰桌只剩中间两盘: 黄色阶段同样把中间两盘换成 R 车黄摞顶层满盘 (2×12=24 件); 24/30 时再调用一次补盘 */
    return await prepareSourcePans('yellow', {label:'教师黄色阶段准备'});
  }
  window.__runTraySwap=runTraySwap;
  window.__trayBusyFull=_trayBusyFull;
  window.__PREP_YELLOW=prepareYellowPans;
  async function teacherLoop(){
    if(RUNNING) return;
    RUNNING = true;
    if(btnT) btnT.style.opacity = '.55';
    try{
      while(STATE && STATE.on){
        const round = Number(STATE.round) || 1;
        const step = Number(STATE.step) || 0;
        if(step === 0){
          setTS({phase:'vision',proc:0,action:'① 取方盘 · 视觉引导',alt:FIRST_KIND,round:round,on:true});
          await doVision(round, '① 视觉引导');
          if(!STATE || !STATE.on) break;
          STATE.step = 1; STATE.alt = FIRST_KIND; saveState();
        } else if(step === 1){
          let seq = 0, stoppedNoPiece = false, swappedAny = 0, stopWhy = '';
          const PLAN=TEACHER_PLAN;
          while(STATE && STATE.on && seq < 64){
            let done=Math.max(0,Math.min(7,Number(STATE.traysDone)||0));
            if(done>=7){ stoppedNoPiece=true; stopWhy='已满 7 盘'; setTS({phase:'done',proc:4,action:'⑤ 完成 · 7 盘 210 件',on:false}); break; }
            let kind=PLAN[done];
            { const _tr=trayActiveRing(); if(_tr && _tr!=='mixed' && _tr!==kind) kind=_tr; }
            const cname=(kind==='red'?'红色':(kind==='green'?'绿色':'黄色'));
            if(_trayBusyFull()){
              /* 第 7 盘（最后一盘黄色）装满即停, 不再换盘 (红车右侧只备 6 只满盘位, 左车也无第 7 只空盘) */
              if(done>=6){
                setTS({phase:'done',proc:4,action:'⑤ 完成 · 第 7 盘黄色满盘',alt:'yellow',trayNo:7,on:false});
                await recStopFlush();
                tui('👩‍🏫 教师完成 7 盘（'+(IS_M900?'红4 / 绿2 / 黄1':'绿4 / 红2 / 黄1')+'）· 第 7 盘黄色拉环 tray 已装满 → 停止教师循环');
                STATE.on=false; clearState(); teacherUI(false);
                stoppedNoPiece=true; stopWhy='已完成 7 盘（第 7 盘黄色满盘留在黄桌）'; break;
              }
              const nextDone=done+1;
              tui('👩‍🏫 教师 第' + round + '轮 · 第' + nextDone + '盘(' + cname + '拉环)装满 → 满盘移红车右侧空位, 左侧空 tray 换黄桌 …');
              setTS({phase:'traySwap',proc:3,action:'④ 换盘 · 满盘叠放 / 空 tray 补位',alt:kind,trayNo:nextDone,on:true});
              const sw = await runTraySwap();
              if(!STATE || !STATE.on) break;
              if(!sw){
                tui('👩‍🏫 教师 第' + round + '轮 · tray 已满但红车左侧无空 tray → 结束');
                stoppedNoPiece = true; stopWhy='满 tray 但红车左侧无空 tray'; break;
              }
              if(STATE){ STATE.traysDone=nextDone; STATE.yellowReady=false; STATE.yellowRefillDone=false; saveState(); }
              setTS({phase:'pick',proc:1,action:'② 上料 · 准备第'+(nextDone+1)+'盘',alt:PLAN[nextDone]||'green',trayNo:nextDone+1,on:true});
              seq = 0; await sleep(450); continue;
            }
            if(kind==='yellow' && !STATE.yellowReady){
              tui('👩‍🏫 教师 第' + round + '轮 · 第7盘(黄色拉环) → 把 R 车黄摞满盘换到灰桌两位 …');
              setTS({phase:'prepYellow',proc:3,action:'④ 换盘 · 黄盘上桌 / 双臂换薄片夹',alt:'yellow',trayNo:7,on:true});
              const py=await prepareYellowPans();
              if(!STATE || !STATE.on) break;
              if(!py){ stoppedNoPiece=true; stopWhy='黄色满盘准备失败: '+(statEl.textContent||''); tui('👩‍🏫 教师 · 黄色拉环满盘准备失败 → 结束'); break; }
              STATE.yellowReady=true; STATE.yellowRefillDone=false; saveState(); }
            /* 黄色拉环首批 2 盘只够 24 件; 到 24/30 再补一次黄盘, 才能装满 30 槽 */
            if(kind==='yellow' && STATE.yellowReady && !STATE.yellowRefillDone && !_trayBusyFull()){
              try{
                const occ=trayOccupancy(); const o=occ['R']||occ['L']||{};
                if(Number(o.busy||0)>=24){
                  tui('👩‍🏫 教师 第' + round + '轮 · 黄色第 2 批黄盘补充 (首批到 24/30，再换入 2 只黄盘) …');
                  setTS({phase:'prepYellow',proc:3,action:'④ 换盘 · 黄色第2批黄盘补充',alt:'yellow',trayNo:7,on:true});
                  const py2=await prepareYellowPans();
                  if(!STATE || !STATE.on) break;
                  STATE.yellowRefillDone=true; saveState();
                  if(!py2){ stoppedNoPiece=true; stopWhy='黄色第2批满盘准备失败: '+(statEl.textContent||''); tui('👩‍🏫 教师 · 黄色第2批黄盘准备失败 → 结束'); break; }
                }
              }catch(e){ console.warn('[teacher] yellow refill error', e); }
            }
            try{ await ensureSourcePans(kind); }catch(e){ console.warn('[teacher] ensureSourcePans', e); }
            const r4=!!(ARMS.R && ARMS.R.ee4), l4=!!(ARMS.L && ARMS.L.ee4);
            const title = (kind==='green')
              ? '吸绿色拉环 → 翻转电机翻面 180° → 放 tray（右单吸盘会 flipS 1件 · 左 ee4 4吸盘会 flipN 前后双叉 4件分2对翻）'
              : (kind==='yellow'
                ? '吸取黄色拉环（带散热片顶面不可吸）→ 先换薄片夹爪 → 两侧夹模块两侧 → 直接放 tray（不翻面）'
                : ('吸取' + cname + '拉环 → 直接放 tray（'+(r4?'右4吸盘取4件':'右单吸盘取1件')+' · '+(l4?'左4吸盘取4件':'左单吸盘取1件')+'，不翻面）'));
            tui('👩‍🏫 教师 第' + round + '轮 · 第' + (done+1) + '盘' + cname + ' · 第' + (seq+1) + '次 · ' + title + ' …');
            setTS({phase:'pick',proc:1,action:'② 上料 · 第'+(done+1)+'盘'+cname+'拉环 · 第'+(seq+1)+'拍'+(kind==='green'?' · 翻面':(kind==='yellow'?' · 薄片夹':' · 直入')),alt:kind,trayNo:done+1,on:true});
            const ok = (IS_STATE_PAGE && FUSION.active)
              ? await fusionStep(kind,{done:done, seq:seq, round:round})
              : await runAltPiece(kind);
            if(!STATE || !STATE.on) break;
            if(!ok){
              stoppedNoPiece = true;
              stopWhy = cname+'拉环无可取件/无空槽'+(window.__LAST_LOAD_ERR?(' · '+window.__LAST_LOAD_ERR):'');
              tui('👩‍🏫 教师 第' + round + '轮 · 结束（'+cname+'拉环无可取件 / 无空槽）…');
              break;
            }
            STATE.alt = kind; saveState();
            seq++;
            await sleep(350);
            /* 单侧方盘先空 (如左手4吸盘 3 批清空、右手单吸盘还在上料) → 立即换走这只空盘,
               取架顶同色满盘放回灰桌, 让该侧继续上料; 不必等另一侧也空。 */
            try{
              const GPm = graySwapPlan(kind);
              if(GPm.empty.length && STATE && STATE.on){
                tui('👩‍🏫 教师 第' + round + '轮 · 方盘已空 → 自动换盘 ('+GPm.empty.length+' 只空盘) → 继续上料 …');
                setTS({phase:'panSwap',proc:3,action:'④ 换盘 · 空方盘换满方盘',alt:kind,trayNo:done+1,on:true});
                await runHandover({ring:kind});
                swappedAny += GPm.empty.length;
                setTS({phase:'pick',proc:1,action:'② 上料 · 换盘完成，继续上料',alt:kind,trayNo:done+1,on:true});
                await sleep(500);
                try{ refreshCnt(); }catch(e){}
              }
            }catch(e){ console.warn('[teacher] mid handover error', e); }
          }
          if(!STATE || !STATE.on) break;
          if(stoppedNoPiece){
            STATE.on=false; clearState(); teacherUI(false);
            setTS({phase:(/7 盘/.test(stopWhy||'')?'done':'stopped'),proc:(/7 盘/.test(stopWhy||'')?4:0),action:'教师循环结束'+(stopWhy?(' · '+stopWhy):''),on:false});
            window.__TEACHER_LAST_STOP = stopWhy || '';
            tui('👩‍🏫 教师循环结束（'+(stopWhy || '达到 7 盘或无可取件')+'）');
            break;
          }
          await recStopFlush();
          /* 方盘空 → 自动从两侧 ③换盘 (空盘上架 / 架顶满盘落灰桌); 不再 location.reload() 自动刷新 */
          let swapped = swappedAny;
          try{
            const GP = graySwapPlan((STATE&&STATE.alt)||undefined);
            swapped += GP.empty.length;
            if(GP.empty.length > 0){
              tui('👩‍🏫 教师 第' + round + '轮 · 方盘已空 → 自动从两侧换盘 ('+GP.empty.length+' 只空盘) …');
              setTS({phase:'panSwap',proc:3,action:'④ 换盘 · 空方盘换满方盘',alt:STATE?STATE.alt:FIRST_KIND,on:true});
              await runHandover({ring:(STATE&&STATE.alt)||undefined});
              await sleep(600);
            }
          }catch(e){
            console.warn('[teacher] auto handover error', e);
          }
          if(!STATE || !STATE.on) break;
          STATE.step = 0; STATE.round = round + 1; STATE.alt = FIRST_KIND;
          STATE.ep = (Number(STATE.ep) || Date.now()) + 1; saveState();
          if(swapped > 0){
            tui('👩‍🏫 教师 第' + round + '轮 · 已自动换盘，继续第' + (round + 1) + '轮（不刷新页面）…');
            await sleep(600);
          } else {
            tui('👩‍🏫 教师 第' + round + '轮 · 结束：无可换满盘/仍有件，停止教师循环');
            STATE.on = false; clearState(); teacherUI(false);
            break;
          }
        } else {
          STATE.step = 0; STATE.alt = FIRST_KIND; saveState();
        }
      }
    }catch(e){
      console.warn('[teacher] loop error', e);
      if(STATE) STATE.on = false;
      clearState();
      teacherUI(false);
      setTS({phase:'error',proc:0,action:'教师异常 · '+((e && e.message) || e),on:false});
      tui('👩‍🏫 教师循环异常: ' + ((e && e.message) || e));
    }finally{
      RUNNING = false;
      window.__TEACHER_LOCAL_MODE=false;
      try{ if(IS_STATE_PAGE){ FUSION.active=false; renderFusionPanel(); } }catch(e){}
      if(btnT) btnT.style.opacity = '';
    }
  }
  /* ── 学生迭代学习: 学一点 → 动作演示 → 再学一点 → 再动作, 直到再点「停止学生」 ── */
  const STUDENT_LOOP={on:false, tok:0, round:0, hist:[], busy:false};
  window.__LOSS_STATUS=null;
  function drawLossChart(st){
    const cv=document.getElementById('lossCanvas'); if(!cv) return;
    const W=640,H=380;
    if(cv.width!==W) cv.width=W;
    if(cv.height!==H) cv.height=H;
    const ctx=cv.getContext('2d'); ctx.clearRect(0,0,W,H);
    const lc=(st&&Array.isArray(st.left_curve))?st.left_curve:[];
    const rc=(st&&Array.isArray(st.right_curve))?st.right_curve:[];
    const plots=[
      {data:lc,color:'#7c3aed',label:'左 SmolVLA action loss（全部轮次）',fmt:v=>v.toFixed(4),x:78,y:30,w:W-96,h:132,win:4},
      {data:rc,color:'#0b7f8b',label:'右 INTACT LoRA loss（全部轮次）',fmt:v=>v.toFixed(5),x:78,y:212,w:W-96,h:132,win:3}
    ];
    ctx.fillStyle='#0f172a'; ctx.font='600 15px system-ui'; ctx.textAlign='left';
    ctx.fillText('累计 '+((st&&st.round)||STUDENT_LOOP.round||'?')+' 轮 · 细线=每 epoch loss · 粗线=滑动平均', 12, 15);
    plots.forEach((p,pi)=>{
      ctx.fillStyle='#f8fafc'; ctx.fillRect(p.x,p.y,p.w,p.h);
      ctx.strokeStyle='#e2e8f0'; ctx.lineWidth=1; ctx.strokeRect(p.x,p.y,p.w,p.h);
      ctx.fillStyle=p.color; ctx.font='600 19px system-ui'; ctx.textAlign='left';
      ctx.fillText(p.label, 12, p.y-7);
      const d=p.data.map((k,i)=>({round:Number(k.round||1),ep:Number(k.ep||0),loss:Number(k.loss),i:i}))
        .filter(k=>isFinite(k.loss));
      if(!d.length){
        ctx.fillStyle='#94a3b8'; ctx.font='18px system-ui';
        ctx.fillText(pi===0?'等待左臂训练...':'等待右臂训练...', p.x+20, p.y+p.h/2+6);
        return;
      }
      let mn=Math.min.apply(null,d.map(k=>k.loss)), mx=Math.max.apply(null,d.map(k=>k.loss));
      if(mx-mn<1e-9){ const pad=Math.max(1e-6,Math.abs(mx)*0.05+1e-6); mn-=pad; mx+=pad; }
      const X=i=>p.x+(d.length===1?p.w/2:i/Math.max(1,d.length-1)*p.w);
      const Y=v=>p.y+p.h-(v-mn)/Math.max(1e-12,mx-mn)*p.h;
      ctx.strokeStyle='#edf2f7'; ctx.lineWidth=1; ctx.font='15px ui-monospace,monospace'; ctx.textAlign='right';
      for(let k=0;k<=2;k++){
        const yy=p.y+p.h*k/2;
        ctx.beginPath(); ctx.moveTo(p.x,yy); ctx.lineTo(p.x+p.w,yy); ctx.stroke();
        ctx.fillStyle='#64748b';
        ctx.fillText(p.fmt(mx+(mn-mx)*k/2), p.x-6, yy+5);
      }
      // 轮次分界线 + 底部 R 标签
      const roundSpans=[];
      d.forEach((k,i)=>{
        if(!roundSpans.length || roundSpans[roundSpans.length-1].round!==k.round)
          roundSpans.push({round:k.round,i0:i,i1:i});
        else roundSpans[roundSpans.length-1].i1=i;
      });
      ctx.textAlign='center'; ctx.font='600 13px ui-monospace,monospace';
      roundSpans.forEach((sp,ri)=>{
        if(ri>0){
          const bx=X(sp.i0)-((X(sp.i0)-X(sp.i0-1))/2);
          ctx.save(); ctx.strokeStyle='#cbd5e1'; ctx.lineWidth=1; ctx.setLineDash([4,4]);
          ctx.beginPath(); ctx.moveTo(bx,p.y); ctx.lineTo(bx,p.y+p.h); ctx.stroke(); ctx.restore();
        }
        const cx=(X(sp.i0)+X(sp.i1))/2;
        ctx.fillStyle='#64748b';
        ctx.fillText('R'+sp.round, cx, p.y+p.h+15);
      });
      ctx.textAlign='left';
      // 原始每 epoch loss 细线 + 点
      ctx.strokeStyle=p.color; ctx.globalAlpha=.45; ctx.lineWidth=1.8; ctx.beginPath();
      d.forEach((k,i)=>{ const xx=X(i), yy=Y(k.loss); if(i===0) ctx.moveTo(xx,yy); else ctx.lineTo(xx,yy); });
      ctx.stroke();
      ctx.globalAlpha=.55; ctx.fillStyle=p.color;
      d.forEach((k,i)=>{ ctx.beginPath(); ctx.arc(X(i),Y(k.loss),2.8,0,Math.PI*2); ctx.fill(); });
      ctx.globalAlpha=1;
      // 滑动平均粗线（总体趋势）
      const sm=d.map((k,i)=>{
        const a=Math.max(0,i-(p.win-1)); let s=0,n=0;
        for(let j=a;j<=i;j++){ s+=d[j].loss; n++; }
        return {x:X(i), y:Y(s/Math.max(1,n))};
      });
      ctx.strokeStyle=p.color; ctx.lineWidth=3.5; ctx.beginPath();
      sm.forEach((k,i)=>{ if(i===0) ctx.moveTo(k.x,k.y); else ctx.lineTo(k.x,k.y); });
      ctx.stroke();
      const last=d[d.length-1];
      const txt='R'+last.round+' ep'+last.ep+'/'+((p.win===4)?12:8)+'  loss '+p.fmt(last.loss);
      ctx.font='600 16px ui-monospace,monospace';
      const tw=ctx.measureText(txt).width;
      const lx=p.x+p.w-Math.min(tw+14,p.w-12), ly=p.y+21;
      ctx.fillStyle='rgba(255,255,255,.9)'; ctx.fillRect(lx-4,ly-15,Math.min(tw+8,p.w)+4,22);
      ctx.fillStyle=p.color; ctx.fillText(txt,lx,ly);
    });
    const lm=document.getElementById('lossMeta'), rd=document.getElementById('lossRound');
    if(rd) rd.textContent='第'+((st&&st.round)||STUDENT_LOOP.round||'?')+'轮';
    const ll=lc.length?lc[lc.length-1]:null, rl=rc.length?rc[rc.length-1]:null;
    const lrounds=lc.length?Math.max.apply(null,lc.map(k=>Number(k.round||1))):0;
    const rrounds=rc.length?Math.max.apply(null,rc.map(k=>Number(k.round||1))):0;
    if(lm) lm.textContent='左 '+lrounds+'轮/'+lc.length+'点 最新 '+(ll?('R'+Number(ll.round||1)+' ep'+ll.ep+' loss '+Number(ll.loss).toFixed(5)+(ll.val_mm!=null?' val '+ll.val_mm+'mm':'')):'—')
      +' · 右 '+rrounds+'轮/'+rc.length+'点 最新 '+(rl?('R'+Number(rl.round||1)+' ep'+rl.ep+' loss '+Number(rl.loss).toFixed(5)+(rl.val_mae!=null?' val '+rl.val_mae+'°':'')):'—');
  }
  function studentUI(on){
    try{
      if(btnT) btnT.disabled=!!on;
      if(btnS){
        btnS.disabled=false;
        btnS.textContent=on?'停止学生':'学生';
        btnS.style.borderColor=on?'#dc2626':'#64748b';
        btnS.style.color=on?'#dc2626':'#64748b';
        btnS.title=on?'点击停止：学生迭代学习 + 动作演示':'学生: 停止教师 → 学一点(左SmolVLA/右INTACT) → 动作演示 → 再学一点 → 再动作';
      }
      const lp=document.getElementById('lossPanel');
      if(lp) lp.classList.toggle('on',!!on);
      if(on){ drawLossChart(window.__LOSS_STATUS||{round:STUDENT_LOOP.round||1}); }
    }catch(e){}
  }
  function stopStudentLoop(silent){
    STUDENT_LOOP.on=false; STUDENT_LOOP.tok++; STUDENT_LOOP.busy=false;
    try{ if(window.__SMOLVLA_STOP) window.__SMOLVLA_STOP(); }catch(e){}
    try{ if(window.__INTACT_STOP) window.__INTACT_STOP(); }catch(e){}
    studentUI(false);
    if(!silent) tui('🧑‍🎓 学生迭代循环已停止');
  }
  function _alive(tok){ return STUDENT_LOOP.on && STUDENT_LOOP.tok===tok; }
  async function waitStudentDone(tok, round){
    const t0=performance.now();
    while(performance.now()-t0 < 420000){
      if(!_alive(tok)) throw new Error('__STUDENT_STOP__');
      const rr=await fetch('/space/tray/scene/student_status');
      const s=await rr.json();
      if(!s || !s.ok) throw new Error('student_status 失败');
      window.__LOSS_STATUS=s;
      drawLossChart(s);
      const st=s.state||'idle';
      if(st==='running'){
        STUDENT_LOOP.busy=true;
        tui('🧑‍🎓 第'+round+'轮 学习中 · '+String(s.stage||'')+' · '+String(s.msg||''));
        await sleep(1100); continue;
      }
      STUDENT_LOOP.busy=false;
      if(st==='done') return s;
      if(st==='error') throw new Error(String(s.msg||s.error||'学习失败'));
      await sleep(800);
    }
    throw new Error('等待学习超时');
  }
  async function studentLearn(){
    if(STUDENT_LOOP.on){ stopStudentLoop(); return; }
    const wasOn = !!(STATE && STATE.on);
    if(wasOn){ STATE.on=false; clearState(); STATE=null; stopLoads(); }
    REC_FORCE=false;
    await recStopFlush();
    try{ if(window.__SMOLVLA_STOP) window.__SMOLVLA_STOP(); }catch(e){}
    try{ if(window.__INTACT_STOP) window.__INTACT_STOP(); }catch(e){}
    let lastRound=0;
    try{
      const r0=await fetch('/space/tray/scene/student_status');
      const s0=await r0.json();
      if(s0 && s0.ok){
        lastRound=Math.max(lastRound, Number(s0.last_round||0), Number(s0.round||0));
        [s0.left_curve,s0.right_curve,s0.rounds].forEach(arr=>{
          if(Array.isArray(arr)) arr.forEach(it=>{ lastRound=Math.max(lastRound, Number((it&&it.round)||0)); });
        });
        window.__LOSS_STATUS=s0;
      }
    }catch(e){}
    STUDENT_LOOP.on=true; STUDENT_LOOP.tok++; STUDENT_LOOP.round=lastRound; STUDENT_LOOP.hist=[]; STUDENT_LOOP.busy=false;
    const tok=STUDENT_LOOP.tok;
    studentUI(true);
    tui('🧑‍🎓 学生迭代学习启动：学一点 → 左SmolVLA/右INTACT 动作演示 → 再学一点 → 再动作 …（再点「停止学生」可停）');
    try{
      while(_alive(tok)){
        const round=++STUDENT_LOOP.round;
        tui('🧑‍🎓 第'+round+'轮：根据教师轨迹学一点（左 SmolVLA / 右 INTACT 分别学习）…');
        const r=await fetch('/space/tray/scene/student_learn',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({left_epochs:12, right_epochs:8, max_samples:1500, round:round})});
        const j=await r.json();
        if(!j || !j.ok) throw new Error((j&&(j.err||j.msg))||'无法启动学习');
        const s=await waitStudentDone(tok, round);
        if(!_alive(tok)) break;
        const L=s.left||{}, R=s.right||{};
        const lb=(L.before||{}).first_tcp_err_mm, la=(L.after||{}).first_tcp_err_mm;
        const rb=(R.before||{}).mae_deg, ra=(R.after||{}).mae_deg;
        const lm=(lb!=null&&la!=null)?('左SmolVLA '+lb+'→'+la+'mm '+(L.saved?'已更新':'未覆盖')):'左SmolVLA 未学习';
        const rm=(rb!=null&&ra!=null)?('右INTACT '+rb+'→'+ra+'° '+(R.saved?'已更新':'未覆盖')):'右INTACT 未学习';
        STUDENT_LOOP.hist.push({round:round, left_before:lb, left_after:la, right_before:rb, right_after:ra,
          left_saved:!!L.saved, right_saved:!!R.saved, saved:!!(L.saved&&R.saved)});
        window.__STUDENT_LOOP_STATE=STUDENT_LOOP;
        tui('🧑‍🎓 第'+round+'轮 学完：'+lm+' · '+rm+' → 执行完整闭环（②上料 → ⑦上料翻面）…');
        await sleep(400);
        if(!_alive(tok)) break;
        let actionErr='', cyc=null;
        try{
          if(window.__STUDENT_FULL_CYCLE){
            cyc=await window.__STUDENT_FULL_CYCLE({limit:1});
            const rec=STUDENT_LOOP.hist[STUDENT_LOOP.hist.length-1];
            if(rec) rec.cycle=cyc;
            try{ localStorage.setItem('zmax_student_cycle_last_v1', JSON.stringify(cyc)); }catch(e){}
          } else {
            try{ window.__S.resetArm('L'); window.__S.resetArm('R'); }catch(e){}
            await sleep(200);
            if(window.__SMOLVLA_DRIVE) await window.__SMOLVLA_DRIVE('L',{steps:2,dur_ms:800,noAlign:true});
            if(window.__INTACT_DRIVE) await window.__INTACT_DRIVE('R',{steps:1,dur_ms:900,noAlign:true});
            try{ window.__S.resetArm('L'); window.__S.resetArm('R'); }catch(e){}
          }
        }catch(e){ actionErr=' '+String((e&&e.message)||e); }
        if(!_alive(tok)) break;
        const h0=STUDENT_LOOP.hist[0]||{};
        const l0=(h0.left_before!=null)?h0.left_before:lb, r0=(h0.right_before!=null)?h0.right_before:rb;
        let cycTxt='';
        if(cyc && cyc.summary){
          const sm=cyc.summary;
          const parts=['red_L','red_R','flip_L','flip_R'].map(k=>{
            const s=(cyc.stages||{})[k]||{};
            return k+':'+(s.ok?'✓':'✗')+(s.endpoint_err_mm!=null?('('+s.endpoint_err_mm+'mm)'):'');
          });
          cycTxt=' · 完整闭环 成功率 '+(sm.success_rate!=null?Math.round(sm.success_rate*100):'?')+'%'
            +'（'+parts.join(' ')+'） 平均终点误差 '+(sm.endpoint_err_avg_mm!=null?sm.endpoint_err_avg_mm+'mm':'-');
        }
        tui('🧑‍🎓 第'+round+'轮完成'+(actionErr?(' (部分失败:'+actionErr+')'):'')+cycTxt
          +' · 累计 左 '+l0+'→'+la+'mm · 右 '+r0+'→'+ra+'° · 继续学下一轮…（点「停止学生」可停）');
        await sleep(1000);
      }
      studentUI(false);
    }catch(e){
      if(String((e&&e.message)||e)==='__STUDENT_STOP__'){ studentUI(false); return; }
      studentUI(false);
      STUDENT_LOOP.on=false; STUDENT_LOOP.tok++;
      tui('🧑‍🎓 学生循环失败: '+String((e&&e.message)||e));
    }
  }
  /* ── 状态空间训练接管: 场景页「教师 / INTACT 学习 / SmolVLA 学习」按钮只是触发条件, 流程/训练循环在 8888 后端 ── */
  function ssApplyRuntimeUI(j){
    try{
      /* 本地固定轨迹 teacherLoop 运行中: 不要用状态空间 runtime 的空状态覆盖教师 STATUS/按钮 */
      if(window.__TEACHER_LOCAL_MODE) return;
      const tj=(j&&j.teacher_job)||(j&&j.job)||{};
      const sj=(j&&j.student_job)||{};
      const isFusJob=/^fusion/i.test(String(tj.task||''));
      const tOn=!!(j && (j.teacher_running!=null ? j.teacher_running : tj.running));
      const sOn=!!(j && (j.student_running!=null ? j.student_running : sj.running));
      if(btnT){
        btnT.disabled=!!window.__SCENE_PASSIVE;
        btnT.textContent=tOn?(isFusJob?'停止融合':'停止教师'):'教师';
        btnT.style.borderColor=tOn?'#b91c1c':'#0f766e';
        btnT.style.color=tOn?'#b91c1c':'#0f766e';
        btnT.style.opacity='';
        btnT.title=tOn?(isFusJob?'状态空间融合流程运行中，点击停止':'点击停止状态空间教师循环'):'教师: 点击触发状态空间接管教师循环（4红→2绿→1黄 + 轨迹记录）';
      }
      if(btnS){
        btnS.disabled=!!window.__SCENE_PASSIVE;
        btnS.textContent=sOn?'停止学生':'学生';
        btnS.style.borderColor=sOn?'#dc2626':'#64748b';
        btnS.style.color=sOn?'#dc2626':'#64748b';
        btnS.title=sOn?'点击停止状态空间学生训练循环':'学生: 点击触发状态空间接管学生训练（自动学习+闭环演示+下一轮）';
      }
      const lp=document.getElementById('lossPanel');
      if(lp) lp.classList.toggle('on',sOn);
      const st=window.__TEACHER_STATUS||(window.__TEACHER_STATUS={phase:'idle',proc:0,action:'',alt:'',round:1,trayNo:1,on:false,ts:0});
      st.on=tOn; st.ts=Date.now();
      if(tOn){
        const lg=(tj.log&&tj.log.length)?String(tj.log[tj.log.length-1]).replace(/^\S+\s+/,''):'';
        st.phase=tj.phase||'running';
        st.action=(isFusJob?'状态空间融合 · ':'状态空间教师 · ')+(tj.phase||'')+(lg?(' · '+lg):'');
        st.round=1; st.trayNo=Number(tj.trays_done||0)+1;
      } else if(String(st.action||'').indexOf('状态空间')>=0){
        st.phase='idle'; st.action=isFusJob?'融合流程已停止':'教师已停止';
      }
      if(typeof STUDENT_LOOP!=='undefined' && STUDENT_LOOP){
        STUDENT_LOOP.on=sOn;
        if(sOn && (sj.round||sj.rounds_done)) STUDENT_LOOP.round=sj.round||sj.rounds_done;
      }
      window.__SS_RUNTIME_UI={teacher_running:tOn, student_running:sOn, ts:Date.now()};
    }catch(e){}
  }
  async function ssPollRuntime(){
    try{
      const r=await fetch('/space/state-space/runtime',{cache:'no-store'});
      const j=await r.json();
      ssApplyRuntimeUI(j);
      if(j && j.student_running){
        try{
          const r2=await fetch('/space/tray/scene/student_status?fast=1',{cache:'no-store'});
          const s=await r2.json();
          if(s && s.ok){ window.__LOSS_STATUS=s; try{ drawLossChart(s); }catch(e){} }
        }catch(e){}
      }
    }catch(e){}
  }
  async function ssTriggerTraining(mode){
    try{
      if(window.__SCENE_PASSIVE){
        tui('本页是副场景页（另一个场景页是执行页），请只保留一个 scene_marvin_900 页面');
        return null;
      }
      const r=await fetch('/space/state-space/runtime/trigger',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({mode:mode, op:'toggle', source:'scene_page', role:window.__SCENE_ROLE||'', client:window.__SCENE_CLIENT||''})});
      const j=await r.json();
      if(j && j.err) tui('状态空间训练: '+j.err);
      else if(j && j.msg) tui(j.msg);
      ssApplyRuntimeUI(j);
      if(j && j.student_running){ ssPollRuntime(); }
      return j;
    }catch(e){
      tui('状态空间训练触发失败: '+((e&&e.message)||e));
      return null;
    }
  }
  window.__SS_TRIGGER_TRAINING=ssTriggerTraining;
  window.__SS_APPLY_RUNTIME_UI=ssApplyRuntimeUI;
  window.__SS_POLL_RUNTIME=ssPollRuntime;
  if(btnT) btnT.onclick = () => { ssTriggerTraining('teacher'); };
  if(btnS) btnS.onclick = () => { ssTriggerTraining('student'); };
  setInterval(ssPollRuntime, 1000);
  setTimeout(ssPollRuntime, 300);
  window.__STUDENT_LOOP=STUDENT_LOOP;
  window.__STUDENT_START=studentLearn;
  window.__STUDENT_STOP=stopStudentLoop;
  window.__TEACHER_STOP=stopTeacher;
  function startTeacherLocal(opts){
    opts=opts||{};
    if(RUNNING || (STATE && STATE.on)) return 'running';
    stopLoads();
    window.__TEACHER_LOCAL_MODE=true;
    STATE={on:true, round:1, step:0, alt:FIRST_KIND, traysDone:0, yellowReady:false,
           yellowRefillDone:false, ep:Date.now(), mode:(opts.mode||'fixed_trajectory'), started_at:Date.now()};
    saveState();
    teacherUI(true);
    try{ if(window.__TEACHER_REC) window.__TEACHER_REC.start(); }catch(e){}
    setTS({phase:'vision',proc:0,action:'① 取方盘 · 视觉引导',alt:FIRST_KIND,round:1,trayNo:1,on:true});
    try{ localStorage.removeItem(RESUME_KEY); }catch(e){}
    teacherLoop();
    return 'started';
  }
  window.__START_TEACHER_LOCAL=startTeacherLocal;
  async function bootTeacher(){
    /* 页面刷新不再自动本地续跑; 只同步状态空间后台是否在跑 (状态空间持有流程状态) */
    try{ localStorage.removeItem(RESUME_KEY); }catch(e){}
    clearState(); STATE=null;
    teacherUI(false);
    studentUI(false);
    setTimeout(ssPollRuntime, 300);
  }
  teacherUI(false);
  studentUI(false);
  if(IS_STATE_PAGE){ try{ buildFusionPanel(); }catch(e){ console.warn('fusion panel', e); } }
  setTimeout(bootTeacher, 500);
})();
</script>
</body></html>
"""


def page_bytes(single_tray=False) -> bytes:
    """单/双 tray 盘场景共用同一页面模板; 页面按 URL 路径自动取对应 scene.json 并改标题。"""
    return SCENE_HTML.encode("utf-8")


def plan_bytes() -> bytes:
    return json.dumps(plan_payload(), ensure_ascii=False).encode("utf-8")


IK_CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "zmax_data", "space_tray_scene_ik.json")


def ik_bytes() -> bytes:
    """双臂 IK 预解 (缓存文件): 页面直接播, 不在浏览器里解 5000+ 点"""
    try:
        import space_tray_scene_ik as _IK
        # 有缓存就发 —— 绝不在 HTTP 请求里现解 5000+ 点 (那会把页面卡住几分钟, 实测 6 分钟)
        # 缓存过期只记日志, 刷新走 tools/space_tray_scene_rebuild_ik.py
        if os.path.exists(IK_CACHE):
            try:
                if os.path.getmtime(IK_CACHE) < max(os.path.getmtime(os.path.abspath(__file__)),
                                                   os.path.getmtime(_IK.__file__)):
                    print("[ik] 缓存比源码旧, 仍按缓存发; 需要刷新请跑 space_tray_scene_rebuild_ik.py", flush=True)
            except Exception:                                      # noqa: BLE001
                pass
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


def scene_bytes(single_tray=False, marvin_robot=False) -> bytes:
    return json.dumps(scene_payload(single_tray=single_tray, marvin_robot=marvin_robot), ensure_ascii=False).encode("utf-8")


def marvin_robot_bytes() -> bytes:
    """Marvin Pro 机器人 3D 几何 (M6S CCS-809 双臂真实 STL 矩阵, 机器人坐标系 mm)."""
    import space_marvinpro_3d_geom as _M3
    return _M3.ARM_3D_JSON.encode("utf-8")


def three_js_bytes() -> bytes:
    with open(THREE_JS, "rb") as fh:
        return fh.read()



# --- local-only guarded hot-reload of INTACT model-service _chain_lora (no 8888 restart) ---
def _zmax_hot_reload_intact_lora():
    import os as _o, sys as _s, ast as _a
    _root = _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))
    _flag = _o.path.join(_root, "zmax_data", "run", "hot_reload_intact_lora.flag")
    if not _o.path.exists(_flag):
        return
    try:
        _mod = _s.modules.get("zmax_inproc_intact")
        if _mod is None:
            for _m in list(_s.modules.values()):
                if str(getattr(_m, "__file__", "")).endswith("intact_model_service.py"):
                    _mod = _m
                    break
        if _mod is not None:
            _src = open(_o.path.join(_root, "tools", "intact_model_service.py"), encoding="utf-8").read()
            _tree = _a.parse(_src)
            for _node in _tree.body:
                if isinstance(_node, _a.FunctionDef) and _node.name in ("_chain_lora", "_chain_frenet"):
                    _ns = {}
                    exec(compile(_a.Module(body=[_node], type_ignores=[]), "intact_model_service.py", "exec"), _mod.__dict__, _ns)
                    _mod.__dict__[_node.name] = _ns[_node.name]
        # 同一 flag 顺带重载模型页模板 / Bishop 预测器模块 (不重启 8888)
        import importlib as _il
        for _mn in ("space_model_page", "intact_frenet_predict"):
            _mm = _s.modules.get(_mn)
            if _mm is not None:
                try:
                    _il.reload(_mm)
                except Exception as _e2:
                    try:
                        open(_o.path.join(_root, "zmax_data", "run", "hot_reload_intact_lora.err"), "a").write("reload %s: %s\n" % (_mn, _e2))
                    except Exception:
                        pass
        # 给运行中的 HTTP handler 补一条 /space/tray/scene/intact_frenet 路由 (仅本地旧进程缺路由时兜底, 委托原 do_POST)
        _main = _s.modules.get("__main__")
        if _main is not None and hasattr(_main, "H") and not getattr(_main.H, "_zmax_frenet_route_wrapped", False):
            _orig = _main.H.do_POST
            def _do_POST_wrap(self, _orig=_orig):
                try:
                    _path = str(getattr(self, "path", "")).split("?")[0]
                    if _path == "/space/tray/scene/intact_frenet":
                        import json as _j
                        n = int(self.headers.get("Content-Length") or 0)
                        if n <= 0 or n > 1 * 1024 * 1024:
                            self._send(413, _j.dumps({"ok": False, "err": "body size %d" % n}), "application/json; charset=utf-8")
                            return
                        body = _j.loads(self.rfile.read(n).decode("utf-8"))
                        import intact_frenet_predict as _FP
                        out = _FP.predict(body)
                        self._send(200 if out.get("ok") else 500, _j.dumps(out, ensure_ascii=False), "application/json; charset=utf-8")
                        return
                except Exception as _e3:
                    try:
                        import json as _j
                        self._send(500, _j.dumps({"ok": False, "err": "intact_frenet: %s: %s" % (type(_e3).__name__, _e3)}, ensure_ascii=False), "application/json; charset=utf-8")
                        return
                    except Exception:
                        pass
                return _orig(self)
            _main.H.do_POST = _do_POST_wrap
            _main.H._zmax_frenet_route_wrapped = True
        if _mod is not None:
            open(_o.path.join(_root, "zmax_data", "run", "hot_reload_intact_lora.done"), "a").write("ok\n")
        _o.remove(_flag)
    except Exception as _e:
        try:
            open(_o.path.join(_root, "zmax_data", "run", "hot_reload_intact_lora.err"), "w").write("%s: %s" % (type(_e).__name__, _e))
        except Exception:
            pass

_zmax_hot_reload_intact_lora()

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

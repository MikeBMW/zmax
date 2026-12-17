#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/tray/scene 第二步动作序列 (老倪 2026-12-12):
    「换盘」—— 桌面 4 只方盘里的光模块已经全摆进 tray 之后:
      ① 空方盘 → 旁边三层架子车的中间层 (levels_z[1] = -315)
      ② 架顶的满方盘 → 桌面原来放方盘的位置
    约束:
      · 分区不交叉: 右臂只碰 y<桌心 一侧 (近端架子车 y=-825), 左臂另一侧 (y=+1325)
      · 不碰桌/不从桌下绕: 抬 50mm → 只在安全层水平移动 → 垂直落位
      · 单臂 4 个搬盘步: 空 2 只上架, 满 2 只上台 (每侧 2 个工位)
"""
import json
import os

import space_tray_scene_page as _P

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "zmax_data", "space_tray_scene_handover_ik.json")

UP_MM = 50.0            # 安全抬升
PAN_H = 40.0            # 方盘高 (315×230×40)
EOAT_L = 81.6           # 法兰 → 吸嘴端面
TL = EOAT_L + PAN_H / 2  # 法兰 → 盘心 = 81.6 + 20 = 101.6 (盘顶贴吸嘴)


def _pan_top(center_z):
    return center_z + PAN_H / 2.0


PICK_LIFT = 20.0      # 取盘姿态整体 +20mm (换臂段净空)
TRAY_CLEAR = 260.0    # 过顶高度


def _move(i, pid, src, dst, what, out_y=None):
    """一个搬盘步 (8 点):
       取 → 抬50 → 立到过顶 → 高处平移 → 垂直落下 → 放。
   目的比台面低(架子车中层)时必须给 out_y: 先到架子车外侧、在台面投影之外下降, 再横向进入 ——
   直接从桌面上方斜插下去会让前臂穿过台面 (实测 -21mm)。"""
    fz = _pan_top(src[2]) + EOAT_L + PICK_LIFT
    tz = _pan_top(dst[2]) + EOAT_L + PICK_LIFT
    ztr = round(max(fz, tz) + TRAY_CLEAR, 2)
    if out_y is None:
        mid = [{"n": "up",   "xyz": [src[0], src[1], ztr], "grip": 1},
               {"n": "over", "xyz": [dst[0], dst[1], ztr], "grip": 1},
               {"n": "down", "xyz": [dst[0], dst[1], round(tz + UP_MM, 2)], "grip": 1}]
    else:                                                # 外侧绕入
        mid = [{"n": "up",   "xyz": [src[0], src[1], ztr], "grip": 1},
               {"n": "over", "xyz": [dst[0], out_y, ztr], "grip": 1},
               {"n": "down", "xyz": [dst[0], out_y, round(tz + UP_MM, 2)], "grip": 1},
               {"n": "in",   "xyz": [dst[0], dst[1], round(tz + UP_MM, 2)], "grip": 1}]
    wps = [{"n": "approach", "xyz": [src[0], src[1], round(fz + UP_MM, 2)], "grip": 0},
           {"n": "pick",     "xyz": [src[0], src[1], round(fz, 2)],          "grip": 1},
           {"n": "lift",     "xyz": [src[0], src[1], round(fz + UP_MM, 2)],  "grip": 1}] + mid + \
          [{"n": "place",    "xyz": [dst[0], dst[1], round(tz, 2)],          "grip": 0},
           {"n": "retreat",  "xyz": [dst[0], dst[1], round(tz + UP_MM, 2)],  "grip": 0}]
    wz = [w["xyz"][2] for w in wps]
    np_ = len(wps)
    safe_ok = (abs((wz[2] - wz[1]) - UP_MM) < 0.6
               and abs((wz[np_ - 1] - wz[np_ - 2]) - UP_MM) < 0.6
               and min(wz) >= min(fz, tz, wz[4]) - 0.01)
    return {"i": i, "kind": "pan", "pan": {"id": pid, "from": list(src), "to": list(dst)},
            "what": what, "wps": wps, "safe_ok": bool(safe_ok)}


def _parse_mv(mv):
    """'id@fx,fy,fz>tx,ty,tz;...' → [(id, from, to)] (页面按实时垛层算好的搬盘动作)"""
    out = []
    for part in str(mv or "").split(";"):
        part = part.strip()
        if not part or "@" not in part or ">" not in part:
            continue
        pid, rest = part.split("@", 1)
        a, b = rest.split(">", 1)
        try:
            fa = [round(float(x), 2) for x in a.split(",")]
            fb = [round(float(x), 2) for x in b.split(",")]
        except Exception:                                              # noqa: BLE001
            continue
        if len(fa) != 3 or len(fb) != 3:
            continue
        out.append((pid.strip(), fa, fb))
    return out


def handover_plan(mv=""):
    if str(mv or "").strip():
        return _plan_from_moves(_parse_mv(mv))
    return _plan_static()


def _plan_from_moves(moves):
    """按页面给的实时搬盘动作生成步 (垛层已由页面按 40mm 层高算好: 架顶少一只 → 垛矮一层; 中层加一只 → 高一层)"""
    d = _P.scene_payload()
    tcy = d["table"]["pos_mm"][1]
    sides = {"R": [], "L": []}
    for pid, fa, fb in moves:
        side = "R" if fa[1] < tcy else "L"
        up = fb[2] < 0                                          # 搬到中层 (空盘上架)
        if up:
            lvl = int(round((fb[2] + 295.0) / PAN_H)) + 1
            what = "空方盘 %s → 架子车中层 第%d层 (z=%.0f)" % (pid, lvl, fb[2])
        else:
            what = "架顶满盘 %s → 桌面方盘位" % pid
        sides[side].append(_move(0, pid, fa, fb, what))
    out = []
    for side in ("R", "L"):
        for i, st in enumerate(sides[side], 1):
            st["i"] = i
        out.append({"side": side, "arm": side, "steps": sides[side], "n": len(sides[side]),
                    "tool_len": round(TL, 2)})
    nm = max([q["n"] for q in out] or [0])
    return {"ok": True, "unit": "mm", "up_mm": UP_MM, "tool_len": round(TL, 2), "n": nm,
            "sides": out, "task": "换盘", "task_note": "按实时垛层",
            "note": ("空方盘叠到架子车中层垛顶 (+40mm/层), 架顶垛顶那只满盘搬回桌面; "
                     "每步 抬50 → 安全层水平移动 → 垂直落位"),
            "safe_all": all(s["safe_ok"] for q in out for s in q["steps"]),
            "src": "页面按实时盘位置+垛层算的搬盘动作 (mv 参数)"}


def _plan_static():
    d = _P.scene_payload()
    sp = d["pan"]["stack_pos"]
    racks = d.get("rack", {})
    mid_z = racks["levels_z"][1] + PAN_H / 2.0          # 中层板顶面 -315 → 盘心 -295
    tab = [s for s in sp if s.get("on") == "table"]
    rack = [s for s in sp if s.get("on") == "rack"]
    tcy = d["table"]["pos_mm"][1]

    sides = []
    for side in ("R", "L"):
        ry = float(d["racks"][side]["pos_mm"][1])
        my_tab = sorted([s for s in tab if (s["xyz"][1] < tcy) == (side == "R")], key=lambda o: o["xyz"][0])
        rkx = float(d["racks"][side]["pos_mm"][0])
        my_rack = [s for s in rack if abs(s["xyz"][1] - ry) < 1 and abs(s["xyz"][0] - rkx) <= 320]
        gx = sorted({s["xyz"][0] for s in my_rack})                  # 两个盘垛的 x
        tops = []
        for x in gx:
            col = sorted([s for s in my_rack if abs(s["xyz"][0] - x) < 1], key=lambda o: o["xyz"][2])
            tops.append(col[-1])                                     # 每垛最上面那只
        steps = []
        # ① 空盘先搬上中层 (必须先走, 否则满盘落下来会和桌上那只空盘同位置 ⇒ 件重合急停)
        #    中层 z=-295 比台面低, 路径必须"从架子车外侧绕下去再横向进", 不能从桌面上方斜插
        rack_x = float(racks["pos_mm"][0])
        for k, t in enumerate(my_tab):
            dst = [rack_x + (-120.0 if k == 0 else 120.0), ry, round(mid_z, 2)]
            # 外侧绕入的"外侧"= 台面投影之外、架子车盘垛之前 100mm 的空隙 (取太远 IK 够不到: 曾 265mm → 残差 97mm)
            out_y = ry + (215.0 if side == "R" else -215.0)
            steps.append(_move(len(steps) + 1, t["id"], t["xyz"], dst,
                               "空方盘 %s → 架子车中层 (%s) · 外侧绕入" % ("D%d" % (k + 1), "A" if k == 0 else "B"),
                               out_y=out_y))
        # ② 架顶满盘 → 桌面 (空盘已让位)
        for k, t in enumerate(tops[:2]):
            if k >= len(my_tab):
                break
            steps.append(_move(len(steps) + 1, t["id"], t["xyz"], my_tab[k]["xyz"],
                               "架顶满盘 (%d 只) → 桌面 D%d" % (int(t["lvl"]) + 1, k + 1)))
        sides.append({"side": side, "arm": side, "steps": steps, "n": len(steps), "tool_len": round(TL, 2)})

    return {"ok": True, "unit": "mm", "up_mm": UP_MM, "tool_len": round(TL, 2),
            "n": max(len(s["steps"]) for s in sides), "sides": sides, "task": "换盘",
            "note": ("架顶满方盘搬回桌面, 空方盘放回腾出的架顶槽位 (同高, 不下探中层); "
                     "每步 抬 50mm → 安全层水平移动 → 垂直落位, 不碰桌、不从桌下绕; "
                     "右臂只碰 y<桌心 一侧, 左臂另一侧, 两臂不交叉"),
            "safe_all": all(s["safe_ok"] for sp_ in sides for s in sp_["steps"]),
            "src": "space_tray_scene_page.scene_payload() 的盘位真值 (桌面 4 + 架顶 2×8×2)"}


def handover_ik(mv=""):
    try:
        if str(mv or "").strip():
            import space_tray_scene_ik as _IK
            pl = handover_plan(mv)
            d = _P.scene_payload()
            r = _IK.build(pl, d["urdf"], d["arms"]["arms"])
            r["ok"] = True
            r["n"] = sum(len(s["kf"]) for s in r["sides"])
            return json.dumps(r, ensure_ascii=False).encode("utf-8")
        import space_tray_scene_ik as _IK
        srcs = [os.path.abspath(__file__), os.path.abspath(_P.__file__), os.path.abspath(_IK.__file__)]
        if os.path.exists(CACHE) and os.path.getmtime(CACHE) >= max(os.path.getmtime(p) for p in srcs):
            return open(CACHE, "rb").read()
        pl = handover_plan()
        d = _P.scene_payload()
        r = _IK.build(pl, d["urdf"], d["arms"]["arms"])
        r["ok"] = True
        r["n"] = sum(len(s["kf"]) for s in r["sides"])
        b = json.dumps(r, ensure_ascii=False).encode("utf-8")
        try:
            os.makedirs(os.path.dirname(CACHE), exist_ok=True)
            open(CACHE, "wb").write(b)
        except Exception:                                             # noqa: BLE001
            pass
        return b
    except Exception as e:                                            # noqa: BLE001
        return json.dumps({"ok": False, "err": str(e)}).encode("utf-8")


def plan_bytes(mv=""):
    return json.dumps(handover_plan(mv), ensure_ascii=False).encode("utf-8")


if __name__ == "__main__":
    t = handover_plan()
    print("ok", t["ok"], "safe_all", t["safe_all"], "n", t["n"])
    for sp in t["sides"]:
        print("--", sp["side"], sp["n"], "步")
        for s in sp["steps"]:
            print("   ", s["what"], s["pan"]["from"], "->", s["pan"]["to"], s["safe_ok"])
    import time
    t0 = time.time()
    r = json.loads(handover_ik())
    print("ik", r.get("ok"), r.get("n"), "%.2fs" % (time.time() - t0),
          [(s["side"], s["errMax"], s["errAt"]) for s in r.get("sides", [])])

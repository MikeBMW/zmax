# -*- coding: utf-8 -*-
"""🌐 统一数据空间服务 (8888 进程内; 单表总线 space_unified_bus)

职责:
  1. 把「摆盘场景」的全部真实数据按 topic 收进统一数据空间 (与记忆总线同一张表):
       ds.scene.action         引擎当前 action (zmax_data/ss_live/action.json)
       ds.scene.arm            仿真场景页上报 (arm_state: R/L q,tcp · busy · action)
       ds.scene.cmd            场景指令队列摘要 (pending/running/last/history)
       ds.scene.step           当前步 (场景页 step_state)
       ds.scene.plan           摆盘规划摘要 (/space/plan/task_plan)
       ds.scene.trajectory     摆盘轨迹 (左右臂逐步: kind/phase/wps)
       ds.scene.perception     感知结果 (YOLO: last_dets/last_counts/last_ts)
       ds.scene.current_action 派生「当前动作」(人话文本 + 目标/当前 TCP/偏差)
       ds.clock                采集器心跳
    另外画布节点记忆 (node_id topic, source=memory_bus) 也在同一张表里。
  2. HTML 页面 GET /space/dataspace : 显示所有 topic (记忆总线全部数据) + 摆盘实时记忆数据。
  3. GET /space/dataspace/state : 给画布节点 VEH.5.257 (SU(2) 统一状态空间) 的 hook 服务。

数据一致性:
  · 全部 topic 只读真源 (文件/已存在接口), 不在本服务里重算位姿/几何;
  · 每条 topic 带 ts/ts_iso/age_s/source/status, 读失败如实写 status=error 不冒充旧值;
  · 单表由 space_unified_bus 一把锁 + 单调 seq 维护, 本模块只写 ds.* topic;
  · 本服务只读/只发布, 不碰真机, 不下发任何动作。
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
import urllib.request

import space_unified_bus as UB

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DS_DIR = os.path.join(ROOT, "zmax_data", "dataspace")
ROBOT_POSE_FILE = os.path.join(ROOT, "zmax_data", "rokae_sdk", "tcp_out", "latest.json")
SERVICE = "/space/dataspace"
NODE_ID = "VEH.5.257"
BASE = os.environ.get("ZMAX_SPACE_BASE", "http://127.0.0.1:8888")

_LOOP_LOCK = threading.RLock()
_LOOP_STATE = {"started": False, "tick": 0, "last_tick_at": 0.0, "errors": 0, "last_err": ""}


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _get_json(path, timeout=2.5):
    url = BASE.rstrip("/") + path
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _publish(topic, value, status="ok", ts=None):
    try:
        UB.publish_state(topic, value, source="dataspace", status=status, ts=ts)
    except Exception:                                              # noqa: BLE001
        pass


def _get_json_abs(url, timeout=0.5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


# ───────────────────────── 采集器 (只读真源 → 同表 topic) ─────────────────────────

def _collect_action():
    p = os.path.join(ROOT, "zmax_data", "ss_live", "action.json")
    try:
        st = os.stat(p)
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        age = round(max(0.0, time.time() - st.st_mtime), 2)
        _publish("ds.scene.action", {"ok": True, "action": data, "file_age_s": age,
                                     "file": "zmax_data/ss_live/action.json"}, "ok" if age <= 10 else "stale")
    except FileNotFoundError:
        _publish("ds.scene.action", {"ok": False, "err": "action.json 不存在"}, "error")
    except Exception as e:                                         # noqa: BLE001
        _publish("ds.scene.action", {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, "error")


def _scene_pose6d_from_q(q):
    """场景页 R/L 当前关节角 (rad) -> 与目标位姿同一约定的 6D 姿态 (URDF tool1 R 矩阵)."""
    if not isinstance(q, (list, tuple)) or len(q) < 6:
        return None
    try:
        import space_arm_page as _AR
        import space_tray_scene_ik as _IK
        urdf = _AR.get_urdf()
        M = _IK._fkmap_rot(urdf, [float(v) for v in q])
        R = M["tool1"][0]
        pitch = math.asin(max(-1.0, min(1.0, -R[2][0])))
        yaw = math.atan2(R[1][0], R[0][0])
        roll = math.atan2(R[2][1], R[2][2])
        quat = _IK._rot_to_quat_wxyz(R)
        return {
            "rpy_deg": [round(math.degrees(roll), 2), round(math.degrees(pitch), 2), round(math.degrees(yaw), 2)],
            "quat_wxyz": [round(float(v), 5) for v in quat],
            "tool_axis": [round(R[0][2], 4), round(R[1][2], 4), round(R[2][2], 4)],
        }
    except Exception:                                              # noqa: BLE001
        return None


def _collect_arm():
    """读场景页实时上报: 本进程 8888 为主; 若调试副本 18890 上有更新的活页面, 取更新者。"""
    try:
        import space_scene_cmd as CMD
        snap = CMD.snapshot(include_history=0)
        page = snap.get("page") or {}
        conn = bool(snap.get("page_connected"))
        page_age = snap.get("page_age_s")
        client = snap.get("client")
        page_seq = snap.get("page_seq")
        src_port = 8888
        try:
            alt = _get_json_abs("http://127.0.0.1:18890/space/tray/scene/arm_state.json", timeout=0.4)
            if isinstance(alt, dict) and alt.get("page_connected"):
                ap = alt.get("page") or {}
                if float(ap.get("ts") or 0) > float(page.get("ts") or 0):
                    page, conn, page_age = ap, True, alt.get("page_age_s")
                    client, page_seq, src_port = alt.get("client"), alt.get("page_seq"), 18890
        except Exception:                                          # noqa: BLE001
            pass
        data_ts = (float(page.get("ts")) / 1000.0) if page.get("ts") else None
        try:
            page = json.loads(json.dumps(page)) if page else {}
            for _k in ("R", "L"):
                _d = page.get(_k)
                if isinstance(_d, dict) and _d.get("q"):
                    _p6 = _scene_pose6d_from_q(_d.get("q"))
                    if _p6:
                        for _kk, _vv in _p6.items():
                            _d.setdefault(_kk, _vv)
        except Exception:                                          # noqa: BLE001
            pass
        _publish("ds.scene.arm", {
            "ok": True, "page": page, "page_age_s": page_age, "page_connected": conn,
            "client": client, "page_seq": page_seq, "source_port": src_port,
            "page_ts": data_ts, "data_age_s": (round(max(0.0, time.time() - data_ts), 2) if data_ts else None),
            "derived": {
                "action": page.get("action"), "busy": page.get("busy"),
                "driving": page.get("driving"),
                "R_q_deg": (page.get("R") or {}).get("q_deg"),
                "R_tcp": (page.get("R") or {}).get("tcp"),
                "L_q_deg": (page.get("L") or {}).get("q_deg"),
                "L_tcp": (page.get("L") or {}).get("tcp"),
            },
        }, ("ok" if conn else "stale"), ts=data_ts)
    except Exception as e:                                         # noqa: BLE001
        _publish("ds.scene.arm", {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, "error")


def _cmd_brief(c):
    if not isinstance(c, dict):
        return None
    return {k: c.get(k) for k in ("id", "kind", "status", "ok", "err", "side", "action",
                                  "dur_ms", "created_at", "started_at", "finished_at",
                                  "source", "q", "xyz") if c.get(k) is not None}


def _collect_cmd():
    try:
        import space_scene_cmd as CMD
        snap = CMD.snapshot(include_history=12)
        hist = []
        for c in (snap.get("history") or []):
            b = _cmd_brief(c)
            if b is not None:
                b["result"] = (c.get("result") or {}).get("kind") if isinstance(c.get("result"), dict) else None
                hist.append(b)
        _publish("ds.scene.cmd", {
            "ok": True, "seq": snap.get("seq"), "pending": snap.get("pending"),
            "running": snap.get("running"), "last": _cmd_brief(snap.get("last")),
            "history": hist, "page_connected": snap.get("page_connected"),
        })
    except Exception as e:                                         # noqa: BLE001
        _publish("ds.scene.cmd", {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, "error")


def _collect_step():
    try:
        d = _get_json("/space/tray/scene/step_state.json", timeout=1.5)
        _publish("ds.scene.step", d or {})
    except Exception as e:                                         # noqa: BLE001
        _publish("ds.scene.step", {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, "error")


def _collect_plan():
    try:
        d = _get_json("/space/plan/task_plan", timeout=3.0)
        if not isinstance(d, dict) or not d.get("ok"):
            _publish("ds.scene.plan", {"ok": False, "err": (d or {}).get("err") if isinstance(d, dict) else "bad task_plan"}, "error")
            return
        sides = d.get("sides") or []
        rd = d.get("round") or {}
        summary = {
            "ok": True, "service": d.get("service_path") or "/space/plan/task_plan",
            "task": d.get("task"), "round": d.get("round"), "n_mod": d.get("n_mod"),
            "n": d.get("n"), "safe_all": d.get("safe_all"), "plan_ms": d.get("plan_ms"),
            "occ": d.get("occ"), "src": d.get("src"),
            "precision_policy": rd.get("precision_policy"),
            "n_measured": rd.get("n_measured"), "n_assumed": rd.get("n_assumed"),
            "steps_per_side": rd.get("steps_per_side"),
            "sides": [{"arm": s.get("arm"), "n": s.get("n"), "travel_mm": s.get("travel_mm"),
                       "t_s": s.get("t_s"), "n_waypoints": s.get("n_waypoints"),
                       "label": s.get("label")} for s in sides],
        }
        _publish("ds.scene.plan", summary)
        traj = {"ok": True, "round": d.get("round"), "n_mod": d.get("n_mod"), "sides": []}
        for s in sides:
            steps = []
            for st in (s.get("steps") or []):
                steps.append({
                    "i": st.get("i"), "kind": st.get("kind"), "phase": st.get("phase"),
                    "mod_id": st.get("mod_id"), "pan_id": st.get("pan_id"),
                    "pan_xyz": st.get("pan_xyz"), "slot": st.get("slot"),
                    "slot_bit": st.get("slot_bit"),
                    "wps": [{"n": w.get("n"), "xyz": w.get("xyz"), "grip": w.get("grip"),
                             "rpy_deg": w.get("rpy_deg"), "quat_wxyz": w.get("quat_wxyz"),
                             "tool_axis": w.get("tool_axis"), "yaw_deg": w.get("yaw_deg")}
                            for w in (st.get("wps") or [])],
                })
            traj["sides"].append({"arm": s.get("arm"), "n": len(steps), "steps": steps})
        _publish("ds.scene.trajectory", traj)
    except Exception as e:                                         # noqa: BLE001
        _publish("ds.scene.plan", {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, "error")


def _collect_perception():
    """只收「最近一次真实感知看到的物体 bounding box」: bbox_2d + 3D center_mm。"""
    p = os.path.join(ROOT, "zmax_data", "ss_live", "yolo_last_boxes.json")
    try:
        if not os.path.isfile(p):
            _publish("ds.scene.perception", {"ok": True, "n": 0, "boxes": [],
                                             "note": "暂无感知结果 (YOLO 尚未被调用)"})
            return
        st = os.stat(p)
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        boxes = [{"side": b.get("side"), "cls": b.get("cls"),
                  "bbox_2d": b.get("bbox_2d"), "center_mm": b.get("center_mm")}
                 for b in (d.get("boxes") or [])]
        age = round(max(0.0, time.time() - st.st_mtime), 2)
        _publish("ds.scene.perception",
                 {"ok": True, "n": len(boxes), "boxes": boxes,
                  "ts": d.get("ts_iso"), "age_s": age},
                 "ok" if age <= 10 else "stale", ts=st.st_mtime)
    except Exception as e:                                         # noqa: BLE001
        _publish("ds.scene.perception", {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, "error")


def _derive_current_action():
    """派生「当前动作」: 引擎想做的(action.json) + 场景实际在做的(arm_state) + 最新指令。"""
    try:
        act_rec = UB.get_state("ds.scene.action", raw=True) or {}
        arm_rec = UB.get_state("ds.scene.arm", raw=True) or {}
        cmd_rec = UB.get_state("ds.scene.cmd", raw=True) or {}
        step_rec = UB.get_state("ds.scene.step", raw=True) or {}
        a = ((act_rec.get("value") or {}).get("action") if isinstance(act_rec.get("value"), dict) else {}) or {}
        av = (arm_rec.get("value") or {}) if isinstance(arm_rec.get("value"), dict) else {}
        page = av.get("page") or {}
        cv = (cmd_rec.get("value") or {}) if isinstance(cmd_rec.get("value"), dict) else {}
        sv = (step_rec.get("value") or {}) if isinstance(step_rec.get("value"), dict) else {}
        tgt = None
        if isinstance(a, dict) and all(isinstance(a.get(k), (int, float)) for k in ("x", "y", "z")):
            tgt = [round(float(a["x"]), 2), round(float(a["y"]), 2), round(float(a["z"]), 2)]
        tcp = (((page.get("R") or {}).get("tcp")) or None)
        tcp_l = (((page.get("L") or {}).get("tcp")) or None)
        delta = None
        if tgt and isinstance(tcp, list) and len(tcp) == 3:
            try:
                delta = round(sum((float(tgt[i]) - float(tcp[i])) ** 2 for i in range(3)) ** 0.5, 2)
            except Exception:                                      # noqa: BLE001
                delta = None
        delta_l = None
        if tgt and isinstance(tcp_l, list) and len(tcp_l) == 3:
            try:
                delta_l = round(sum((float(tgt[i]) - float(tcp_l[i])) ** 2 for i in range(3)) ** 0.5, 2)
            except Exception:                                      # noqa: BLE001
                delta_l = None
        last = cv.get("last") or {}
        conn = bool(av.get("page_connected"))
        val = {
            "ok": True,
            "action_text": (page.get("action") if conn else None),
            "last_action_text": page.get("action"),
            "page_connected": conn,
            "page_age_s": av.get("page_age_s"),
            "source_port": av.get("source_port"),
            "client": av.get("client"),
            "busy": page.get("busy"),
            "driving": page.get("driving"),
            "cmd": {"id": last.get("id"), "kind": last.get("kind"), "status": last.get("status"),
                    "ok": last.get("ok"), "err": last.get("err")},
            "cmd_pending": cv.get("pending"), "cmd_running": cv.get("running"),
            "engine": {"src": a.get("src") if isinstance(a, dict) else None,
                       "target_xyz": tgt, "a_b_c": [a.get("a"), a.get("b"), a.get("c")] if isinstance(a, dict) else None,
                       "u": a.get("u") if isinstance(a, dict) else None,
                       "age_s": ((act_rec.get("value") or {}).get("file_age_s")
                                 if isinstance(act_rec.get("value"), dict) else None)},
            "tcp_R": tcp, "tcp_L": tcp_l, "delta_mm": delta, "delta_L_mm": delta_l,
            "step": sv.get("step"), "step_age_s": round(max(0.0, time.time() - float(sv.get("t") or 0.0)), 1) if sv.get("t") else None,
        }
        _publish("ds.scene.current_action", val)
    except Exception as e:                                         # noqa: BLE001
        _publish("ds.scene.current_action", {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, "error")


def _collect_step_target():
    """从场景页 arm_state.page.wp 取「当前步目标位姿」(场景页航点面板/实时执行当前目标)。"""
    try:
        arm_rec = UB.get_state("ds.scene.arm", raw=True) or {}
        av = (arm_rec.get("value") or {}) if isinstance(arm_rec, dict) else {}
        page = av.get("page") or {}
        wp = page.get("wp") if isinstance(page, dict) else None
        conn = bool(av.get("page_connected"))
        page_age = av.get("page_age_s")
        if not isinstance(wp, dict) or not wp.get("ok"):
            _publish("ds.scene.step_target", {"ok": False, "err": "场景页未上报当前步目标位姿",
                                              "page_connected": conn, "page_age_s": page_age}, "error")
            return
        val = dict(wp)
        val["ok"] = True
        val["page_connected"] = conn
        val["page_age_s"] = page_age
        val["source"] = "space_scene_cmd page.wp (%s)" % (wp.get("source") or "scene")
        ts = av.get("page_ts") or (time.time() - float(page_age) if page_age is not None else time.time())
        _publish("ds.scene.step_target", val, "ok" if conn else "stale", ts=ts)
    except Exception as e:                                         # noqa: BLE001
        _publish("ds.scene.step_target", {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, "error")


def _collect_robot_pose():
    """真机实时位姿 (真源: zmax_data/rokae_sdk/tcp_out/latest.json; 只读)."""
    try:
        st = os.stat(ROBOT_POSE_FILE)
        with open(ROBOT_POSE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        age = round(max(0.0, time.time() - st.st_mtime), 2)
        xyz = [round(float(d.get(k, 0.0)) * 1000.0, 2) for k in ("x", "y", "z")]
        rpy_deg = [round(math.degrees(float(d.get(k, 0.0))), 2) for k in ("rx", "ry", "rz")]
        quat_wxyz = [round(float(d.get(k, 0.0)), 6) for k in ("qw", "qx", "qy", "qz")]
        _publish("ds.scene.robot_pose", {
            "ok": True, "xyz_mm": xyz, "rpy_deg": rpy_deg, "quat_wxyz": quat_wxyz,
            "frame": d.get("frame"), "src": d.get("src"), "ts": d.get("ts"),
            "ts_iso": d.get("t"), "joint": d.get("joint"), "file_age_s": age,
            "file": "zmax_data/rokae_sdk/tcp_out/latest.json",
        }, ("ok" if age <= 5.0 else "stale"), ts=st.st_mtime)
    except FileNotFoundError:
        _publish("ds.scene.robot_pose", {"ok": False, "err": "tcp_out/latest.json 不存在"}, "error")
    except Exception as e:                                         # noqa: BLE001
        _publish("ds.scene.robot_pose", {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, "error")


def _collect_once():
    tick = 0
    try:
        _collect_action()
        _collect_arm()
        _collect_cmd()
        _collect_step()
        _collect_step_target()
        _collect_robot_pose()
        _derive_current_action()
        _publish("ds.clock", {"collector": "space_dataspace_service", "tick": UB.table_stats().get("seq"),
                              "at": _now_iso(), "sources": ["action.json", "arm_state", "task_plan",
                                                             "step_state", "yolo.json", "tcp_out/latest.json"]})
    except Exception as e:                                         # noqa: BLE001
        with _LOOP_LOCK:
            _LOOP_STATE["errors"] += 1
            _LOOP_STATE["last_err"] = "%s: %s" % (type(e).__name__, e)
    with _LOOP_LOCK:
        _LOOP_STATE["tick"] += 1
        _LOOP_STATE["last_tick_at"] = time.time()


def _loop():
    n = 0
    while True:
        try:
            if n % 1 == 0:          # 1s: 动作/臂/指令/当前步
                _collect_action()
                _collect_arm()
                _collect_cmd()
                _collect_step()
                _collect_step_target()
                _collect_robot_pose()
                _derive_current_action()
            if n % 3 == 0:          # 3s: 规划/轨迹/感知
                _collect_plan()
                _collect_perception()
            if n % 2 == 0:          # 2s: 心跳
                _publish("ds.clock", {"collector": "space_dataspace_service", "at": _now_iso(),
                                      "loop_n": n,
                                      "table_seq": UB.table_stats().get("seq"),
                                      "sources": ["action.json", "arm_state", "task_plan",
                                                  "step_state", "yolo.json"]})
            with _LOOP_LOCK:
                _LOOP_STATE["tick"] += 1
                _LOOP_STATE["last_tick_at"] = time.time()
        except Exception as e:                                     # noqa: BLE001
            with _LOOP_LOCK:
                _LOOP_STATE["errors"] += 1
                _LOOP_STATE["last_err"] = "%s: %s" % (type(e).__name__, e)
        n += 1
        time.sleep(0.5)


def ensure_started():
    with _LOOP_LOCK:
        if _LOOP_STATE["started"]:
            return
        _LOOP_STATE["started"] = True
    try:
        _collect_once()
    except Exception:                                              # noqa: BLE001
        pass
    try:
        _collect_plan()
        _collect_perception()
    except Exception:                                              # noqa: BLE001
        pass
    t = threading.Thread(target=_loop, name="dataspace-collector", daemon=True)
    t.start()


# ───────────────────────── 接口 payload ─────────────────────────

def topics_payload(with_value=True, max_chars=120000):
    ensure_started()
    out = UB.snapshot_all(with_value=with_value, max_chars=max_chars, history=12)
    out["service"] = SERVICE
    out["node_id"] = NODE_ID
    out["name"] = "统一数据空间"
    out["collector"] = {
        "started": _LOOP_STATE["started"], "tick": _LOOP_STATE["tick"],
        "last_tick_age_s": round(max(0.0, time.time() - _LOOP_STATE["last_tick_at"]), 2)
        if _LOOP_STATE["last_tick_at"] else None,
        "errors": _LOOP_STATE["errors"], "last_err": _LOOP_STATE["last_err"],
        "interval_s": {"scene": 1.0, "plan_perception": 3.0, "clock": 2.0},
    }
    out["sources"] = [
        {"topic": "ds.scene.action", "src": "zmax_data/ss_live/action.json (引擎输出 action)"},
        {"topic": "ds.scene.arm", "src": "space_scene_cmd 场景页 arm_state (仿真臂实时上报)"},
        {"topic": "ds.scene.cmd", "src": "space_scene_cmd 指令队列 (与记忆总线同一张表)"},
        {"topic": "ds.scene.step", "src": "space_server /space/tray/scene/step_state"},
        {"topic": "ds.scene.step_target", "src": "space_scene_cmd arm_state.page.wp (场景页当前步目标位姿)"},
        {"topic": "ds.scene.robot_pose", "src": "zmax_data/rokae_sdk/tcp_out/latest.json (真机实时位姿)"},
        {"topic": "ds.scene.plan", "src": "/space/plan/task_plan 摆盘规划摘要"},
        {"topic": "ds.scene.trajectory", "src": "/space/plan/task_plan 左右臂逐步轨迹"},
        {"topic": "ds.scene.perception", "src": "/space/model/yolo.json (YOLO 最近感知结果)"},
        {"topic": "ds.scene.current_action", "src": "派生: action.json + arm_state + cmd + step"},
        {"topic": "VEH.*", "src": "space_memory_bus 画布节点记忆 (同一张表, source=memory_bus)"},
    ]
    return out


def state_payload():
    """给画布节点 VEH.5.257 hook 的统一数据空间状态 (compact)。"""
    snap = topics_payload(with_value=True, max_chars=2500)
    cur = UB.get_state("ds.scene.current_action") or {}
    per = UB.get_state("ds.scene.perception") or {}
    plan = UB.get_state("ds.scene.plan") or {}
    arm = UB.get_state("ds.scene.arm") or {}
    return {
        "ok": True, "node": NODE_ID, "service": SERVICE,
        "name": "统一数据空间",
        "single_table": True, "seq": snap.get("seq"), "n_topics": snap.get("n_topics"),
        "n_cmds": snap.get("n_cmds"), "n_records": snap.get("n_records"),
        "updated_at": _now_iso(),
        "current_action": cur.get("value"),
        "perception": (per.get("value") or {}),
        "plan": (plan.get("value") or {}),
        "arm": {"derived": ((arm.get("value") or {}).get("derived") if isinstance(arm.get("value"), dict) else None),
                "page_age_s": ((arm.get("value") or {}).get("page_age_s") if isinstance(arm.get("value"), dict) else None)},
        "topics": sorted((snap.get("topics") or {}).keys()),
    }


def dispatch_get(sub):
    s = (sub or "").split("?")[0].rstrip("/").lower()
    if s in ("", "/", "/page", "/index.html"):
        return 200, page_bytes(), "text/html; charset=utf-8"
    if s in ("/topics.json", "/topics", "/data.json", "/json"):
        return 200, topics_payload(with_value=True, max_chars=200000)
    if s in ("/state", "/state.json"):
        return 200, state_payload()
    if s in ("/stats.json", "/stats"):
        return 200, {"ok": True, "service": SERVICE, "table": UB.table_stats(),
                     "collector": dict(_LOOP_STATE)}
    return 404, {"ok": False, "err": "dataspace: unknown GET %s" % sub}


# ───────────────────────── HTML 页面 ─────────────────────────

PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>统一数据空间</title>
<style>
:root{--bg:#0b0f14;--panel:#111821;--line:#1f2a37;--txt:#d7e0ea;--dim:#8296ab;--ok:#34d399;--warn:#fbbf24;--err:#f87171;--key:#93c5fd}
*{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--txt);font:13px/1.5 ui-monospace,Menlo,Consolas,monospace}
header{display:flex;align-items:center;gap:12px;padding:10px 14px;border-bottom:1px solid var(--line);position:sticky;top:0;background:var(--bg);z-index:5;flex-wrap:wrap}
h1{font-size:15px;margin:0;font-weight:600} .muted{color:var(--dim)} .pill{padding:1px 8px;border:1px solid var(--line);border-radius:10px;font-size:12px}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:5px;background:var(--ok)}
.dot.bad{background:var(--err)} .dot.warn{background:var(--warn)}
main{padding:12px 14px;display:flex;flex-direction:column;gap:12px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:10px 12px}
.card h2{font-size:12px;margin:0 0 6px;color:var(--dim);font-weight:600;letter-spacing:.4px}
.big{font-size:16px;font-weight:600;color:#eaf2fb;word-break:break-all}
.kv{display:grid;grid-template-columns:92px 1fr;gap:2px 8px;font-size:12px} .kv b{color:var(--dim);font-weight:400}
.badge{display:inline-block;padding:0 6px;border-radius:6px;font-size:11px;border:1px solid var(--line)}
.badge.ok{color:var(--ok);border-color:#14532d} .badge.err{color:var(--err);border-color:#7f1d1d} .badge.warn{color:var(--warn);border-color:#78350f}
table{width:100%;border-collapse:collapse;font-size:12px} th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--dim);font-weight:500;position:sticky;top:41px;background:var(--bg)}
tr.topic{cursor:pointer} tr.topic:hover{background:#152030} tr.stale td{color:var(--warn)}
td.t{color:var(--key);word-break:break-all;max-width:280px} td.p{white-space:pre-wrap;word-break:break-all;max-width:560px;color:#b9c7d6}
pre{margin:6px 0 0;max-height:340px;overflow:auto;background:#0d141d;border:1px solid var(--line);border-radius:6px;padding:8px;font-size:12px;white-space:pre-wrap;word-break:break-all}
button{background:#172333;color:var(--txt);border:1px solid var(--line);border-radius:6px;padding:3px 9px;font:inherit;cursor:pointer}
button:hover{border-color:#3b4d63} input{background:#0d141d;color:var(--txt);border:1px solid var(--line);border-radius:6px;padding:4px 8px;font:inherit;width:240px}
.flex{display:flex;gap:8px;align-items:center;flex-wrap:wrap} .row2{display:flex;justify-content:space-between;gap:10px}
.wps{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:4px} .wp{border:1px solid var(--line);border-radius:6px;padding:4px 6px;font-size:11px}
.cmp{display:grid;grid-template-columns:104px minmax(0,1fr) minmax(0,1fr);gap:5px 12px;font-size:12px;align-items:start}
.cmp .h{color:var(--dim);font-weight:600;padding-bottom:3px;border-bottom:1px solid var(--line)}
.cmp .k{color:var(--dim)}
.cmp .v{color:#eaf2fb;font-family:ui-monospace,Menlo,Consolas,monospace;word-break:break-all;line-height:1.45}
.hide{display:none}
.plan-now{margin:2px 0 8px;padding:8px 10px;background:#0f2a22;border:1px solid #34d399;border-radius:8px;color:#d1fae5;font-size:13px;line-height:1.5}
.plan-now b{color:#6ee7b7}
.plan-now .pn-sub{color:#94a3b8;font-size:11px;margin-top:3px;word-break:break-all}
.wp.active{background:#123326;border-color:#34d399;box-shadow:0 0 0 1px #34d399;color:#ecfdf5}
.wp.active .runTag{display:inline-block;background:#059669;color:#fff;border-radius:4px;padding:0 5px;font-size:10px;margin-right:4px}
</style></head><body>
<header>
  <h1>统一数据空间</h1>
  <span class="pill" style="display:flex;align-items:center;gap:6px">数据源
    <input id="dsSource" type="url" value="http://127.0.0.1:8888/space/tray/scene_marvin_900_state" style="width:310px"
      title="数据源页面地址" placeholder="http://127.0.0.1:8888/space/tray/scene_marvin_900_state">
    <a id="dsSourceOpen" href="http://127.0.0.1:8888/space/tray/scene_marvin_900_state" target="_blank" style="color:var(--key)">打开↗</a>
  </span>
  <span class="pill"><span id="liveDot" class="dot"></span><span id="liveTxt">连接中…</span></span>
  <span class="pill"><span id="connDot" class="dot warn"></span><span id="connTxt">场景页 —</span></span>
  <span class="pill">seq <b id="seq">-</b></span>
  <span class="pill">topics <b id="nt">-</b></span>
  <span class="pill">updated <span id="upd">-</span></span>
  <span class="flex" style="margin-left:auto">
    <button id="btnPause">暂停刷新</button>
    <button id="btnCopyAll">复制全部 JSON</button>
    <a href="/space/dataspace/topics.json" target="_blank"><button>原始 JSON</button></a>
    <a href="/space/state-space" target="_blank"><button>画布</button></a>
    <a id="dsScenePage" href="http://127.0.0.1:8888/space/tray/scene_marvin_900_state" target="_blank"><button>场景页</button></a>
  </span>
</header>
<main>
  <div class="card" id="planCard" style="grid-column:1/-1">
    <h2>🧭 规划结果 · 当前运行动作 / 左右手未来轨迹</h2>
    <div id="planNow" class="plan-now">—</div>
    <div id="planTraj" class="muted">—</div>
  </div>
  <div class="card" id="nowCard">
    <h2>⚡ 当前动作 (action · 摆盘实时)</h2>
    <div class="big" id="actText">—</div>
    <div class="grid" style="margin-top:8px">
      <div class="kv">
        <b>右臂 TCP</b><span id="tcpNow">—</span>
        <b>左臂 TCP</b><span id="tcpNowL">—</span>
      </div>
      <div class="kv">
        <b>右臂 J1–J6</b><span id="qR">—</span>
        <b>左臂 J1–J6</b><span id="qL">—</span>
      </div>
    </div>
  </div>

  <div class="grid">
    <div class="card" id="cmpCard" style="grid-column:1/-1">
      <h2>🎯 当前步目标位姿 vs 🟦 场景当前位姿 (同行对齐对比)</h2>
      <div id="poseCmp" class="muted">—</div>
    </div>
  </div>

  <div class="grid">
    <div class="card" style="grid-column:1/-1"><h2>🎯 感知结果 · 物体 bounding box</h2><div id="percCard" class="muted">—</div></div>
  </div>

</main>
<script>
const $=id=>document.getElementById(id);
let PAUSED=false, LAST=null, OPEN=new Set(), HOLD=false;
const _HC={};
function setHTML(id, html){ if(_HC[id]===html) return; const el=$(id); if(!el) return; el.innerHTML=html; _HC[id]=html; }
function setText(id, txt){ const s=String(txt==null?'':txt); if(_HC['t_'+id]===s) return; const el=$(id); if(!el) return; el.textContent=s; _HC['t_'+id]=s; }
// 选中文字/鼠标拖动时冻结自动重绘: 只更新变化的块, 不反复替换 DOM, 便于选中/复制
document.addEventListener('selectionchange', ()=>{ try{ HOLD = !!(window.getSelection && String(window.getSelection()).trim()); }catch(e){ HOLD=false; } });
document.addEventListener('mousedown', ()=>{ HOLD=true; });
document.addEventListener('mouseup', ()=>{ setTimeout(()=>{ try{ HOLD = !!(window.getSelection && String(window.getSelection()).trim()); }catch(e){ HOLD=false; } }, 80); });
function fmtAge(a){ if(a==null) return '—'; return a<1? (a*1000).toFixed(0)+'ms' : a<60? a.toFixed(1)+'s' : (a/60).toFixed(1)+'min'; }
function tsShort(iso){ if(!iso) return '—'; const m=String(iso).match(/T(\d\d:\d\d:\d\d)/); return m?m[1]:String(iso).slice(0,19); }
function b(v,n){ let s; try{ s=JSON.stringify(v); }catch(e){ s=String(v); } if(s==null) return '—'; return s.length>n? s.slice(0,n)+'…' : s; }
function esc(s){ return String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function kv(el, rows){ el.innerHTML = rows.map(([k,v])=>'<b>'+esc(k)+'</b><span>'+v+'</span>').join(''); }
function badge(st){ const c = st==='ok'?'ok': st==='error'?'err':'warn'; return '<span class="badge '+c+'">'+esc(st||'ok')+'</span>'; }
function copy(txt){ try{ navigator.clipboard.writeText(txt); }catch(e){} }

async function load(){
  if(PAUSED || HOLD) return;
  try{
    const r = await fetch('/space/dataspace/topics.json?t='+Date.now(), {cache:'no-store'});
    const j = await r.json();
    LAST = j; render(j);
    $('liveDot').className='dot'; $('liveTxt').textContent='实时';
  }catch(e){
    $('liveDot').className='dot bad'; $('liveTxt').textContent='断线: '+e.message;
  }
}

function render(j){
  const T = j.topics || {};
  $('seq').textContent = j.seq; $('nt').textContent = j.n_topics;
  $('upd').textContent = tsShort(j.updated_at) + ' · 采集 ' + fmtAge(((j.collector||{}).last_tick_age_s));
  // 当前动作
  const cur = (T['ds.scene.current_action']||{}).value || {};
  const arm = (T['ds.scene.arm']||{}).value || {};
  const der = arm.derived || {};
  const actRec = (T['ds.scene.action']||{}).value || {};
  const eng = cur.engine || {};
  const connOn = !!cur.page_connected;
  $('connDot').className = 'dot' + (connOn? '' : ' bad');
  $('connTxt').textContent = connOn? ('场景页 已连接 · 端口 '+(cur.source_port||8888)) : ('场景页 未连接'+(cur.page_age_s!=null? (' · 最近上报 '+fmtAge(cur.page_age_s)+'前') : ''));
  if(cur.action_text) $('actText').textContent = cur.action_text;
  else if(connOn) $('actText').textContent = '(空闲 · 场景页已连接，等待指令)';
  else { const _u=((document.getElementById('dsSource')&&document.getElementById('dsSource').value)||'http://127.0.0.1:8888/space/tray/scene_marvin_900_state'); $('actText').innerHTML='场景页未连接'+(cur.last_action_text? ('（最近上报：'+esc(cur.last_action_text)+'）') : '')+' — 请打开 <a href="'+esc(_u)+'" target="_blank" style="color:#58a6ff;text-decoration:underline;word-break:break-all">'+esc(_u)+'</a>'; }
  if(cur.last_action_text) $('actText').title = '最近动作: '+cur.last_action_text;
  $('tcpNow').textContent = JSON.stringify(cur.tcp_R||der.R_tcp||null);
  $('tcpNowL').textContent = JSON.stringify(cur.tcp_L||der.L_tcp||null);
  $('qR').textContent = JSON.stringify(der.R_q_deg||null);
  $('qL').textContent = JSON.stringify(der.L_q_deg||null);
  // 当前步目标位姿 vs 场景当前位姿 (同一场景 base_link 坐标系): 同类字段同一行左右对齐
  const tp = (T['ds.scene.step_target']||{}).value || {};
  const rp = (T['ds.scene.robot_pose']||{}).value || {};
  const armPage = (arm && arm.page) || {};
  function quatAxis(q){
    if(!Array.isArray(q) || q.length<4) return null;
    const w=+q[0], x=+q[1], y=+q[2], z=+q[3];
    return [2*(x*z+w*y), 2*(y*z-w*x), 1-2*(x*x+y*y)].map(v=>+v.toFixed(4));
  }
  function pct(v){ return (v==null || v==='') ? '—' : String(v); }
  function fmtArr(v, n){
    if(!Array.isArray(v)) return pct(v);
    return '[' + v.map(x=>{ const f=Number(x); return isFinite(f) ? f.toFixed(n) : '—'; }).join(', ') + ']';
  }
  const tpOk = !!(tp && tp.ok);
  const sdNow = (tpOk && tp.side) ? tp.side : 'R';
  const sp = armPage[sdNow] || {};
  const spXyz = sp.tcp || (sdNow==='R'?cur.tcp_R:cur.tcp_L) || null;
  const spRpy = sp.rpy_deg || null;
  const spQuat = sp.quat_wxyz || null;
  const spAxis = sp.tool_axis || quatAxis(spQuat);
  const spOk = !!(spXyz && spXyz.length>=3);
  const spMouth = Number(sp.mouth||0);
  const spSuction = (spOk && spMouth>0) ? [spXyz[0], spXyz[1], spXyz[2]-spMouth] : spXyz;
  const tgtSuction = tpOk && tp.xyz ? tp.xyz : null;
  const tgtTcp = tpOk ? (tp.tcp_xyz || tp.xyz) : null;
  const tgtStep = tpOk
    ? ((tp.mode==='live'?'实时执行目标':'规划步骤')+' · '+(tp.side||'')+
       (tp.step!=null?(' · 第 '+(tp.step_i!=null?tp.step_i:tp.step)+' 步'):'')+
       ' · '+(tp.wp_name||tp.name||'—')+(tp.active_index!=null?' #'+(tp.active_index+1):'')+
       (tp.paused?' · ⏸ 已暂停':''))
    : (tp && tp.err ? tp.err : '— 场景页未上报当前步目标');
  const rowsCmp = [
    ['当前步 / 目标点', tgtStep, spOk ? ('场景当前 · '+sdNow+' 臂') : '— 场景未上报当前臂'],
    ['吸取点 xyz (mm) · 吸嘴端面', tgtSuction ? fmtArr(tgtSuction,2) : '—', spSuction ? fmtArr(spSuction,2) : '—'],
    ['TCP 控制点 xyz (mm)', tgtTcp ? fmtArr(tgtTcp,2) : '—', spOk ? fmtArr(spXyz,2) : '—'],
    ['rpy (deg)', tpOk && tp.rpy_deg ? fmtArr(tp.rpy_deg,2) : '—', spRpy ? fmtArr(spRpy,2) : '—'],
    ['quat wxyz', tpOk && tp.quat_wxyz ? fmtArr(tp.quat_wxyz,5) : '—', spQuat ? fmtArr(spQuat,5) : '—'],
    ['tool_axis', tpOk && tp.tool_axis ? fmtArr(tp.tool_axis,4) : '—', spAxis ? fmtArr(spAxis,4) : '—'],
    ['grip / 状态', tpOk ? ((tp.grip!=null?String(tp.grip):'—')+(tp.paused?' · ⏸ 暂停':'')) : '—',
      spOk ? ((tp.paused?'⏸ 已暂停':(cur.busy?'执行中':'空闲'))+(cur.driving&&cur.driving[sdNow]?' · driving':'')) : '—'],
    ['frame', tpOk ? 'base_link (场景模型)' : '—', spOk ? 'base_link (场景模型)' : '—'],
    ['来源', tpOk ? (tp.source||'—') : '—', spOk ? ('场景页 arm_state '+sdNow+' q→FK') : '—'],
    ['帧龄 / 更新', tpOk && tp.page_age_s!=null ? fmtAge(tp.page_age_s)+'前' : '—',
      cur.page_age_s!=null ? fmtAge(cur.page_age_s)+'前' : '—']
  ];
  const rtTxt = (rp && rp.ok)
    ? ('真机 tcp_out (独立 base_link，页面仿真不下发真机，与上方不同坐标系不可直接比)：xyz '+JSON.stringify(rp.xyz_mm)+
       ' mm · rpy '+JSON.stringify(rp.rpy_deg)+'° · 帧龄 '+fmtAge(rp.file_age_s))
    : ('真机 tcp_out: '+(rp && rp.err ? rp.err : '—'));
  setHTML('poseCmp',
    '<div class="cmp">' +
    '<div class="h">字段</div><div class="h">🎯 当前步目标位姿</div><div class="h">🟦 场景当前位姿</div>' +
    rowsCmp.map(r=>'<div class="k">'+esc(r[0])+'</div><div class="v">'+esc(pct(r[1]))+'</div><div class="v">'+esc(pct(r[2]))+'</div>').join('') +
    '</div>' +
    '<div class="muted" style="margin-top:7px;font-size:11px">'+esc(rtTxt)+'</div>' +
    '<div class="muted" style="margin-top:3px;font-size:11px">场景仿真 TCP：R '+esc(JSON.stringify(armPage.R&&armPage.R.tcp||cur.tcp_R||der.R_tcp||null))+
      ' · L '+esc(JSON.stringify(armPage.L&&armPage.L.tcp||cur.tcp_L||der.L_tcp||null))+'</div>');
  // 感知
  const per = (T['ds.scene.perception']||{}).value || {};
  const bxs = per.boxes || [];
  if(!bxs.length){ setHTML('percCard', '<span class="muted">'+esc(per.note || '暂无感知结果')+'</span>'); }
  else {
    setHTML('percCard', '<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">' + ['R','L'].map(sd=>{
      const rows = bxs.filter(x=>x.side===sd);
      const body = rows.length? rows.map(x=>'<div class="wp" style="margin-bottom:4px"><b>'+esc(x.cls||'')+'</b><br>bbox_2d '+esc(JSON.stringify(x.bbox_2d))+'<br>center '+esc(JSON.stringify(x.center_mm))+'</div>').join('') : '<span class="muted">无检测</span>';
      return '<div><div class="muted" style="margin-bottom:4px"><b>'+sd+' 臂</b> · '+rows.length+' 个</div><div style="max-height:320px;overflow:auto">'+body+'</div></div>';
    }).join('') + '</div>');
  }
  // 规划结果: 当前运行动作高亮并置顶, 其余轨迹按原顺序
  const tr = (T['ds.scene.trajectory']||{}).value || {};
  const trSides = (tr.sides||[]);
  const nowAct = cur.action_text || cur.last_action_text || '';
  const planNowHtml = '<b>▶ 当前正在运行的动作</b>：' + (nowAct? esc(nowAct) : (tpOk? esc(tgtStep) : '—')) +
    (tpOk ? '<div class="pn-sub">目标：' + esc(tgtStep) + ' · 目标点 xyz ' + esc(tp.xyz?JSON.stringify(tp.xyz):'—') + ' · 侧 ' + esc(tp.side||'—') + '</div>' : '');
  setHTML('planNow', planNowHtml);
  if(trSides.length){
    function _wpDist(a,b){ if(!Array.isArray(a)||!Array.isArray(b)) return 1e9; return Math.hypot((+a[0])-(+b[0]),(+a[1])-(+b[1]),(+a[2])-(+b[2])); }
    function _findActiveStep(sd, steps){
      if(!tpOk || !steps || !steps.length) return null;
      const tpSide=String(tp.side||'').toUpperCase();
      if(tpSide && String(sd.arm||'').toUpperCase()!==tpSide) return null;
      const si = (tp.step_i!=null) ? Number(tp.step_i) : (tp.step!=null ? Number(tp.step) : null);
      if(si!=null && isFinite(si)){ const hit=steps.find(st=>Number(st.i)===si); if(hit) return hit; }
      if(Array.isArray(tp.xyz)){
        let best=null, bd=1e9;
        steps.forEach(st=>{ (st.wps||[]).forEach(w=>{ const d=_wpDist(w.xyz, tp.xyz); if(d<bd){ bd=d; best=st; } }); });
        if(best && bd<=20) return best;
      }
      return null;
    }
    const activeSide = tpOk ? String(tp.side||'').toUpperCase() : '';
    const sidesSorted = trSides.slice().sort((a,b)=>{
      const aa=(String(a.arm||'').toUpperCase()===activeSide)?0:1, bb=(String(b.arm||'').toUpperCase()===activeSide)?0:1;
      return aa-bb;
    });
    const planHtml = '<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(420px,1fr))">' + sidesSorted.map(sd=>{
      const steps = sd.steps || [];
      const sideUp = String(sd.arm||'').toUpperCase();
      const isLiveSide = tpOk && tp.live && activeSide===sideUp;
      const active = _findActiveStep(sd, steps);
      let ordered = steps.slice();
      if(active){ const ai=ordered.findIndex(st=>Number(st.i)===Number(active.i)); if(ai>0){ const a=ordered.splice(ai,1)[0]; ordered=[a].concat(ordered); } }
      const liveHtml = isLiveSide ? ('<div class="wp active" style="margin-bottom:3px"><span class="runTag">▶ 正在运行</span>'+
        '<b>实时执行目标 · '+esc(tp.wp_name||tp.tag||'move')+'</b> '+esc(tp.tag||'')+'<br>'+
        'xyz '+esc(JSON.stringify(tp.xyz||[]))+(tp.grip!=null?' · grip='+esc(String(tp.grip)):'')+
        (tp.paused?' · ⏸ 已暂停':'')+'</div>') : '';
      const htmlSteps = liveHtml + ordered.map(st=>{
        const act = !!(active && Number(st.i)===Number(active.i));
        const wps = (st.wps||[]).map(w=>esc(w.n)+' '+esc(JSON.stringify(w.xyz))+(w.rpy_deg?' rpy='+esc(JSON.stringify(w.rpy_deg)):'')).join(' → ');
        return '<div class="wp'+(act?' active':'')+'" style="margin-bottom:3px">'+(act?'<span class="runTag">▶ 正在运行</span>':'')+
          '<b>'+esc(String(st.i))+'. '+esc(st.kind||'')+'/'+esc(st.phase||'')+'</b> '+esc(st.mod_id||'')+'<br>'+wps+'</div>';
      }).join('');
      return '<div><div class="muted" style="margin-bottom:4px"><b>'+esc(sd.arm)+' 臂</b> · '+steps.length+' 步'+(activeSide===sideUp?' · ▶ 当前运行侧（置顶高亮）':'')+'</div>'+
        '<div style="max-height:300px;overflow:auto;user-select:text">'+htmlSteps+'</div></div>';
    }).join('') + '</div>';
    setHTML('planTraj', planHtml);
  } else { setHTML('planTraj', '—'); }
}


(function(){
  const DEF='http://127.0.0.1:8888/space/tray/scene_marvin_900_state';
  const inp=document.getElementById('dsSource'), op=document.getElementById('dsSourceOpen'), sp=document.getElementById('dsScenePage');
  try{ const v=localStorage.getItem('ds_source_url'); if(v) inp.value=v; }catch(e){}
  const sync=()=>{ const v=String(inp.value||'').trim()||DEF; inp.value=v; if(op) op.href=v; if(sp) sp.href=v; try{ localStorage.setItem('ds_source_url',v); }catch(e){} };
  inp.addEventListener('change',sync);
  inp.addEventListener('keydown',e=>{ if(e.key==='Enter'){ sync(); window.open(inp.value,'_blank'); } });
  sync();
})();
$('btnPause').onclick = ()=>{ PAUSED=!PAUSED; $('btnPause').textContent = PAUSED? '继续刷新' : '暂停刷新'; };
$('btnCopyAll').onclick = ()=>{ if(LAST) copy(JSON.stringify(LAST)); $('btnCopyAll').textContent='已复制'; setTimeout(()=>$('btnCopyAll').textContent='复制全部 JSON',1200); };
load(); setInterval(load, 500);
</script></body></html>
"""


def page_bytes():
    return PAGE.encode("utf-8")

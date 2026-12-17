# -*- coding: utf-8 -*-
"""VEH.5.422 物理世界导航服务 · /space/tray/scene/nav

把 /space/tray/scene 场景里的“物理世界导航”统一到本服务:
  - 红车 / 蓝车移动导航 (move: cart=red|blue, target=station|fwd|aft|park)
  - 换车 (swap: 站台车与停放车对开, 不交叉)
  - 蓝车 tray 盘上车 (load_blue / load)
  - 红车 tray 盘下车 (unload_red / unload)

执行链路: 本服务 (VEH.5.422 的 hook 服务) → space_scene_cmd 指令通道
→ /space/tray/scene 页面 80ms 轮询 → 场景内真实 Three.js 车体移动/料盘飞运
→ cmd_ack 回传结果 (含车位置、车位、料盘数、路点) → 本服务落盘取证。

协议:
  GET  /space/tray/scene/nav             状态 (有页面连接时实时向场景查一次 status)
  GET  /space/tray/scene/nav.json        同上
  GET  /space/nav, /space/nav.json       别名
  POST /space/tray/scene/nav              {action:"status|move|swap|load_blue|unload_red",
                                          cart?, target?, speed?, wait?}
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

import space_scene_cmd as _CMD

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "zmax_data")
HOOKS_PATH = os.path.join(DATA_DIR, "state_space_hooks.json")
LAST_PATH = os.path.join(DATA_DIR, "space_nav_last.json")

NODE_ID = "VEH.5.422"
NAV_SERVICE = "/space/tray/scene/nav"
ALIASES = {"/space/tray/scene/nav", "/space/tray/scene/nav.json",
           "/space/nav", "/space/nav.json"}
_LOCK = threading.RLock()

_ACTION_ALIASES = {
    "": "status", "status": "status", "state": "status", "nav_status": "status",
    "move": "move", "nav_move": "move", "goto": "move", "navigate": "move",
    "swap": "swap", "nav_swap": "swap", "swap_cart": "swap",
    "load_blue": "load_blue", "load": "load_blue", "cart_load": "load_blue",
    "blue_load": "load_blue", "load_cart": "load_blue",
    "unload_red": "unload_red", "unload": "unload_red", "cart_unload": "unload_red",
    "red_unload": "unload_red", "unload_cart": "unload_red",
}
_TIMEOUTS = {
    "status": 8.0, "move": 60.0, "swap": 100.0,
    "load_blue": 70.0, "unload_red": 70.0,
}


def _read_hooks():
    try:
        with open(HOOKS_PATH, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:                                              # noqa: BLE001
        return {}


def _node_entry():
    d = _read_hooks()
    nodes = d.get("nodes") if isinstance(d.get("nodes"), dict) else d
    ent = nodes.get(NODE_ID)
    return ent if isinstance(ent, dict) else None


def _node_enabled(ent=None):
    ent = ent if isinstance(ent, dict) else _node_entry()
    if not ent:
        return False, "节点 VEH.5.422 尚未注册/hook"
    if ent.get("state") not in ("enabled", "hooked"):
        return False, "节点 VEH.5.422 当前是 %s，未启用" % ent.get("state")
    svc = str(ent.get("service") or "").rstrip("/")
    if svc != NAV_SERVICE:
        return False, "节点 VEH.5.422 hook 指向 %s，不是 %s" % (svc or "(空)", NAV_SERVICE)
    return True, ""


def _write_last(obj):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = LAST_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        os.replace(tmp, LAST_PATH)
    except Exception:                                              # noqa: BLE001
        pass


def _read_last():
    try:
        with open(LAST_PATH, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except Exception:                                              # noqa: BLE001
        return None


def _page_info():
    snap = _CMD.snapshot(include_history=1)
    return {
        "page_connected": bool(snap.get("page_connected")),
        "page_age_s": snap.get("page_age_s"),
        "page_seq": snap.get("page_seq"),
        "cmd_seq": snap.get("seq"),
        "pending": snap.get("pending"),
        "running": snap.get("running"),
        "page": {k: v for k, v in (snap.get("page") or {}).items()
                 if k in ("ts", "action", "busy", "driving", "active", "lastCmd")},
    }


def _normalize_action(raw):
    a = str(raw or "").strip().lower()
    return _ACTION_ALIASES.get(a, a)


def nav_api(body=None):
    """POST /space/tray/scene/nav: 经 VEH.5.422 导航服务执行一件物理世界导航动作."""
    body = body if isinstance(body, dict) else {}
    t0 = time.time()
    action = _normalize_action(body.get("action"))
    ent = _node_entry()
    out = {"ok": False, "service": NAV_SERVICE, "node_id": NODE_ID,
           "action": action, "hook": ent, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    if action == "status":
        # 状态查询也只在节点启用后走 (调用方是 422 或页面按钮)
        pass
    else:
        # 兼容别名: 页面/外部统一映射
        pass
    enabled, why = _node_enabled(ent)
    if not enabled:
        out["err"] = why
        out["elapsed_ms"] = round((time.time() - t0) * 1000, 1)
        _write_last(out)
        return out
    if action not in _TIMEOUTS:
        out["err"] = "unknown nav action: %s (支持 status/move/swap/load_blue/unload_red)" % action
        out["elapsed_ms"] = round((time.time() - t0) * 1000, 1)
        return out
    p = _page_info()
    out["scene_link"] = p
    if not p["page_connected"]:
        out["err"] = "场景页未连接: 先打开 /space/tray/scene (page_age_s=%s)" % p.get("page_age_s")
        out["elapsed_ms"] = round((time.time() - t0) * 1000, 1)
        _write_last(out)
        return out
    # 提交场景指令
    kw = {"action": action}
    for k in ("cart", "target", "speed"):
        if body.get(k) is not None:
            kw[k] = body.get(k)
    if action == "move":
        if body.get("cart") is None or body.get("target") is None:
            out["err"] = "move 需要 cart=red|blue 且 target=station|fwd|aft|park"
            out["elapsed_ms"] = round((time.time() - t0) * 1000, 1)
            return out
    cmd = _CMD.submit("nav", **kw)
    out["cmd_id"] = cmd["id"]
    if body.get("wait") is False:
        out["ok"] = True
        out["queued"] = True
        out["elapsed_ms"] = round((time.time() - t0) * 1000, 1)
        _write_last(out)
        return out
    w = _CMD.wait_cmd(cmd["id"], timeout=float(body.get("timeout") or _TIMEOUTS[action]))
    res = (w.get("result") or {}) if isinstance(w.get("result"), dict) else {}
    ok = bool(w.get("ok")) and bool(res.get("ok", True))
    out["ok"] = ok
    out["cmd_id"] = cmd["id"]
    out["cmd_status"] = w.get("status")
    out["wait_ms"] = w.get("wait_ms")
    out["scene_result"] = res
    out["state"] = res.get("state")
    if res.get("route") is not None:
        out["route"] = res.get("route")
    if res.get("stat"):
        out["stat"] = res.get("stat")
    if not ok:
        out["err"] = w.get("err") or res.get("err") or res.get("stat") or "导航动作失败"
    out["scene_after"] = _page_info()
    out["elapsed_ms"] = round((time.time() - t0) * 1000, 1)
    _write_last(out)
    return out


def status_payload(live=True):
    """GET /space/tray/scene/nav: 节点 + 页面链接 + 场景导航状态 (实时查一次, 失败回缓存)."""
    ent = _node_entry()
    enabled, why = _node_enabled(ent)
    p = _page_info()
    out = {"ok": True, "service": NAV_SERVICE, "node_id": NODE_ID,
           "name": "物理世界导航", "enabled": enabled, "why": why or None,
           "hook": ent, "scene_link": p,
           "actions": ["status", "move", "swap", "load_blue", "unload_red"],
           "move_targets": ["station", "fwd", "aft", "park"],
           "note": "红/蓝车移动 + 红车 tray 下车 + 蓝车 tray 上车 均经 VEH.5.422 导航服务",
           "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    if live and enabled and p["page_connected"]:
        r = nav_api({"action": "status"})
        out["ok"] = bool(r.get("ok"))
        if not r.get("ok"):
            out["err"] = r.get("err")
        out["state"] = r.get("state")
        out["scene_result"] = r.get("scene_result")
        out["cmd_id"] = r.get("cmd_id")
        out["elapsed_ms"] = r.get("elapsed_ms")
        out["scene_link"] = r.get("scene_after") or p
    else:
        last = _read_last() or {}
        if last.get("state"):
            out["state"] = last.get("state")
            out["cached"] = True
            out["last_at"] = last.get("at")
    out["last"] = {k: v for k, v in (_read_last() or {}).items()
                   if k in ("action", "ok", "at", "cmd_id", "err", "elapsed_ms", "stat")}
    return out

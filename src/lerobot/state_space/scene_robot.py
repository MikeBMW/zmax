# -*- coding: utf-8 -*-
"""SceneRobot — one unified robot object for the tray-scene simulation arms.

Usage::

    from lerobot.state_space import SceneRobot

    robot = SceneRobot()                         # http://127.0.0.1:8888
    robot.leftArm.set_q_deg([-31,-21.3,-108.6,-130.1,79.1,-6.4])
    robot.rightArm.jog(1, +5)                    # J1 +5 deg, waits for ack
    robot.rightArm.move_tcp([820, -260, 150])
    print(robot.leftArm.tcp, robot.leftArm.q_deg)
    robot.home()                                 # both arms -> saved/default home

Transport: HTTP to the 8888 scene command queue (``POST /space/skill/exec`` →
``space_scene_cmd`` → ``/space/tray/scene/cmd.json`` → scene page
``_execSceneCmd`` → ``_driveQ``).  ``real_send`` stays false: this drives the
Three.js simulation arms only, never the physical robot.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from .errors import (RobotCommandError, RobotTimeoutError, ValidationError)

DEFAULT_BASE_URL = "http://127.0.0.1:8888"
HOME_Q_DEG = [-31.0, -21.3, -108.6, -130.1, 79.1, -6.4]
_SIDE_ALIASES = {"l": "L", "left": "L", "leftarm": "L", "left_arm": "L",
                 "r": "R", "right": "R", "rightarm": "R", "right_arm": "R"}


def _norm_side(side):
    k = str(side or "").strip().lower().replace("-", "").replace(" ", "")
    if k not in _SIDE_ALIASES:
        raise ValidationError("side/arm must be leftArm|rightArm|L|R, got %r" % (side,))
    return _SIDE_ALIASES[k]


def _six(v, name):
    if not isinstance(v, (list, tuple)) or len(v) != 6:
        raise ValidationError("%s must be a 6-element list" % name)
    try:
        out = [float(x) for x in v]
    except (TypeError, ValueError):
        raise ValidationError("%s values must be numeric" % name)
    if any(x != x or x in (float("inf"), float("-inf")) for x in out):
        raise ValidationError("%s values must be finite" % name)
    return out


def _three(v, name):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise ValidationError("%s must be a 3-element [x,y,z] list (mm)" % name)
    try:
        out = [float(x) for x in v]
    except (TypeError, ValueError):
        raise ValidationError("%s values must be numeric" % name)
    return out


class Arm:
    """One 6-DoF arm (``robot.leftArm`` / ``robot.rightArm``)."""

    def __init__(self, robot, side):
        self._robot = robot
        self.side = _norm_side(side)

    def __repr__(self):
        return "<Arm %s>" % ("leftArm" if self.side == "L" else "rightArm")

    @property
    def name(self):
        return "leftArm" if self.side == "L" else "rightArm"

    # ── observation ────────────────────────────────────────────────────────
    def state(self):
        st = self._robot.status()
        return st["arms"][self.side]

    @property
    def q(self):
        return list(self.state().get("q") or [])

    @property
    def q_deg(self):
        return list(self.state().get("q_deg") or [])

    @property
    def tcp(self):
        return list(self.state().get("tcp") or [])

    # ── commands ───────────────────────────────────────────────────────────
    def set_q(self, q_rad, *, dur_ms=120, wait=True, timeout=None):
        q = _six(q_rad, "q")
        return self._send({"op": "joint", "side": self.side, "q": q,
                           "dur_ms": float(dur_ms)}, wait=wait, timeout=timeout)

    def set_q_deg(self, q_deg, *, dur_ms=120, wait=True, timeout=None):
        q = _six(q_deg, "q_deg")
        return self._send({"op": "joint", "side": self.side, "q_deg": q,
                           "dur_ms": float(dur_ms)}, wait=wait, timeout=timeout)

    def jog(self, joint, delta_deg, *, dur_ms=120, wait=True, timeout=None):
        """Jog one joint (J1..J6 = 1..6) by ``delta_deg`` from the live pose."""
        try:
            j = int(joint)
        except (TypeError, ValueError):
            raise ValidationError("joint must be an integer 1..6 (J1..J6)")
        if j < 1 or j > 6:
            raise ValidationError("joint must be 1..6 (J1..J6), got %r" % (joint,))
        try:
            d = float(delta_deg)
        except (TypeError, ValueError):
            raise ValidationError("delta_deg must be numeric")
        cur = self.q_deg
        if len(cur) != 6:
            raise RobotCommandError("arm state unavailable: q_deg not reported for %s" % self.name)
        cur[j - 1] = round(cur[j - 1] + d, 3)
        return self.set_q_deg(cur, dur_ms=dur_ms, wait=wait, timeout=timeout)

    def move_tcp(self, xyz, *, dur_ms=200, wait=True, timeout=None):
        p = _three(xyz, "xyz")
        return self._send({"op": "tcp", "side": self.side, "xyz": p,
                           "dur_ms": float(dur_ms)}, wait=wait, timeout=timeout)

    def home(self, *, dur_ms=600, wait=True, timeout=None):
        """Move to the saved default pose (falls back to HOME_Q_DEG)."""
        hp = self._robot.home_pose()
        q_deg = hp.get(self.side) or HOME_Q_DEG
        return self.set_q_deg(q_deg, dur_ms=dur_ms, wait=wait, timeout=timeout)

    def wait_idle(self, timeout=10.0, poll_s=0.1):
        """Block until the scene page reports this arm not busy/driving."""
        t0 = time.time()
        while True:
            st = self._robot.status()
            driving = (st.get("driving") or {}).get(self.side, False)
            if not st.get("busy") and not driving:
                return True
            if time.time() - t0 > float(timeout):
                return False
            time.sleep(poll_s)

    def _send(self, payload, *, wait, timeout):
        return self._robot._command(payload, wait=wait, timeout=timeout)


class SceneRobot:
    """Single robot facade owning both arms of the tray-scene page."""

    name = "zmax_tray_scene_robot"
    real_send = False

    def __init__(self, base_url=None, *, timeout=10.0, wait_timeout=8.0):
        base = base_url or os.environ.get("ZMAX_SPACE_BASE") or DEFAULT_BASE_URL
        self.base_url = str(base).rstrip("/")
        self.timeout = float(timeout)
        self.wait_timeout = float(wait_timeout)
        self.leftArm = Arm(self, "L")
        self.rightArm = Arm(self, "R")
        self.L = self.leftArm
        self.R = self.rightArm

    # ── transport ──────────────────────────────────────────────────────────
    def _http(self, method, path, body=None, timeout=None):
        url = self.base_url + path
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as f:
                raw = f.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                out = json.loads(raw)
            except Exception:                                        # noqa: BLE001
                out = {"ok": False, "err": "HTTP %s: %s" % (e.code, raw[:200])}
            if not isinstance(out, dict):
                out = {"ok": False, "err": "HTTP %s" % e.code}
            out.setdefault("ok", False)
            return out
        except urllib.error.URLError as e:
            raise RobotCommandError("cannot reach %s: %s" % (self.base_url, e.reason))
        except Exception as e:                                       # noqa: BLE001
            raise RobotCommandError("HTTP %s %s failed: %s" % (method, path, e))
        try:
            out = json.loads(raw)
        except Exception as e:                                       # noqa: BLE001
            raise RobotCommandError("invalid JSON from %s: %s" % (path, e))
        if not isinstance(out, dict):
            raise RobotCommandError("unexpected response from %s" % path)
        return out

    def _get(self, path):
        return self._http("GET", path)

    def _post(self, path, body):
        return self._http("POST", path, body)

    # ── observation ────────────────────────────────────────────────────────
    def status(self):
        raw = self._get("/space/tray/scene/arm_state.json")
        if raw.get("ok") is False:
            raise RobotCommandError(raw.get("err") or "scene arm_state unavailable")
        page = raw.get("page") if isinstance(raw.get("page"), dict) else {}
        arms = {}
        for side in ("L", "R"):
            src = page.get(side) if isinstance(page.get(side), dict) else {}
            arms[side] = {"q": list(src.get("q") or []),
                          "q_deg": list(src.get("q_deg") or []),
                          "tcp": list(src.get("tcp") or [])}
        connected = bool(raw.get("page_connected"))
        if not connected and not page:
            connected = False
        return {
            "ok": True,
            "robot": self.name,
            "real_send": False,
            "connected": connected,
            "page_age_s": raw.get("page_age_s"),
            "client": raw.get("client") or page.get("client"),
            "busy": bool(page.get("busy")),
            "driving": page.get("driving") or {"L": False, "R": False},
            "action": page.get("action") or "",
            "arms": arms,
            "leftArm": arms["L"],
            "rightArm": arms["R"],
            "L": arms["L"],
            "R": arms["R"],
            "updated_at": page.get("ts"),
        }

    def state(self):
        return self.status()

    def arm(self, side):
        s = _norm_side(side)
        return self.leftArm if s == "L" else self.rightArm

    def home_pose(self):
        raw = self._get("/space/tray/scene/home")
        if raw.get("ok") is False:
            return {"saved": False}
        out = {"saved": bool(raw.get("saved"))}
        for side in ("L", "R"):
            v = raw.get(side)
            if isinstance(v, (list, tuple)) and len(v) == 6:
                out[side] = _six(v, side)
        if raw.get("saved_at"):
            out["saved_at"] = raw.get("saved_at")
        return out

    # ── commands ───────────────────────────────────────────────────────────
    def _command(self, payload, *, wait=True, timeout=None):
        body = dict(payload)
        body["wait"] = bool(wait)
        if wait:
            body["timeout"] = float(timeout if timeout is not None else self.wait_timeout)
        out = self._post("/space/skill/exec", body)
        cmd = out.get("cmd") if isinstance(out.get("cmd"), dict) else {}
        res = out.get("result") if isinstance(out.get("result"), dict) else {}
        if wait and res.get("timeout"):
            raise RobotTimeoutError(res.get("err") or "scene page did not pick up the command",
                                    detail={"cmd_id": cmd.get("id"), "side": body.get("side")})
        if not out.get("ok"):
            raise RobotCommandError(out.get("err") or res.get("err") or "scene command rejected",
                                    detail={"node_id": out.get("node_id"), "cmd": cmd, "result": res})
        if wait and not res.get("ok"):
            raise RobotCommandError(res.get("err") or "scene command failed",
                                    detail={"cmd_id": cmd.get("id"), "result": res})
        norm = {
            "ok": True,
            "real_send": False,
            "command_id": (res.get("id") if res.get("id") is not None else cmd.get("id")),
            "kind": cmd.get("kind") or payload.get("op"),
            "side": payload.get("side"),
            "accepted": True,
            "waited": bool(wait),
        }
        q = res.get("q") or res.get("q_rad")
        if isinstance(q, (list, tuple)) and len(q) == 6:
            norm["q_rad"] = [float(x) for x in q]
            norm["q_deg"] = [round(float(x) * 180.0 / 3.141592653589793, 3) for x in q]
        if isinstance(res.get("tcp"), (list, tuple)) and len(res["tcp"]) == 3:
            norm["tcp"] = [float(x) for x in res["tcp"]]
        if res.get("err_mm") is not None:
            norm["err_mm"] = res.get("err_mm")
        if wait:
            norm["raw"] = res
        return norm

    def home(self, *, dur_ms=600, wait=True, timeout=None):
        """Move both arms home sequentially."""
        out = {}
        for a in (self.leftArm, self.rightArm):
            out[a.name] = a.home(dur_ms=dur_ms, wait=wait, timeout=timeout)
        return {"ok": True, "leftArm": out["leftArm"], "rightArm": out["rightArm"]}

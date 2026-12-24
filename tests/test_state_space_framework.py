# -*- coding: utf-8 -*-
"""Contract tests for lerobot.state_space (run: pytest tests/test_state_space_framework.py
or PYTHONPATH=src:tools python -m unittest tests.test_state_space_framework)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import math

from lerobot.state_space import (API_VERSION, FRAMEWORK_VERSION, FlowGraph,
                                 NotFoundError, RobotTimeoutError, SceneRobot,
                                 StateSpaceRuntime, ValidationError, get_runtime,
                                 handle_get, handle_post)


class FlowGraphTest(unittest.TestCase):
    def test_real_flow_loads_and_validates(self):
        g = FlowGraph.load()
        self.assertEqual(len(g.nodes), 97)
        self.assertEqual(len(g.links), 253)
        v = g.validate()
        self.assertTrue(v["ok"], v["issues"][:5])
        topo = g.topology()
        self.assertEqual(len(topo["order"]), len(g.nodes))
        self.assertTrue(topo["cyclic"])          # canvas has deliberate feedback loops
        self.assertEqual(len(set(topo["order"])), len(g.nodes))

    def test_tmp_flow_dag_cycle_and_dangling(self):
        raw = {"name": "t", "nodes": [{"id": "A"}, {"id": "B"}, {"id": "C"}],
               "links": [{"f": "A", "t": "B"}, {"f": "B", "t": "C"}, {"f": "C", "t": "B"},
                         {"f": "A", "t": "ZZ"}]}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "flow.json"
            p.write_text(json.dumps(raw), encoding="utf-8")
            g = FlowGraph.load(p)
        topo = g.topology()
        self.assertEqual(topo["order"][0], "A")
        self.assertTrue(topo["cyclic"])
        self.assertEqual(set(topo["unresolved"]), {"B", "C"})
        issues = g.validate()["issues"]
        self.assertEqual([i["code"] for i in issues], ["DANGLING_LINK_TARGET"])
        self.assertEqual(len(g.upstream("B")), 2)
        self.assertEqual(len(g.downstream("A")), 2)


class BusTest(unittest.TestCase):
    def test_publish_get_snapshot_clear(self):
        rt = get_runtime()
        topic = "test.framework.unit"
        rt.bus.publish(topic, {"v": 42}, source="unit-test", status="ok")
        rec = rt.bus.get(topic)
        self.assertEqual(rec["value"], {"v": 42})
        self.assertEqual(rec["source"], "unit-test")
        snap = rt.bus.snapshot(prefix="test.framework", with_value=True)
        self.assertIn(topic, snap["topics"])
        self.assertIn("seq", snap)
        cleared = rt.bus.clear(topic)
        self.assertGreaterEqual(cleared["cleared"], 1)
        with self.assertRaises(NotFoundError):
            rt.bus.require(topic)


class RuntimeTest(unittest.TestCase):
    def test_health_status_node(self):
        rt = StateSpaceRuntime()
        h = rt.health()
        self.assertTrue(h["healthy"])
        self.assertEqual(h["api_version"], API_VERSION)
        self.assertEqual(h["n_nodes"], 97)
        st = rt.status()
        self.assertTrue(st["healthy"])
        self.assertEqual(st["framework"]["version"], FRAMEWORK_VERSION)
        self.assertIn("total", st["hooks"])
        n = rt.node("VEH.5.257")
        self.assertEqual(n["id"], "VEH.5.257")
        self.assertIn("hook", n)
        with self.assertRaises(NotFoundError):
            rt.node("VEH.5.DOES_NOT_EXIST")

    def test_call_unenabled_node_is_rejected(self):
        rt = StateSpaceRuntime()
        nodes = rt.nodes()["nodes"]
        disabled = next((n["id"] for n in nodes if not n["hook"]["enabled"]), None)
        self.assertIsNotNone(disabled)
        with self.assertRaises(Exception):
            rt.call_node(disabled)


class ServiceContractTest(unittest.TestCase):
    def test_envelope_and_routes(self):
        code, out = handle_get("/", {})
        self.assertEqual(code, 200)
        self.assertTrue(out["ok"])
        self.assertEqual(out["api_version"], API_VERSION)
        self.assertEqual(out["service"], "lerobot.state_space")
        self.assertIn("endpoints", out["data"])

        for path in ("/health", "/status", "/flow", "/nodes", "/hooks",
                     "/bus", "/bus/topics", "/openapi.json", "/services"):
            code, out = handle_get(path, {})
            self.assertEqual(code, 200, path)
            self.assertTrue(out["ok"], path)

        code, out = handle_get("/nodes/VEH.5.257", {})
        self.assertEqual(code, 200)
        self.assertEqual(out["data"]["id"], "VEH.5.257")

        code, out = handle_get("/nodes/NOPE", {})
        self.assertEqual(code, 404)
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "NOT_FOUND")

        code, out = handle_get("/no/such/route", {})
        self.assertEqual(code, 404)
        self.assertEqual(out["error"]["code"], "NOT_FOUND")

        code, out = handle_get("/bus", {"max_chars": ["abc"]})
        self.assertEqual(code, 400)
        self.assertEqual(out["error"]["code"], "VALIDATION_ERROR")

    def test_openapi_is_complete(self):
        code, out = handle_get("/openapi.json", {})
        self.assertEqual(code, 200)
        api = out["data"]
        self.assertEqual(api["openapi"], "3.0.3")
        self.assertEqual(api["x-api-version"], API_VERSION)
        for p in ("/health", "/status", "/flow", "/nodes", "/hooks", "/bus",
                  "/bus/call", "/run_hooked", "/openapi.json"):
            self.assertIn(p, api["paths"])
        self.assertEqual(set(api["paths"]["/hooks"].keys()), {"get", "post"})
        self.assertEqual(set(api["paths"]["/hooks/{node_id}"].keys()), {"get", "post"})

    def test_post_validation_and_bus_roundtrip(self):
        code, out = handle_post("/hooks", {"service": "/x"})
        self.assertEqual(code, 400)                      # node_id required
        self.assertEqual(out["error"]["code"], "VALIDATION_ERROR")

        code, out = handle_post("/hooks", {"node_id": "VEH.5.DOES_NOT_EXIST", "service": "/x"})
        self.assertEqual(code, 404)
        self.assertEqual(out["error"]["code"], "NOT_FOUND")

        code, out = handle_post("/bus/clear", {})
        self.assertEqual(code, 400)
        self.assertEqual(out["error"]["code"], "VALIDATION_ERROR")

        code, out = handle_post("/bus/publish",
                                {"topic": "test.framework.post", "value": {"x": 1}})
        self.assertEqual(code, 200)
        code, out = handle_get("/bus/topics/test.framework.post", {})
        self.assertEqual(code, 200)
        self.assertEqual(out["data"]["value"], {"x": 1})
        code, out = handle_post("/bus/clear", {"topic": "test.framework.post"})
        self.assertEqual(code, 200)

        code, out = handle_post("/run_hooked", ["not-an-object"])
        self.assertEqual(code, 400)

        code, out = handle_post("/unknown", {})
        self.assertEqual(code, 404)


class FakeSceneRobot(SceneRobot):
    """Transport-stubbed SceneRobot: verifies the unified robot object API."""

    def __init__(self):
        super().__init__(base_url="http://fake")
        self.calls = []
        self.fail_timeout = False
        self._q = {"L": [0.0] * 6, "R": [1.0] * 6}
        self.saved = {"saved": True,
                      "L": [10, 20, 30, 40, 50, 60],
                      "R": [-10, -20, -30, -40, -50, -60]}

    def _http(self, method, path, body=None, timeout=None):
        from urllib.parse import urlparse
        self.calls.append((method, path, body))
        if path.startswith("http://fake"):
            path = urlparse(path).path
        if method == "GET" and path == "/space/tray/scene/arm_state.json":
            arms = {}
            for s in ("L", "R"):
                arms[s] = {"q": list(self._q[s]),
                           "q_deg": [round(x * 180 / math.pi, 2) for x in self._q[s]],
                           "tcp": [100.0, 200.0, 50.0]}
            page = {"client": "test", "busy": False,
                    "driving": {"L": False, "R": False}, "L": arms["L"], "R": arms["R"]}
            return {"ok": True, "page_connected": True, "page_age_s": 0.05,
                    "client": "test", "page": page}
        if method == "GET" and path == "/space/tray/scene/home":
            return dict(self.saved)
        if method == "POST" and path == "/space/skill/exec":
            if self.fail_timeout:
                return {"ok": False, "cmd": {"id": 9, "kind": body["op"]},
                        "result": {"ok": False, "timeout": True, "err": "timeout waiting"}}
            side = body["side"]
            if body["op"] == "joint":
                if body.get("q_deg") is not None:
                    q = [float(d) * math.pi / 180.0 for d in body["q_deg"]]
                else:
                    q = [float(x) for x in body["q"]]
                self._q[side] = q
            return {"ok": True, "cmd": {"id": 1, "kind": body["op"], "side": side},
                    "result": {"ok": True, "id": 1, "status": "done", "kind": body["op"],
                               "side": side, "q": list(self._q[side]), "tcp": [100.0, 200.0, 50.0]}}
        return {"ok": False, "err": "unexpected %s %s" % (method, path)}


class SceneRobotTest(unittest.TestCase):
    def test_left_and_right_arm_are_separate(self):
        r = FakeSceneRobot()
        self.assertEqual(r.leftArm.side, "L")
        self.assertEqual(r.rightArm.side, "R")
        self.assertIs(r.L, r.leftArm)
        self.assertIs(r.R, r.rightArm)
        r.leftArm.set_q_deg([0, 0, 0, 0, 0, 0])
        self.assertEqual(r.rightArm.q, [1.0] * 6)
        r.rightArm.set_q_deg([10, 10, 10, 10, 10, 10])
        self.assertEqual(r.rightArm.q_deg, [10.0] * 6)
        self.assertEqual(r.leftArm.q_deg, [0.0] * 6)
        posts = [c for c in r.calls if c[0] == "POST"]
        self.assertEqual([(p[2]["side"], p[2]["op"]) for p in posts],
                         [("L", "joint"), ("R", "joint")])

    def test_jog_uses_live_pose_and_validates_joint(self):
        r = FakeSceneRobot()
        out = r.rightArm.jog(1, 5)
        self.assertTrue(out["ok"])
        self.assertEqual(out["side"], "R")
        self.assertAlmostEqual(out["q_deg"][0], 180.0 / math.pi + 5, places=2)
        with self.assertRaises(ValidationError):
            r.rightArm.jog(7, 5)
        with self.assertRaises(ValidationError):
            r.rightArm.jog(0, 5)

    def test_tcp_home_status_and_timeout(self):
        r = FakeSceneRobot()
        out = r.leftArm.move_tcp([120, 230, 140])
        self.assertEqual(out["kind"], "tcp")
        self.assertEqual(out["tcp"], [100.0, 200.0, 50.0])
        st = r.status()
        self.assertTrue(st["connected"])
        self.assertEqual(st["leftArm"]["q_deg"], r.leftArm.q_deg)
        h = r.home()
        self.assertEqual(h["leftArm"]["q_deg"], [10.0, 20.0, 30.0, 40.0, 50.0, 60.0])
        self.assertEqual(h["rightArm"]["q_deg"], [-10.0, -20.0, -30.0, -40.0, -50.0, -60.0])
        r.fail_timeout = True
        with self.assertRaises(RobotTimeoutError):
            r.leftArm.set_q_deg([0] * 6)

    def test_service_robot_routes_validation(self):
        code, out = handle_get("/robot", {})
        self.assertEqual(code, 200)
        self.assertTrue(out["ok"])
        self.assertIn("arms", out["data"])
        code, out = handle_get("/robot/arms/leftArm", {})
        self.assertEqual(code, 200)
        code, out = handle_get("/robot/arms/NOPE", {})
        self.assertEqual(code, 400)
        self.assertEqual(out["error"]["code"], "VALIDATION_ERROR")
        code, out = handle_post("/robot/arms/L/jog", {"joint": 1})
        self.assertEqual(code, 400)
        self.assertEqual(out["error"]["code"], "VALIDATION_ERROR")
        code, out = handle_post("/robot/arms/L/q", {})
        self.assertEqual(code, 400)
        code, out = handle_post("/robot/arms/L/tcp", {})
        self.assertEqual(code, 400)
        code, out = handle_get("/openapi.json", {})
        self.assertIn("/robot", out["data"]["paths"])
        self.assertIn("/robot/arms/{arm}/jog", out["data"]["paths"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

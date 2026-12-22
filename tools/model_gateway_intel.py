#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Intel (550C) model gateway — 对外统一入口，把三个模型服务聚在一个端口上。

三个模型服务在 550C 各自独立进程（unix socket + 本机 TCP 调试端口）:
  yolo    127.0.0.1:8891   (tools/yolo_model_service.py, YOLO_DEVICE=xpu)
  smolvla 127.0.0.1:8892   (tools/smolvla_model_service.py, SMOLVLA_DEVICE=xpu)
  intact  127.0.0.1:8893   (tools/intact_model_service.py, INTACT_DEVICE=xpu)

本网关只做路由，不加载任何模型/不 import torch:
  GET  /health                         -> 三个服务就绪摘要
  GET  /space/model/smolvla            -> SmolVLA 页面 (本地渲染, 不依赖 4060)
  GET  /space/model/smolvla.json       -> smolvla /status
  ANY  /<svc>/<rest>                   -> 转发到对应服务  /<rest>
  ANY  /space/model/api/<svc>/<rest>   -> 同上 (兼容原 8888 路径)
  GET  /space/model/yolo.json          -> yolo /status
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOOLS = HERE
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

SERVICES = {
    "yolo": ("127.0.0.1", 8891),
    "smolvla": ("127.0.0.1", 8892),
    "intact": ("127.0.0.1", 8893),
}


class H(BaseHTTPRequestHandler):
    server_version = "zmax-intel-model-gateway/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet, 只打错误
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(int(code))
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _proxy(self, svc, sub, method):
        host, port = SERVICES[svc]
        if not sub.startswith("/"):
            sub = "/" + sub
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n > 0 else None
        url = "http://%s:%d%s" % (host, port, sub)
        ctype = self.headers.get("Content-Type") or "application/json"
        req = urllib.request.Request(url, data=body, method=method,
                                     headers={"Content-Type": ctype})
        to = 600.0 if method == "POST" else 30.0
        if sub.startswith("/warmup"):
            to = 1800.0
        try:
            with urllib.request.urlopen(req, timeout=to) as r:
                data = r.read()
                return self._send(r.status, data,
                                  r.headers.get("Content-Type") or "application/json; charset=utf-8")
        except urllib.error.HTTPError as e:
            try:
                data = e.read()
            except Exception:                                   # noqa: BLE001
                data = b""
            return self._send(e.code, data,
                              e.headers.get("Content-Type") or "application/json; charset=utf-8")
        except Exception as e:                                  # noqa: BLE001
            return self._json(503, {
                "ok": False,
                "reason": "模型服务 %s 不可用 (%s:%d): %s: %s" % (svc, host, port, type(e).__name__, e),
            })

    def _route(self, method):
        sp = urlsplit(self.path)
        p = sp.path.rstrip("/") or "/"
        q = sp.query
        if method == "GET" and p == "/":
            return self._json(200, {
                "ok": True, "service": "zmax-intel-model-gateway",
                "services": sorted(SERVICES),
                "routes": ["/health", "/space/model/smolvla", "/space/model/smolvla.json",
                           "/<yolo|smolvla|intact>/<rest>",
                           "/space/model/api/<yolo|smolvla|intact>/<rest>"],
            })
        if method == "GET" and p == "/health":
            out = {"ok": True, "service": "zmax-intel-model-gateway",
                   "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "services": {}}
            for svc, (h, port) in SERVICES.items():
                try:
                    with urllib.request.urlopen("http://%s:%d/status" % (h, port), timeout=4) as r:
                        j = json.loads(r.read().decode("utf-8", "replace"))
                    out["services"][svc] = {
                        "up": True, "loaded": j.get("loaded"), "loading": j.get("loading"),
                        "device": j.get("device"), "reason": j.get("reason"),
                    }
                except Exception as e:                          # noqa: BLE001
                    out["services"][svc] = {"up": False, "err": "%s: %s" % (type(e).__name__, e)}
            out["ok"] = all(v.get("up") for v in out["services"].values())
            return self._json(200, out)
        if method == "GET" and p in ("/space/model/smolvla", "/space/model/smolvla.html"):
            try:
                import space_smolvla_page as _P
                return self._send(200, _P.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "smolvla page: %s" % e, "text/plain; charset=utf-8")
        if method == "GET" and p == "/space/model/smolvla.json":
            return self._proxy("smolvla", "/status", "GET")
        # /space/model/api/<svc>/<rest>
        if p.startswith("/space/model/api/"):
            p2 = p[len("/space/model/api/"):]
            parts = p2.split("/", 1)
            if len(parts) == 2 and parts[0] in SERVICES:
                sub = "/" + parts[1] + (("?" + q) if q else "")
                return self._proxy(parts[0], sub, method)
        if method == "GET" and p == "/space/model/yolo.json":
            return self._proxy("yolo", "/status", "GET")
        # /<svc>/<rest>
        parts = p.strip("/").split("/", 1)
        if len(parts) == 2 and parts[0] in SERVICES:
            sub = "/" + parts[1] + (("?" + q) if q else "")
            return self._proxy(parts[0], sub, method)
        return self._json(404, {"ok": False, "reason": "unknown path %s %s" % (method, p)})

    def do_GET(self):                                           # noqa: N802
        self._route("GET")

    def do_POST(self):                                          # noqa: N802
        self._route("POST")


class Srv(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8890)
    a = ap.parse_args()
    srv = Srv((a.host, a.port), H)
    sys.stderr.write("[intel-model-gateway] listening http://%s:%d services=%s\n"
                     % (a.host, a.port, {k: v[1] for k, v in SERVICES.items()}))
    sys.stderr.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

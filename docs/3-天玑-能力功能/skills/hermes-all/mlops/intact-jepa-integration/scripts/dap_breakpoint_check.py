#!/usr/bin/env python3
"""起 debugpy 跑一个脚本, 在指定文件:行 设断点, 确认 stopped 并打印 Locals。用于交付 launch 配置前的自验。

用法:
  python3 dap_breakpoint_check.py \
    --repo /home/ubuntu/zmax/external/INTACT-JEPA \
    --python /home/ubuntu/zmax/external/INTACT-JEPA/.venv/bin/python \
    --program debug_single_step.py \
    --arg --task --arg pusht --arg --steps --arg 1 \
    --target /home/ubuntu/zmax/external/INTACT-JEPA/paper_runtime/jepa.py \
    --line 667 --port 5689

判据: 看到 SELFTEST_OK + "STOPPED reason=breakpoint" + 栈顶帧就是 --target:--line。
"""
import argparse, json, os, socket, subprocess, sys, time

ap = argparse.ArgumentParser()
ap.add_argument("--repo", required=True)
ap.add_argument("--python", required=True)
ap.add_argument("--program", required=True)
ap.add_argument("--arg", action="append", default=[])
ap.add_argument("--target", required=True)
ap.add_argument("--line", type=int, required=True)
ap.add_argument("--port", type=int, default=5689)
ap.add_argument("--env", action="append", default=[], help="K=V")
a = ap.parse_args()

env = dict(os.environ)
for kv in a.env:
    k, _, v = kv.partition("=")
    env[k] = v
proc = subprocess.Popen([a.python, "-m", "debugpy", "--listen", f"127.0.0.1:{a.port}",
                         "--wait-for-client", a.program, *a.arg],
                        cwd=a.repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

sock = None
for _ in range(60):
    try:
        sock = socket.create_connection(("127.0.0.1", a.port), timeout=1)
        break
    except OSError:
        time.sleep(0.5)
assert sock, "debugpy 端口未监听: " + (proc.stdout.read() or "")[-600:]

buf = b""

def send(seq, command, arguments=None):
    msg = {"seq": seq, "type": "request", "command": command}
    if arguments is not None:
        msg["arguments"] = arguments
    body = json.dumps(msg).encode()
    sock.sendall(b"Content-Length: %d\r\n\r\n" % len(body) + body)

def recv(timeout=120):
    global buf
    sock.settimeout(timeout)
    while True:
        if b"\r\n\r\n" in buf:
            head, rest = buf.split(b"\r\n\r\n", 1)
            n = int([l for l in head.split(b"\r\n") if l.lower().startswith(b"content-length")][0].split(b":")[1])
            while len(rest) < n:
                rest += sock.recv(65536)
            buf = rest[n:]
            return json.loads(rest[:n])
        chunk = sock.recv(65536)
        if not chunk:
            raise RuntimeError("连接关闭: " + (proc.stdout.read() or "")[-800:])
        buf += chunk

def response(command):
    while True:
        m = recv(30)
        if m.get("type") == "response" and m.get("command") == command:
            return m

def event(name, timeout=240):
    t0 = time.time()
    while time.time() - t0 < timeout:
        m = recv(timeout)
        if m.get("type") == "event" and m.get("event") == name:
            return m
    raise TimeoutError(name)

send(1, "initialize", {"clientID": "hermes-probe", "adapterID": "python", "pathMappings": [],
                       "linesStartAt1": True, "columnsStartAt1": True, "supportsVariableType": True})
response("initialize")
send(2, "attach", {"justMyCode": False})          # arguments 不能省
send(3, "setBreakpoints", {"source": {"path": a.target}, "breakpoints": [{"line": a.line}]})
response("setBreakpoints")
send(4, "configurationDone", {})
ev = event("stopped")
print("STOPPED reason=%s" % ev["body"].get("reason"))
send(5, "stackTrace", {"threadId": 1})
frame = response("stackTrace")["body"]["stackFrames"][0]
print("frame: %s %s:%s" % (frame["name"], frame.get("source", {}).get("path"), frame["line"]))
send(6, "scopes", {"frameId": frame["id"]})
locals_ref = [s for s in response("scopes")["body"]["scopes"] if s["name"] == "Locals"][0]["variablesReference"]
send(7, "variables", {"variablesReference": locals_ref})
vs = response("variables")["body"]["variables"]
print("Locals:", ", ".join(v["name"] for v in vs[:14]))
for v in vs[:10]:
    print("  %-18s = %s" % (v["name"], str(v.get("value"))[:80]))
print("SELFTEST_OK")
send(8, "disconnect", {"terminateDebuggee": True})
proc.wait(timeout=15)
sys.exit(0)

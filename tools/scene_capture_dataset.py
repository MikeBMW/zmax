#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 /space/tray/scene 服务 + 无头 Chromium(CDP) 采集左右臂场景训练数据。

真源:
  - 轨迹: /space/tray/scene/ik.json (左右各 2676 关键帧, 57 step) + plan.json
  - 像素: 场景页 window.__S.viewFrame('top',224,224) (Three.js 顶视相机同页渲染)
动作: 6 关节目标增量(rad) + 夹爪(0/1) + 0 pad = 8D
context(skill_ctx 24D): [q6/π, goal_q6/π, grip_cur, grip_next, side(R=1/L=-1), progress, wp onehot8]
"""
import argparse, base64, json, math, os, subprocess, sys, time, urllib.request
import numpy as np

ROOT = "/home/ubuntu/zmax"
OUT = os.path.join(ROOT, "zmax_data", "scene_train")
IK_JSON = os.path.join(OUT, "ik.json")
WP_NAMES = ["approach", "pick", "lift", "up", "over", "down", "place", "retreat"]

def ev_factory(ws):
    i = [0]
    def ev(expr, timeout=60):
        i[0] += 1
        ws.send(json.dumps({"id": i[0], "method": "Runtime.evaluate",
                            "params": {"expression": expr, "returnByValue": True, "awaitPromise": True}}))
        t = time.time()
        while time.time() - t < timeout:
            m = json.loads(ws.recv())
            if m.get("id") == i[0]:
                r = m.get("result", {}).get("result", {})
                if "exceptionDetails" in m.get("result", {}):
                    raise RuntimeError(str(m["result"]["exceptionDetails"])[:500])
                return r.get("value")
        raise TimeoutError(expr[:100])
    return ev

def launch(port=9341):
    import websocket
    subprocess.run(["pkill", "-f", f"remote-debugging-port={port}"], capture_output=True)
    ud = f"/tmp/chrome_scene_train_{port}"
    subprocess.Popen(["/snap/bin/chromium", "--headless=new", "--no-sandbox",
                      "--enable-unsafe-swiftshader", f"--remote-debugging-port={port}",
                      f"--user-data-dir={ud}", "--window-size=1400,900",
                      "http://127.0.0.1:8888/space/tray/scene"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ws = None
    for _ in range(80):
        try:
            tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=1))
            page = [t for t in tabs if t.get("type") == "page"]
            if page:
                ws = websocket.create_connection(page[0]["webSocketDebuggerUrl"], timeout=60)
                break
        except Exception:
            pass
        time.sleep(0.3)
    if not ws:
        raise RuntimeError("chromium CDP 未就绪")
    return ws

def wait_ready(ev):
    for k in range(120):
        time.sleep(0.5)
        try:
            if ev("!!(window.__S && window.__S.sides && window.__S.sides.length===2 && window.__S.sides[0].kf && window.__S.sides[0].kf.length>100)"):
                return ev("window.__S.sides.map(s=>({arm:s.arm,n:s.kf.length}))")
        except Exception:
            pass
    raise RuntimeError("scene page __S 未就绪")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stride", type=int, default=3)
    ap.add_argument("--horizon", type=int, default=8)
    ap.add_argument("--port", type=int, default=9341)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    os.makedirs(os.path.join(OUT, "images"), exist_ok=True)
    d = json.load(open(IK_JSON))
    kfs = {s["side"]: s["kf"] for s in d["sides"]}
    for side in ("R", "L"):
        print(f"side {side}: n={len(kfs[side])} steps={max(k['step'] for k in kfs[side])}")
    n = min(len(kfs["R"]), len(kfs["L"]))
    stride = max(1, a.stride)
    ctrl = list(range(0, n, stride))
    if ctrl[-1] != n - 1:
        ctrl.append(n - 1)
    # 每侧每个 control 帧的 step / step_end dense index
    ctrl_info = {}
    for side in ("R", "L"):
        rows = []
        for i in ctrl:
            st = kfs[side][i]["step"]
            se = max(j for j in ctrl if kfs[side][j]["step"] == st)  # control-grid step end
            rows.append({"i": i, "step": st, "step_end": se,
                         "wp": kfs[side][i]["wp"], "grip": int(kfs[side][i]["grip"])})
        ctrl_info[side] = rows
    # 局部 H 步目标: 需要渲染的只有 control 网格 (目标帧 = ctrl[k+H], 也在网格内)
    render_idx = sorted(set(ctrl))
    if a.limit:
        render_idx = render_idx[:a.limit]
    print(f"stride={stride} ctrl={len(ctrl)} render={len(render_idx)}")
    ws = launch(a.port)
    ev = ev_factory(ws)
    try:
        ev("window.location.href='http://127.0.0.1:8888/space/tray/scene'", timeout=5)
        print("ready", wait_ready(ev))
        t0 = time.time()
        for j, idx in enumerate(render_idx):
            fp = os.path.join(OUT, "images", f"t{idx:05d}.jpg")
            if os.path.exists(fp) and os.path.getsize(fp) > 5000:
                continue
            qR = kfs["R"][idx]["q"]; qL = kfs["L"][idx]["q"]
            js = ("(()=>{const T={R:" + json.dumps(qR) + ",L:" + json.dumps(qL) + "};"
                  "['R','L'].forEach(s=>{const cur=window.__S.armQ(s);const t=T[s];"
                  "for(let k=0;k<6;k++) window.__S.setArmQ(s,k,t[k]-cur[k]);});"
                  "return window.__S.viewFrame('top',224,224);})()")
            u = ev(js, timeout=30)
            if not isinstance(u, str) or not u.startswith("data:"):
                raise RuntimeError(f"viewFrame failed at {idx}: {str(u)[:120]}")
            raw = base64.b64decode(u.split(",", 1)[1])
            open(os.path.join(OUT, "images", f"t{idx:05d}.jpg"), "wb").write(raw)
            if j % 50 == 0:
                print(f"render {j+1}/{len(render_idx)} idx={idx} bytes={len(raw)} elapsed={time.time()-t0:.1f}s", flush=True)
    finally:
        try: ws.close()
        except Exception: pass
    # 构建样本 (只保留在 ctrl 网格里、且未来 horizon 个 control 步仍在同一 step 的样本)
    samples = []
    H = a.horizon
    for side in ("R", "L"):
        kf = kfs[side]; rows = ctrl_info[side]
        for k in range(2, len(rows) - H - 1):
            r = rows[k]
            i = r["i"]; gi = rows[k + H]["i"]
            q0 = np.array(kf[i]["q"], np.float32)
            q_goal = np.array(kf[gi]["q"], np.float32)
            grip_goal = float(kf[gi]["grip"])
            # actions: 8 个 control 步的关节增量 + 下一帧 gripper 绝对值 + pad
            acts = []
            for h in range(H):
                qa = np.array(kf[rows[k + h]["i"]]["q"], np.float32)
                qb = np.array(kf[rows[k + h + 1]["i"]]["q"], np.float32)
                g_next = float(kf[rows[k + h + 1]["i"]]["grip"])
                acts.append(np.concatenate([qb - qa, [g_next, 0.0]]).astype(np.float32))
            acts = np.stack(acts, 0)  # [H,8]
            # prev action: 上一 control 步
            qp = np.array(kf[rows[k - 1]["i"]]["q"], np.float32)
            prev_act = np.concatenate([q0 - qp, [float(r["grip"]), 0.0]]).astype(np.float32)
            wp = r["wp"]
            wp_oh = np.zeros(8, np.float32)
            if wp in WP_NAMES: wp_oh[WP_NAMES.index(wp)] = 1.0
            prog = float(k / max(1, len(rows) - 1))
            ctx = np.concatenate([q0 / math.pi, q_goal / math.pi,
                                  [float(r["grip"]), grip_goal,
                                   1.0 if side == "R" else -1.0, prog], wp_oh]).astype(np.float32)
            if ctx.shape[0] < 24:
                ctx = np.concatenate([ctx, np.zeros(24 - ctx.shape[0], np.float32)])
            ctx = ctx[:24]
            samples.append({
                "side": side, "k": k, "dense": i, "step": int(r["step"]), "wp": wp,
                "hist": [int(rows[k - 2]["i"]), int(rows[k - 1]["i"]), int(i)],
                "goal": int(gi),
                "q0": q0.tolist(), "q_goal": q_goal.tolist(),
                "prev_action": prev_act.tolist(),
                "actions": acts.tolist(),
                "skill_ctx": ctx.tolist(),
                "tcp": kf[i].get("xyz"), "goal_tcp": kf[gi].get("xyz"),
            })
    meta = {"stride": stride, "horizon": H, "n_dense": n,
            "render_idx": [int(x) for x in render_idx],
            "samples": samples,
            "source": {"ik": IK_JSON, "page": "http://127.0.0.1:8888/space/tray/scene",
                       "view": "top 224x224 Three.js", "actions": "dq6 rad + grip(0/1) + pad -> 8D"}}
    mp = os.path.join(OUT, "samples_meta.json")
    json.dump(meta, open(mp, "w"), ensure_ascii=False)
    print(f"OK samples={len(samples)} render={len(render_idx)} meta={mp}", flush=True)

if __name__ == "__main__":
    main()

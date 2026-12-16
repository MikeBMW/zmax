#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 /space/tray/scene 仿真真值生成「光模块 3D bounding box」YOLO-Pose 合成数据集。

真值来源 = Three.js 场景里模块 group 的 world matrix (不靠图像反算)。
每张图:
  - 随机选一侧桌面 (近端 R / 远端 L), 随机把 12~34 个光模块摆进该侧方盘/料盘的合法槽位
  - 随机机位 (方位/俯仰/距离/目标点), 离屏渲染 960x720 JPEG
  - 标签 = YOLO-Pose 1 类 + 4 个顶面角点 (模块局部 ±hx,±hy,+hz 的精确投影)
  - meta = 相机内外参 + 每个模块的真实 3D 中心/尺寸/槽位, 供 3D lifting / 评测
用法:
  gui-venv311/bin/python tools/tray_yolo_3d_synth.py --train 320 --val 64 --seed 20261216
"""
from __future__ import annotations
import argparse, base64, json, math, os, random, subprocess, sys, time
import urllib.request
import websocket
from PIL import Image
import io

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "zmax_data", "tray_yolo_3d")
CHROME = "/snap/bin/chromium"
PROFILE = "/home/ubuntu/snap/chromium/common/cdp-profile"
PAGE = "http://127.0.0.1:8888/space/tray/scene?cam=topcam&v=910"
W, H = 960, 720

# 页面侧执行：隐藏全部 432 模块+机械臂/标记 → 摆 N 个模块到该侧合法槽位 → 随机机位渲染
JS_INIT = r'''
(() => {
  const S = window.__S, D = S.data, DBG = window.__DBG;
  const mods = [];
  S.scene.traverse(o => {
    if (o.isGroup && o.children.filter(c => c.isMesh).length === 4) mods.push(o);
  });
  // ⚠ 模块原先挂在盘/架 Group 下(局部坐标): reparent 到 scene 保持世界位姿, 之后才能直接按世界槽位摆放
  mods.forEach(m => { S.scene.attach(m); });
  // hide arms / vis marks / corridor / obstacles labels
  (S.arms || []).forEach(a => {
    (a.segs || []).forEach(s => { if (s.mesh) s.mesh.visible = false; });
    (a.balls || []).forEach(b => { b.visible = false; });
    if (a.tcpMesh) a.tcpMesh.visible = false;
    if (a.tool) a.tool.visible = false;
    if (a.mod) a.mod.visible = false;
    if (a.mouth && a.mouth.visible !== undefined) a.mouth.visible = false;
  });
  S.scene.traverse(o => {
    if ((o.name === 'visMarks' || o.name === 'corridor') && o.visible) o.visible = false;
  });
  const sp = D.pan.spec, tsp = D.tray.spec;
  const hx = (D.module.L || 149.7) / 2, hy = (D.module.W || 22.58) / 2, hz = (D.module.H || 10) / 2;
  const slots = { R: [], L: [] };
  // 方盘槽位 (桌面 4 只: R_tab0/1, L_tab0/1); 模块 yaw=0 (与场景一致)
  const panDefs = [['R','R_tab0'],['R','R_tab1'],['L','L_tab0'],['L','L_tab1']];
  for (const [side, id] of panDefs) {
    const g = DBG.pans[id]; if (!g) continue;
    const n = sp.nCol || 12, mW = sp.modW || 22.58, mH = sp.modH || 10, PH = sp.H || 40;
    const GP = 2.0, pt = mW + GP;
    const rz = g.rotation.z || 0, c = Math.cos(rz), s = Math.sin(rz);
    for (let k = 0; k < n; k++) {
      const lx = -n * pt / 2 + mW / 2 + k * pt;
      const lz = PH / 2 - mH / 2 - 4.0;
      slots[side].push({x: g.position.x + lx * c, y: g.position.y + lx * s, z: g.position.z + lz,
                        yaw: 0, kind: 'pan', slot: id + ':' + k});
    }
  }
  // 料盘槽位 (R_tray1 / L_tray1)
  const trayDefs = [['R','R_tray1'],['L','L_tray1']];
  for (const [side, id] of trayDefs) {
    const g = DBG.trays[id]; if (!g) continue;
    const Wp = new (g.position.constructor)(); g.getWorldPosition(Wp);
    const nX = tsp.nX, nY = tsp.nY, mX = tsp.mX, mY = tsp.mY, gap = tsp.gap;
    const spanX = nX * mX + (nX - 1) * gap, spanY = nY * mY + (nY - 1) * gap;
    const T = tsp.T || 10, mH = (D.module && D.module.H) || 10;
    for (let r = 0; r < nX; r++) for (let c2 = 0; c2 < nY; c2++) {
      const lx = -spanX / 2 + mX / 2 + r * (mX + gap);
      const ly = -spanY / 2 + mY / 2 + c2 * (mY + gap);
      slots[side].push({x: Wp.x + lx, y: Wp.y + ly, z: Wp.z + T / 2 - mH / 2,
                        yaw: 0, kind: 'tray', slot: id + ':' + r + ',' + c2});
    }
  }
  window.__GEN = {S, D, mods, slots,
    hx: hx, hy: hy, hz: hy, // placeholder, fixed below
    dims: {hx: hx, hy: hy, hz: hz}, W: %d, H: %d, anchorX: 650, anchorY: 250};
  window.__GEN.hx = hx; window.__GEN.hy = hy; window.__GEN.hz = hz;
  return JSON.stringify({nmods: mods.length, slots: {R: slots.R.length, L: slots.L.length},
    dims: window.__GEN.dims});
})()
''' % (W, H)

JS_SAMPLE = r'''
((args) => {
  const G = window.__GEN, S = G.S, D = G.D;
  const rnd = (function(seed){ let s = seed >>> 0; return function(){ s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; })(args.seed);
  const side = args.side, nWant = args.n, cam = args.cam;
  G.mods.forEach(m => { m.visible = false; });
  const pool = G.mods.slice(); // 432 个模块
  // shuffle pool
  for (let i = pool.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); const t = pool[i]; pool[i] = pool[j]; pool[j] = t; }
  const sPool = G.slots[side].slice();
  for (let i = sPool.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); const t = sPool[i]; sPool[i] = sPool[j]; sPool[j] = t; }
  const n = Math.min(nWant, sPool.length, pool.length);
  const placed = [];
  for (let i = 0; i < n; i++) {
    const m = pool[i], s = sPool[i];
    m.visible = true;
    m.position.set(s.x, s.y, s.z);
    m.rotation.set(0, 0, s.yaw || 0);
    m.updateMatrix(); m.updateMatrixWorld(true);
    placed.push({m: m, s: s});
  }
  S.scene.updateMatrixWorld(true);
  // camera
  const c = S.cam;
  c.fov = 50; c.aspect = G.W / G.H; c.near = 10; c.far = 8000;
  c.up.set(-Math.sin(cam.az), Math.cos(cam.az), 0);
  const tx = cam.tx, ty = cam.ty, tz = cam.tz;
  const ce = Math.cos(cam.el), se = Math.sin(cam.el);
  c.position.set(tx + cam.dist * ce * Math.cos(cam.az),
                 ty + cam.dist * ce * Math.sin(cam.az),
                 tz + cam.dist * se);
  c.lookAt(tx, ty, tz);
  c.updateProjectionMatrix(); c.updateMatrixWorld(true);
  if (S.renderer.toneMapping !== undefined) S.renderer.toneMappingExposure = 0.85 + 0.35 * rnd();
  S.renderer.setPixelRatio(1);
  S.renderer.setSize(G.W, G.H, false);
  S.renderer.render(S.scene, c);
  // project labels
  const mp = c.getWorldPosition(new (c.position.constructor)());
  const inv = c.matrixWorld.clone().invert();
  const corners = [[G.hx, -G.hy, G.hz], [G.hx, G.hy, G.hz], [-G.hx, G.hy, G.hz], [-G.hx, -G.hy, G.hz]];
  // add bottom corners for bbox
  const boxLoc = [];
  for (const sx of [-1, 1]) for (const sy of [-1, 1]) for (const sz of [-1, 1]) boxLoc.push([sx * G.hx, sy * G.hy, sz * G.hz]);
  const V3 = c.position.constructor;
  function proj(wx, wy, wz) {
    const v = new V3(wx, wy, wz).project(c);
    return [(v.x * 0.5 + 0.5) * G.W, (-v.y * 0.5 + 0.5) * G.H, v.z];
  }
  const items = [];
  for (const pl of placed) {
    const m = pl.m;
    const kps = [], boxPx = [];
    let ok = true, minx = 1e9, miny = 1e9, maxx = -1e9, maxy = -1e9;
    for (const lc of corners) {
      const wv = new V3(lc[0], lc[1], lc[2]).applyMatrix4(m.matrixWorld);
      const p = proj(wv.x, wv.y, wv.z);
      if (p[2] > 1 || p[0] < 3 || p[0] > G.W - 3 || p[1] < 3 || p[1] > G.H - 3) { ok = false; break; }
      kps.push([p[0], p[1]]);
    }
    for (const lc of boxLoc) {
      const wv = new V3(lc[0], lc[1], lc[2]).applyMatrix4(m.matrixWorld);
      const p = proj(wv.x, wv.y, wv.z);
      if (p[2] > 1 || p[0] < 2 || p[0] > G.W - 2 || p[1] < 2 || p[1] > G.H - 2) { ok = false; break; }
      boxPx.push(p);
      minx = Math.min(minx, p[0]); maxx = Math.max(maxx, p[0]);
      miny = Math.min(miny, p[1]); maxy = Math.max(maxy, p[1]);
    }
    if (!ok) continue;
    if (maxx - minx < 10 || maxy - miny < 6) continue;
    const wc = m.getWorldPosition(new V3());
    const e = m.matrixWorld.elements;
    items.push({
      slot: pl.s.slot, kind: pl.s.kind,
      kps: kps, bbox: [minx, miny, maxx, maxy],
      center_world: [wc.x, wc.y, wc.z],
      yaw: Math.atan2(e[1], e[0]),
      center_cam_cv: (function() {  // Three cam coords (x right, y up, -z fwd) -> CV (x right,y down,z fwd)
        const q = new V3(wc.x, wc.y, wc.z).applyMatrix4(inv);
        return [q.x, -q.y, -q.z];
      })()
    });
  }
  // 对已摆但框不全的模块：隐藏后再渲染一次，避免"画面里有但无标签"
  const okSet = new Set(items.map(it => it.slot));
  placed.forEach(pl => { if (!okSet.has(pl.s.slot)) pl.m.visible = false; });
  S.renderer.render(S.scene, c);
  const cv = S.renderer.domElement;
  const jpg = cv.toDataURL('image/jpeg', 0.92);
  // camera world matrix (camera -> world) and K
  const M = c.matrixWorld.elements;
  const f = (G.H / 2) / Math.tan(c.fov * Math.PI / 360);
  return JSON.stringify({
    img: jpg, w: G.W, h: G.H,
    cam: {pos: [c.position.x, c.position.y, c.position.z], mat: Array.from(M),
          fov: c.fov, K: [f, 0, G.W / 2, 0, f, G.H / 2, 0, 0, 1]},
    items: items
  });
})(args)
'''

def launch():
    p = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
                          "--remote-debugging-port=9333", "--user-data-dir=" + PROFILE,
                          "--window-size=1280,800", "--use-gl=angle", "--use-angle=swiftshader",
                          "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            d = json.load(urllib.request.urlopen("http://127.0.0.1:9333/json"))
            if any(x.get("type") == "page" for x in d):
                break
        except Exception:
            pass
        time.sleep(.25)
    else:
        raise RuntimeError("chromium devtools not up")
    pg = [x for x in d if x.get("type") == "page"][0]
    ws = websocket.create_connection(pg["webSocketDebuggerUrl"], timeout=60)
    mid = [0]
    def cmd(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({"id": mid[0], "method": method, "params": params or {}}))
        while True:
            r = json.loads(ws.recv())
            if r.get("id") == mid[0]:
                if "error" in r:
                    raise RuntimeError(str(r["error"]))
                return r
    cmd("Page.enable"); cmd("Runtime.enable")
    cmd("Page.navigate", {"url": PAGE})
    for _ in range(80):
        time.sleep(.35)
        r = cmd("Runtime.evaluate", {"expression": "window.__S&&window.__S.scene?1:0", "returnByValue": True})
        if r.get("result", {}).get("result", {}).get("value") == 1:
            break
    else:
        raise RuntimeError("scene page not ready")
    return p, ws, cmd

def ev(cmd, expr):
    r = cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
    res = r.get("result", {}).get("result", {})
    if res.get("subtype") == "error" or res.get("description", "").startswith("Error"):
        raise RuntimeError(res.get("description") or res.get("value"))
    return res.get("value")

def cam_for(rng, side):
    if side == "R":
        tx = 650 + rng.uniform(-45, 45); ty = -95 + rng.uniform(-70, 70)
    else:
        tx = 650 + rng.uniform(-45, 45); ty = 675 + rng.uniform(-70, 70)
    az = rng.uniform(0, 2 * math.pi)
    el = math.radians(rng.uniform(45, 86))
    dist = rng.uniform(900, 1220)
    return {"tx": tx, "ty": ty, "tz": 10.0, "az": az, "el": el, "dist": dist}

def yolo_pose_line(item):
    W_, H_ = W, H
    minx, miny, maxx, maxy = item["bbox"]
    cx = ((minx + maxx) / 2) / W_; cy = ((miny + maxy) / 2) / H_
    bw = (maxx - minx) / W_; bh = (maxy - miny) / H_
    parts = ["0", f"{cx:.6f}", f"{cy:.6f}", f"{bw:.6f}", f"{bh:.6f}"]
    for (x, y) in item["kps"]:
        parts += [f"{x / W_:.6f}", f"{y / H_:.6f}", "1"]
    return " ".join(parts)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", type=int, default=320)
    ap.add_argument("--val", type=int, default=64)
    ap.add_argument("--seed", type=int, default=20261216)
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    for sp in ("train", "val"):
        os.makedirs(os.path.join(args.out, "images", sp), exist_ok=True)
        os.makedirs(os.path.join(args.out, "labels", sp), exist_ok=True)
        os.makedirs(os.path.join(args.out, "meta", sp), exist_ok=True)
    p, ws, cmd = launch()
    rng = random.Random(args.seed)
    try:
        init = json.loads(ev(cmd, JS_INIT))
        print("init", init, flush=True)
        t0 = time.time()
        for split, n in (("train", args.train), ("val", args.val)):
            metas = []
            for i in range(n):
                side = "R" if rng.random() < 0.5 else "L"
                n_mod = rng.randint(12, 34)
                cam = cam_for(rng, side)
                a = {"side": side, "n": n_mod, "cam": cam, "seed": rng.randrange(1, 2**31 - 1)}
                js = JS_SAMPLE.replace("(args)", "").replace("args.side", json.dumps(side)) if False else JS_SAMPLE
                # CDP Runtime.evaluate accepts expression; pass args by JSON embedded
                expr = "(function(args){" + JS_SAMPLE.split("=> {",1)[1].rsplit("})(args)",1)[0] + "})(" + json.dumps(a) + ")"
                d = json.loads(ev(cmd, expr))
                b64 = d["img"].split(",", 1)[1]
                fn = "%s_%05d" % (split, i)
                open(os.path.join(args.out, "images", split, fn + ".jpg"), "wb").write(base64.b64decode(b64))
                lines = [yolo_pose_line(it) for it in d["items"]]
                open(os.path.join(args.out, "labels", split, fn + ".txt"), "w").write("\n".join(lines) + ("\n" if lines else ""))
                meta = {"file": fn, "side": side, "w": W, "h": H, "cam": d["cam"], "items": d["items"],
                        "n_items": len(d["items"])}
                json.dump(meta, open(os.path.join(args.out, "meta", split, fn + ".json"), "w"))
                metas.append({"file": fn, "n": len(d["items"]), "side": side, "cam_pos": d["cam"]["pos"]})
                if (i + 1) % 40 == 0:
                    print("%s %d/%d (%.1fs)" % (split, i + 1, n, time.time() - t0), flush=True)
            json.dump(metas, open(os.path.join(args.out, "meta", split + "_index.json"), "w"))
        # data.yaml
        with open(os.path.join(args.out, "data.yaml"), "w") as f:
            f.write("path: %s\n" % args.out)
            f.write("train: images/train\nval: images/val\n")
            f.write("names:\n  0: optical_module\n")
            f.write("kpt_shape: [4, 3]\n")
        print("done %.1fs" % (time.time() - t0), flush=True)
    finally:
        try: ws.close()
        except Exception: pass
        p.terminate()
        try: p.wait(timeout=5)
        except Exception: p.kill()

if __name__ == "__main__":
    main()

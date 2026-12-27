#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 HMI 实际相机位姿生成光模块 YOLO-Pose 3D 数据集。

相机不再随机：每张图调用场景页实际 camPresetPose(key) 渲染，
默认只用环上两路相机：ringF（环前，看黄桌 tray）+ ringB（环后，看灰桌中间两路方盘）；
用 --cams 可改。只检测光模块（--single-class 时 1 类 `module`，否则沿用 pan/tray 两类）。
输出 800x450 (16:9，与 HMI 大窗一致)，YOLO-Pose 4 顶面角点，meta 带 K / 相机矩阵 / 相机名。
"""
from __future__ import annotations
import argparse, base64, json, math, os, random, subprocess, time
import urllib.request
import websocket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "zmax_data", "tray_yolo_3d_actual")
CHROME = "/home/ubuntu/.hermes/tools/chromium-1208/chrome-linux64/chrome"
PROFILE = "/home/ubuntu/.hermes/cache/scratch/chrome-synth-actual"
PAGE = "http://127.0.0.1:8888/space/tray/scene_marvin_900_state?hmi=1"
W, H = 800, 450
CAMS = ["ringF", "ringB"]

JS_INIT = r'''
(() => {
  const S = window.__S, D = S.data, DBG = window.__DBG;
  const mods = [];
  S.scene.traverse(o => {
    if (o.isGroup && o.userData && o.userData.isModule) mods.push(o);
  });
  mods.forEach(m => { S.scene.attach(m); });
  (S.arms || []).forEach(a => {
    (a.segs || []).forEach(s => { if (s.mesh) s.mesh.visible = false; });
    (a.balls || []).forEach(b => { b.visible = false; });
    if (a.tcpMesh) a.tcpMesh.visible = false;
    if (a.tool) a.tool.visible = false;
    if (a.mod) a.mod.visible = false;
    if (a.mouth && a.mouth.visible !== undefined) a.mouth.visible = false;
  });
  S.scene.traverse(o => {
    if ((o.name === 'visMarks' || o.name === 'corridor' || o.name === 'yoloLayer') && o.visible) o.visible = false;
  });
  const sp = D.pan.spec, tsp = D.tray.spec;
  const hx = (D.module.L || 149.7) / 2, hy = (D.module.W || 22.58) / 2, hz = (D.module.H || 10) / 2;
  const slots = [];
  /* 源方盘以场景真值为准: 有灰桌中间两盘(table_gray)就只取这两盘, 否则退回黄桌桌面盘 */
  const allSt = (D.pan && D.pan.stack_pos) || [];
  let srcSt = allSt.filter(s => s.on === 'table_gray');
  if (!srcSt.length) srcSt = allSt.filter(s => s.on === 'table');
  for (const st of srcSt) {
    const g = DBG.pans[st.id]; if (!g) continue;
    const n = sp.nCol || 12, mW = sp.modW || 22.58, mH = sp.modH || 10, PH = sp.H || 40;
    const GP = 2.0, pt = mW + GP;
    const rz = g.rotation.z || 0, c = Math.cos(rz), s = Math.sin(rz);
    for (let k = 0; k < n; k++) {
      const lx = -n * pt / 2 + mW / 2 + k * pt;
      const lz = PH / 2 - mH / 2 - 4.0;
      slots.push({x: g.position.x + lx * c, y: g.position.y + lx * s, z: g.position.z + lz,
                  yaw: 0, kind: 'pan', cls: 0, slot: st.id + ':' + k});
    }
  }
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
      slots.push({x: Wp.x + lx, y: Wp.y + ly, z: Wp.z + T / 2 - mH / 2,
                  yaw: 0, kind: 'tray', cls: 1, slot: id + ':' + r + ',' + c2});
    }
  }
  // 去重: 当前单 tray 模式下 R_tray1/L_tray1 指向同一物理料盘 → 同一世界坐标槽位只保留 1 个
  const seen = new Set(), uniq = [];
  for (const q of slots) {
    const k = q.x.toFixed(1) + '|' + q.y.toFixed(1) + '|' + q.z.toFixed(1);
    if (seen.has(k)) continue;
    seen.add(k); uniq.push(q);
  }
  window.__GEN = {S, D, DBG, mods, slots: uniq, dims: {hx, hy, hz}, W: %d, H: %d};
  return JSON.stringify({nmods: mods.length, slots: uniq.length,
    cameras: ['ringF','ringB'], poseReady: typeof window.__ZMAX_CAM_PRESET__});
})()
''' % (W, H)

JS_SAMPLE = r'''
((args) => {
  const G = window.__GEN, S = G.S, D = G.D;
  const rnd = (function(seed){ let s = seed >>> 0; return function(){ s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; })(args.seed);
  const V3 = S.cam.position.constructor;
  const c = new (S.cam.constructor)(50, G.W / G.H, 5, 30000);
  if (typeof window.__ZMAX_CAM_PRESET__ !== 'function' || !window.__ZMAX_CAM_PRESET__(args.cam, c))
    return JSON.stringify({err: 'no camera preset ' + args.cam});
  c.aspect = G.W / G.H; c.updateProjectionMatrix(); c.updateMatrixWorld(true);
  const inv = c.matrixWorld.clone().invert();
  const W = G.W, H = G.H;
  // 只在该相机真实可见的槽位里摆模块（中心在画面内并留边）
  const vis = [];
  for (const s of G.slots) {
    const w = new V3(s.x, s.y, s.z);
    const cs = w.clone().applyMatrix4(inv); if (cs.z >= -1) continue;
    const v = w.project(c);
    const px = (v.x * 0.5 + 0.5) * W, py = (-v.y * 0.5 + 0.5) * H;
    if (v.z < 1 && px > 70 && px < W - 70 && py > 45 && py < H - 45) vis.push(s);
  }
  for (let i = vis.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); const t = vis[i]; vis[i] = vis[j]; vis[j] = t; }
  const pool = G.mods.slice();
  for (let i = pool.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); const t = pool[i]; pool[i] = pool[j]; pool[j] = t; }
  G.mods.forEach(m => { m.visible = false; });
  const nWant = args.n, n = Math.min(nWant, vis.length, pool.length), placed = [];
  for (let i = 0; i < n; i++) {
    const m = pool[i], s = vis[i];
    m.visible = true;
    m.position.set(s.x, s.y, s.z);
    m.rotation.set(0, 0, s.yaw || 0);
    m.updateMatrix(); m.updateMatrixWorld(true);
    placed.push({m, s});
  }
  S.scene.updateMatrixWorld(true);
  c.updateMatrixWorld(true);
  S.renderer.setPixelRatio(1);
  S.renderer.setSize(W, H, false);
  S.renderer.render(S.scene, c);
  const corners = [[G.dims.hx, -G.dims.hy, G.dims.hz], [G.dims.hx, G.dims.hy, G.dims.hz],
                   [-G.dims.hx, G.dims.hy, G.dims.hz], [-G.dims.hx, -G.dims.hy, G.dims.hz]];
  const boxLoc = [];
  for (const sx of [-1, 1]) for (const sy of [-1, 1]) for (const sz of [-1, 1]) boxLoc.push([sx * G.dims.hx, sy * G.dims.hy, sz * G.dims.hz]);
  function proj(wx, wy, wz) {
    const w = new V3(wx, wy, wz); const q = w.clone().applyMatrix4(inv);
    const v = w.clone().project(c);
    return [(v.x * 0.5 + 0.5) * W, (-v.y * 0.5 + 0.5) * H, v.z, q.z];
  }
  const items = [];
  for (const pl of placed) {
    const m = pl.m;
    const kps = [], boxPx = [];
    let ok = true, minx = 1e9, miny = 1e9, maxx = -1e9, maxy = -1e9;
    for (const lc of corners) {
      const wv = new V3(lc[0], lc[1], lc[2]).applyMatrix4(m.matrixWorld);
      const p = proj(wv.x, wv.y, wv.z);
      if (p[3] >= -10 || p[2] > 1 || p[0] < 3 || p[0] > W - 3 || p[1] < 3 || p[1] > H - 3) { ok = false; break; }
      kps.push([p[0], p[1]]);
    }
    for (const lc of boxLoc) {
      const wv = new V3(lc[0], lc[1], lc[2]).applyMatrix4(m.matrixWorld);
      const p = proj(wv.x, wv.y, wv.z);
      if (p[3] >= -10 || p[2] > 1 || p[0] < 2 || p[0] > W - 2 || p[1] < 2 || p[1] > H - 2) { ok = false; break; }
      boxPx.push(p);
      minx = Math.min(minx, p[0]); maxx = Math.max(maxx, p[0]);
      miny = Math.min(miny, p[1]); maxy = Math.max(maxy, p[1]);
    }
    if (!ok) continue;
    if (maxx - minx < 5 || maxy - miny < 3) continue;
    const wc = m.getWorldPosition(new V3());
    const e = m.matrixWorld.elements;
    items.push({
      slot: pl.s.slot, kind: pl.s.kind, cls: pl.s.cls,
      kps: kps, bbox: [minx, miny, maxx, maxy],
      center_world: [wc.x, wc.y, wc.z],
      yaw: Math.atan2(e[1], e[0]),
      center_cam_cv: (function() { const q = new V3(wc.x, wc.y, wc.z).applyMatrix4(inv); return [q.x, -q.y, -q.z]; })()
    });
  }
  // 被裁掉/未入框的模块隐藏，避免画面里有但无标签
  const okSet = new Set(items.map(it => it.slot));
  placed.forEach(pl => { if (!okSet.has(pl.s.slot)) pl.m.visible = false; });
  S.renderer.render(S.scene, c);
  const jpg = S.renderer.domElement.toDataURL('image/jpeg', 0.92);
  const M = c.matrixWorld.elements;
  const f = (H / 2) / Math.tan(c.fov * Math.PI / 360);
  return JSON.stringify({
    img: jpg, w: W, h: H, cam_name: args.cam,
    cam: {pos: [c.position.x, c.position.y, c.position.z], mat: Array.from(M),
          fov: c.fov, K: [f, 0, W / 2, 0, f, H / 2, 0, 0, 1], w: W, h: H},
    items: items, n_visible_slots: vis.length
  });
})(args)
'''


def launch():
    p = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
                          "--remote-debugging-port=9338", "--user-data-dir=" + PROFILE,
                          "--window-size=1280,800", "--use-gl=angle", "--use-angle=swiftshader",
                          "--remote-allow-origins=*", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            d = json.load(urllib.request.urlopen("http://127.0.0.1:9338/json"))
            if any(x.get("type") == "page" for x in d):
                break
        except Exception:
            pass
        time.sleep(.25)
    else:
        raise RuntimeError("chromium devtools not up")
    pg = [x for x in d if x.get("type") == "page"][0]
    ws = websocket.create_connection(pg["webSocketDebuggerUrl"], timeout=60, suppress_origin=True)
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
    for _ in range(100):
        time.sleep(.3)
        r = cmd("Runtime.evaluate", {"expression": "window.__S&&window.__S.scene&&window.__ZMAX_CAM_PRESET__?1:0", "returnByValue": True})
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


def yolo_pose_line(item):
    minx, miny, maxx, maxy = item["bbox"]
    cx = ((minx + maxx) / 2) / W; cy = ((miny + maxy) / 2) / H
    bw = (maxx - minx) / W; bh = (maxy - miny) / H
    parts = [str(item.get("cls", 0)), f"{cx:.6f}", f"{cy:.6f}", f"{bw:.6f}", f"{bh:.6f}"]
    for (x, y) in item["kps"]:
        parts += [f"{x / W:.6f}", f"{y / H:.6f}", "1"]
    return " ".join(parts)


def run_sample(cmd, cam, side, n_mod, seed):
    expr = "(function(args){" + JS_SAMPLE.split("=> {", 1)[1].rsplit("})(args)", 1)[0] + "})(" + json.dumps({"cam": cam, "side": side, "n": n_mod, "seed": seed}) + ")"
    return json.loads(ev(cmd, expr))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", type=int, default=400)
    ap.add_argument("--val", type=int, default=80)
    ap.add_argument("--seed", type=int, default=20261227)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--cams", default=",".join(CAMS))
    ap.add_argument("--single-class", action="store_true", help="所有光模块合并为 1 类 module")
    args = ap.parse_args()
    cams = [c.strip() for c in args.cams.split(",") if c.strip()]
    for sp in ("train", "val"):
        os.makedirs(os.path.join(args.out, "images", sp), exist_ok=True)
        os.makedirs(os.path.join(args.out, "labels", sp), exist_ok=True)
        os.makedirs(os.path.join(args.out, "meta", sp), exist_ok=True)
    p, ws, cmd = launch()
    rng = random.Random(args.seed)
    try:
        init = json.loads(ev(cmd, JS_INIT))
        print("init", init, flush=True)
        if not init.get("poseReady"):
            raise RuntimeError("camPresetPose not exposed in page")
        t0 = time.time()
        for split, n in (("train", args.train), ("val", args.val)):
            metas = []
            for i in range(n):
                cam = cams[i % len(cams)]
                nmax = 10 if cam in ("headL", "headR") else 30
                n_mod = rng.randint(3, nmax) if cam in ("headL", "headR") else rng.randint(10, 30)
                d = None
                for attempt in range(6):
                    seed = rng.randrange(1, 2 ** 31 - 1)
                    d = run_sample(cmd, cam, "R" if rng.random() < 0.5 else "L", n_mod, seed)
                    if not d.get("err") and len(d.get("items", [])) >= 2:
                        break
                if not d or d.get("err"):
                    raise RuntimeError("sample failed cam=%s: %s" % (cam, d))
                b64 = d["img"].split(",", 1)[1]
                fn = "%s_%05d_%s" % (split, i, cam)
                open(os.path.join(args.out, "images", split, fn + ".jpg"), "wb").write(base64.b64decode(b64))
                if args.single_class:
                    for it in d["items"]:
                        it["cls"] = 0
                lines = [yolo_pose_line(it) for it in d["items"]]
                open(os.path.join(args.out, "labels", split, fn + ".txt"), "w").write("\n".join(lines) + ("\n" if lines else ""))
                meta = {"file": fn, "camera": cam, "w": W, "h": H, "cam": d["cam"],
                        "items": d["items"], "n_items": len(d["items"]),
                        "n_visible_slots": d.get("n_visible_slots")}
                json.dump(meta, open(os.path.join(args.out, "meta", split, fn + ".json"), "w"))
                metas.append({"file": fn, "camera": cam, "n": len(d["items"]), "cam_pos": d["cam"]["pos"]})
                if (i + 1) % 20 == 0:
                    print("%s %d/%d cam=%s items=%d (%.1fs)" % (split, i + 1, n, cam, len(d["items"]), time.time() - t0), flush=True)
            json.dump(metas, open(os.path.join(args.out, "meta", split + "_index.json"), "w"))
        with open(os.path.join(args.out, "data.yaml"), "w") as f:
            f.write("path: %s\n" % args.out)
            f.write("train: images/train\nval: images/val\n")
            if args.single_class:
                f.write("names:\n  0: module\nkpt_shape: [4, 3]\n")
            else:
                f.write("names:\n  0: module_pan\n  1: module_tray\nkpt_shape: [4, 3]\n")
        with open(os.path.join(args.out, "cameras.json"), "w") as f:
            json.dump({"cameras": cams, "w": W, "h": H, "pose_source": "space_tray_scene_page.camPresetPose"}, f, ensure_ascii=False, indent=2)
        print("done %.1fs" % (time.time() - t0), flush=True)
    finally:
        try:
            ws.close()
        except Exception:
            pass
        p.terminate()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 Marvin M6S Lite CCS-615 URDF 生成双臂三视图/轴测轮廓数据.

真源: fiveages-sim/robot-descriptions-tianji/m6s_lite_ccs_description
  xacro/arm.xacro + xacro/robot.xacro + xacro/arm_mount.xacro + meshes/link1..7.glb
本地缓存: zmax_data/urdf/m6s_lite_ccs/

做法: 按 URDF 关节树做 FK (给定姿态 q) -> 每个 link 的每个 GLB 材质 primitive
顶点变换到基座世界坐标(mm) -> 正交/轴测投影 -> 2D 凸包轮廓 (mm).
输出: tools/space_marvinpro_arm_geom.py (VIEWS_JSON) + arm_views.json + 预览 PNG.
"""
import os, json, struct, math, sys
import numpy as np
from scipy.spatial import ConvexHull

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ASSET = os.path.join(REPO, "zmax_data", "urdf", "m6s_lite_ccs")
PI = math.pi

# 姿态 (degree) — 按 URDF 左右基座 (rpy ∓90°) 分别 IK 求解, 双臂对称前伸下探
Q_LEFT_DEG = [61.2, -57.6, 125.1, 45.0, -74.8, 0.0, 90.0]
Q_RIGHT_DEG = [-60.8, -53.7, 28.0, -61.4, -18.9, -0.5, -88.5]
# 机器人坐标系下 arm_base 安装原点 (mm): 肩梁顶面中央
BASE_ORIGIN_MM = (-50.0, 0.0, 1015.0)
# 与页面一致的 30° 轴测
C30, S30 = math.cos(math.radians(30)), math.sin(math.radians(30))

# URDF 关节树 (xacro/arm.xacro): (xyz m, rpy rad, axis)
JOINTS = [
    ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0, 0, 1)),
    ((0.0, 0.0, 0.0), (PI / 2, 0.0, 0.0), (0, 0, 1)),
    ((0.0, 0.264, 0.0), (-PI / 2, 0.0, 0.0), (0, 0, 1)),
    ((0.018, 0.0, 0.0), (-PI / 2, 0.0, PI), (0, 0, 1)),
    ((0.018, -0.264, 0.0), (-PI / 2, 0.0, PI), (0, 0, 1)),
    ((0.0, 0.0, 0.0), (PI / 2, -PI / 2, 0.0), (0, 0, 1)),
    ((0.0, 0.0, 0.0), (PI / 2, -PI / 2, 0.0), (0, 0, 1)),
]
LIMITS = [(-3.0194, 3.0194), (-2.0595, 2.0595), (-3.0194, 3.0194),
          (-2.5307, 0.7854), (-3.0194, 3.0194), (-1.0472, 1.0472), (-PI / 2, PI / 2)]


def rpy_matrix(r, p, y):
    cr, sr = math.cos(r), math.sin(r)
    cp, sp = math.cos(p), math.sin(p)
    cy, sy = math.cos(y), math.sin(y)
    Rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    Ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
    Rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def homog(xyz, rpy_):
    M = np.eye(4)
    M[:3, :3] = rpy_matrix(*rpy_)
    M[:3, 3] = xyz
    return M


def rot_axis(axis, q):
    a = np.array(axis, float)
    a /= np.linalg.norm(a)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(q) * K + (1 - math.cos(q)) * (K @ K)


def quat_matrix(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def read_glb(path):
    """返回 [{mat: str, verts: (N,3) in glb link frame (node rotation applied)}]."""
    b = open(path, "rb").read()
    off, chunks = 12, {}
    while off < len(b):
        ln, ty = struct.unpack("<I4s", b[off:off + 8])
        off += 8
        chunks[ty] = b[off:off + ln]
        off += ln
    js = json.loads(chunks[b"JSON"])
    binc = chunks.get(b"BIN\x00", b"")

    def acc_arr(ai):
        a = js["accessors"][ai]
        bv = js["bufferViews"][a["bufferView"]]
        o = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        cnt = a["count"]
        comps = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        dt = {5126: np.float32, 5123: np.uint16, 5125: np.uint32, 5121: np.uint8}[a["componentType"]]
        arr = np.frombuffer(binc, dtype=dt, count=cnt * comps, offset=o).reshape(cnt, comps)
        return arr.astype(np.float64)

    mats = js.get("materials", [])
    # apply node transform (mesh node has one rotation quaternion; identity otherwise)
    node = js.get("nodes", [{}])[0]
    Rnode = np.eye(3)
    if "rotation" in node:
        Rnode = quat_matrix(node["rotation"])
    out = []
    for m in js["meshes"]:
        for pr in m["primitives"]:
            pos = acc_arr(pr["attributes"]["POSITION"]) @ Rnode.T
            mi = pr.get("material", 0)
            name = mats[mi].get("name", "white") if mi < len(mats) else "white"
            out.append({"mat": name, "verts": pos})
    return out


def hull2d(pts):
    pts = np.asarray(pts, float)
    if len(pts) < 3:
        return pts.tolist()
    h = ConvexHull(pts)
    poly = pts[h.vertices]
    return np.round(poly, 1).tolist()


def area2d(poly):
    a = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2


def projection(view, P):
    x, y, z = P[:, 0], P[:, 1], P[:, 2]
    if view == "front":   # 看 -X (从机器人正前方看), 横向 = -Y (左臂在屏幕左)
        return np.column_stack([-y, z])
    if view == "top":     # 俯视: X 向右, Y 向上
        return np.column_stack([x, y])
    if view == "side":    # 左视: X 向右, Z 向上
        return np.column_stack([x, z])
    if view == "iso":     # 与页面既有轴测一致
        return np.column_stack([(x - y) * C30, (x + y) * S30 - z])
    raise ValueError(view)


def build_arm(side, glbs):
    """返回每个 link 的 visual primitives 的世界坐标顶点 (mm)."""
    qdeg = Q_LEFT_DEG if side == "left" else Q_RIGHT_DEG
    q = [math.radians(a) for a in qdeg]
    for qi, (lo, hi) in zip(q, LIMITS):
        assert lo - 1e-6 <= qi <= hi + 1e-6, (side, qi, lo, hi)
    direction = 1 if side == "left" else -1
    mount = ((0.0, 0.2146, 0.0), (-PI / 2, 0.0, 0.0)) if side == "left" else ((0.0, -0.2146, 0.0), (PI / 2, 0.0, 0.0))
    M = homog(*mount)
    frames = [M.copy()]
    for (xyz, rpy_, axis), qi in zip(JOINTS, q):
        M = M @ homog(xyz, rpy_)
        R = np.eye(4)
        R[:3, :3] = rot_axis(axis, qi)
        M = M @ R
        frames.append(M.copy())
    # arm_base 世界原点平移 + mm
    Tbase = np.eye(4)
    Tbase[:3, 3] = np.array(BASE_ORIGIN_MM) / 1000.0
    result = []
    for li in range(1, 8):
        Mlink = Tbase @ frames[li]
        # visual origin / scale per xacro
        Tvis = np.eye(4)
        scale = np.array([1.0, 1.0, 1.0])
        if li == 5:
            scale[1] = direction
        if li == 7:
            scale[2] = direction
        if li == 6:
            Tvis[:3, :3] = rpy_matrix(direction * PI / 2, 0, 0)
        prims = []
        for pr in glbs[li]:
            pts = pr["verts"] * scale
            pts = (Tvis @ np.column_stack([pts, np.ones(len(pts))]).T).T[:, :3]
            pts = (Mlink @ np.column_stack([pts, np.ones(len(pts))]).T).T[:, :3] * 1000.0
            prims.append({"mat": pr["mat"], "world": pts})
        result.append(prims)
    # joint origins for joint markers
    jpos = [(Tbase @ frames[i])[:3, 3] * 1000.0 for i in range(1, 8)]
    tcp = (Tbase @ frames[7] @ homog((0, -0.08, 0), (PI / 2, -PI / 2, 0)))[:3, 3] * 1000.0
    return result, jpos, tcp


COLOR_KEY = {"white": "white", "silver": "silver", "black": "black", "default": "white"}


def main():
    glbs = {i: read_glb(os.path.join(ASSET, "meshes", f"link{i}.glb")) for i in range(1, 8)}
    views = {}
    all_joints = {}
    meta = {"q_left_deg": Q_LEFT_DEG, "q_right_deg": Q_RIGHT_DEG, "base_origin_mm": BASE_ORIGIN_MM,
            "source": "Marvin M6S Lite CCS-615 URDF (fiveages-sim/robot-descriptions-tianji)"}
    for view in ("front", "top", "side", "iso"):
        arms_out = {}
        for side in ("left", "right"):
            links, jpos, tcp = build_arm(side, glbs)
            lout = []
            for li, prims in enumerate(links, 1):
                pp = []
                for pr in prims:
                    poly = hull2d(projection(view, pr["world"]))
                    if len(poly) >= 3:
                        pp.append({"mat": COLOR_KEY.get(pr["mat"], "white"),
                                   "pts": poly, "a": round(area2d(poly), 1)})
                pp.sort(key=lambda x: x["a"], reverse=True)
                lout.append({"link": li, "prims": pp})
            # joints/tcp projected
            arms_out[side] = {
                "links": lout,
                "joints": [np.round(projection(view, p[None, :])[0], 1).tolist() for p in jpos],
                "tcp": np.round(projection(view, tcp[None, :])[0], 1).tolist(),
                "tcp3": np.round(tcp, 1).tolist(),
                "j3": np.round(jpos[2], 1).tolist(),
            }
            if view == "front":
                all_joints[side] = {"tcp": np.round(tcp, 1).tolist(), "elbow": np.round(jpos[2], 1).tolist()}
        views[view] = arms_out
    data = {"meta": meta, "arms": views, "pts3": all_joints}
    out_json = os.path.join(ASSET, "arm_views.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    geom_py = os.path.join(HERE, "space_marvinpro_arm_geom.py")
    with open(geom_py, "w", encoding="utf-8") as f:
        f.write('# -*- coding: utf-8 -*-\n# AUTO-GENERATED by tools/gen_m6s_arm_views.py — Marvin M6S Lite CCS-615 URDF 2D 投影轮廓\n')
        f.write('ARM_VIEWS_JSON = r"""' + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + '"""\n')
    print("json", out_json, os.path.getsize(out_json), "B ->", geom_py)
    print("pts3", json.dumps(all_joints, ensure_ascii=False))
    # summary polygon counts
    for view in views:
        n = sum(len(l["prims"]) for s in views[view].values() for l in s["links"])
        pts = sum(len(p["pts"]) for s in views[view].values() for l in s["links"] for p in l["prims"])
        print(view, "polys", n, "pts", pts)
    # preview PNG using PIL
    try:
        from PIL import Image, ImageDraw
        for view in ("front", "top", "side", "iso"):
            polys = []
            for side in ("left", "right"):
                for l in views[view][side]["links"]:
                    for pr in l["prims"]:
                        polys.append((pr["mat"], pr["pts"]))
            allp = [p for _, pts in polys for p in pts]
            xs = [p[0] for p in allp]; ys = [p[1] for p in allp]
            minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
            W, H = 800, 700
            sc = min((W - 80) / (maxx - minx + 1e-6), (H - 80) / (maxy - miny + 1e-6))
            ox = 40 + (W - 80 - (maxx - minx) * sc) / 2
            oy = 40 + (H - 80 - (maxy - miny) * sc) / 2
            img = Image.new("RGB", (W, H), "white"); d = ImageDraw.Draw(img)
            if view != "iso":
                xy = lambda p: (ox + (p[0] - minx) * sc, H - oy - (p[1] - miny) * sc)
            else:
                xy = lambda p: (ox + (p[0] - minx) * sc, H - oy - (p[1] - miny) * sc)
            fill = {"white": "#eef2f7", "silver": "#c8d3df", "black": "#2b3441"}
            edge = {"white": "#7d8fa3", "silver": "#8a99aa", "black": "#111820"}
            for mat, pts in polys:
                d.polygon([xy(p) for p in pts], fill=fill.get(mat, "#eee"), outline=edge.get(mat, "#777"))
            img.save(f"/tmp/arm_{view}.png")
    except Exception as e:
        print("preview skip", e)


if __name__ == "__main__":
    main()

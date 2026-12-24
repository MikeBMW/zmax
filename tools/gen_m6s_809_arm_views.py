#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 Marvin Pro / M6S CCS-809 URDF 生成双臂三视图/轴测轮廓数据.

真源: tianji 官方 Marvin Pro 模拟模型包 Pro-m6-809-gripper
  urdf/Pro-m6-809.urdf + meshes/Link*.STL (Marvin M6-S-CCS-809-V4.0)
本地缓存: zmax_data/urdf/pro_m6s_809/

URDF base_link 坐标系: X 左右(+X=左), Y 前向为 -Y, Z 上.
本页/场景机器人坐标系: X 前, Y 左(+), Z 上 ⇒ 映射 (x,y,z)->(-y,x,z).
做法: URDF FK (7-DOF/臂) + STL 顶点 -> 机器人坐标系(mm) -> 四视图 2D 凸包.
输出: tools/space_marvinpro_arm_geom.py (ARM_VIEWS_JSON) + /tmp 预览图.
"""
import os, json, math, struct, sys
import xml.etree.ElementTree as ET
import numpy as np
from scipy.spatial import ConvexHull
from scipy.optimize import least_squares

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ASSET = os.path.join(REPO, "zmax_data", "urdf", "pro_m6s_809")
URDF = os.path.join(ASSET, "Pro-m6-809.urdf")
PI = math.pi
C30, S30 = math.cos(math.radians(30)), math.sin(math.radians(30))

# --- 解析 URDF ---
ROOT = ET.parse(URDF).getroot()
JOINT_EL = {j.attrib["name"]: j for j in ROOT.findall("joint")}
LIMITS = {}
for i in range(1, 8):
    j = JOINT_EL[f"Joint{i}_L"]
    lim = j.find("limit")
    LIMITS[i] = (float(lim.attrib["lower"]), float(lim.attrib["upper"]))


def rpy_matrix(r, p, y):
    cr, sr = math.cos(r), math.sin(r)
    cp, sp = math.cos(p), math.sin(p)
    cy, sy = math.cos(y), math.sin(y)
    Rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    Ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
    Rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def homog(xyz, rpy):
    M = np.eye(4)
    M[:3, :3] = rpy_matrix(*rpy)
    M[:3, 3] = xyz
    return M


def rotz(q):
    c, s = math.cos(q), math.sin(q)
    R = np.eye(4)
    R[:3, :3] = [[c, -s, 0], [s, c, 0], [0, 0, 1]]
    return R


def j_origin(name):
    o = JOINT_EL[name].find("origin")
    xyz = [float(x) for x in o.attrib.get("xyz", "0 0 0").split()]
    rpy = [float(x) for x in o.attrib.get("rpy", "0 0 0").split()]
    return xyz, rpy


# URDF -> 页面机器人坐标系 (mm)
T_MAP = np.array([[0, -1, 0, 0], [1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], float)

# 手臂链路: 7 revolute + 固定末端 (Link8 法兰 + 腕部相机 + 夹爪主体)
CHAIN = [
    ("Joint1_{s}", "Link1_{s}"),
    ("Joint2_{s}", "Link2_{s}"),
    ("Joint3_{s}", "Link3_{s}"),
    ("Joint4_{s}", "Link4_{s}"),
    ("Joint5_{s}", "Link5_{s}"),
    ("Joint6_{s}", "Link6_{s}"),
    ("Joint7_{s}", "Link7_{s}"),
]
FIXED_TAIL = [
    ("JointTCP_{s}", None),
    ("Joint8_{s}", "Link8_{s}"),
    ("Joint_{side}_wrist", None),
    ("Arm_{ab}9_Joint", None),
]

# 读 STL
_cache = {}
def read_stl(path):
    if path in _cache:
        return _cache[path]
    b = open(path, "rb").read()
    if b[:5].lower() == b"solid" and b"facet" in b[:1000]:
        raise RuntimeError("ascii stl not supported " + path)
    n = struct.unpack("<I", b[80:84])[0]
    arr = np.frombuffer(b, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]),
                        count=n, offset=84)
    v = arr["v"].reshape(-1, 3).astype(np.float64)
    v = np.unique(v, axis=0)  # 去重
    _cache[path] = v
    return v


def link_mesh_path(link):
    el = [l for l in ROOT.findall("link") if l.attrib["name"] == link]
    if not el:
        return None, None
    vis = el[0].find("visual")
    if vis is None:
        return None, None
    mesh = vis.find(".//mesh")
    if mesh is None:
        return None, None
    fn = mesh.attrib["filename"].replace("package://Pro-m6-809/meshes/", "")
    o = vis.find("origin")
    xyz = [float(x) for x in o.attrib.get("xyz", "0 0 0").split()] if o is not None else [0, 0, 0]
    rpy = [float(x) for x in o.attrib.get("rpy", "0 0 0").split()] if o is not None else [0, 0, 0]
    return os.path.join(ASSET, "meshes", fn), homog(xyz, rpy)


def fk_arm(side, q):
    """返回 {name: M_our(mm)}; side 'L'|'R'; q rad list 7."""
    s = side
    side_word = "Left" if side == "L" else "Right"
    ab = "L" if side == "L" else "R"
    M = np.eye(4)
    frames = {}
    for idx, (jn, ln) in enumerate(CHAIN, 1):
        xyz, rpy = j_origin(jn.format(s=s))
        M = M @ homog(xyz, rpy) @ rotz(q[idx - 1])
        frames[ln.format(s=s)] = T_MAP @ M
    # fixed 尾段 (Link8 后分叉: 腕部相机 / 夹爪主体 都是 Link8 的子节点)
    # JointTCP -> TCP_Link -> Joint8 -> Link8
    name = f"JointTCP_{s}"
    xyz, rpy = j_origin(name)
    M = M @ homog(xyz, rpy)
    frames["TCP_" + s] = T_MAP @ M
    name = f"Joint8_{s}"
    xyz, rpy = j_origin(name)
    M = M @ homog(xyz, rpy)
    frames[f"Link8_{s}"] = T_MAP @ M
    M8 = M.copy()
    # wrist camera
    name = f"Joint_{side_word}_wrist"
    xyz, rpy = j_origin(name)
    MW = M8 @ homog(xyz, rpy)
    frames[f"Link_{side_word}_wrist"] = T_MAP @ MW
    # gripper body (Arm9)
    name = f"Arm_{ab}9_Joint"
    xyz, rpy = j_origin(name)
    MA = M8 @ homog(xyz, rpy)
    frames[f"Arm_{ab}9_Link"] = T_MAP @ MA
    return frames


# 轮廓/投影
def projection(view, P):
    x, y, z = P[:, 0], P[:, 1], P[:, 2]
    if view == "front":
        return np.column_stack([-y, z])
    if view == "top":
        return np.column_stack([x, y])
    if view == "side":
        return np.column_stack([x, z])
    if view == "iso":
        return np.column_stack([(x - y) * C30, (x + y) * S30 - z])
    raise ValueError(view)


def hull2d(pts):
    pts = np.asarray(pts, float)
    if len(pts) < 3:
        return pts.tolist()
    try:
        h = ConvexHull(pts)
        poly = pts[h.vertices]
    except Exception:
        return pts[:3].tolist()
    return np.round(poly, 1).tolist()


def area2d(poly):
    a = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2


# 颜色: 肩/关节 silver, 大臂/小臂 white, 腕/夹爪 black
LINK_MAT = {
    "Link1": "silver", "Link2": "white", "Link3": "white", "Link4": "silver",
    "Link5": "white", "Link6": "silver", "Link7": "white", "Link8": "silver",
    "Link_Left_wrist": "black", "Link_Right_wrist": "black",
    "Arm_L9_Link": "black", "Arm_R9_Link": "black",
}


def solve_pose(side):
    """IK 到自然前伸下探姿态: 工具轴朝下, 左/右对称."""
    is_left = side == "L"
    sign = 1.0 if is_left else -1.0
    # 机器人坐标目标 (mm): 前伸 250, 向外 380, 下探至 z=580
    target_p = np.array([420.0, sign * 280.0, 600.0]) / 1000.0
    # 期望 TCP 姿态: local z (工具轴) -> 世界 -Z, local x -> 世界 +X
    R_target = np.array([[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]])

    def rot_err(R):
        # rotation vector of R_target @ R.T
        E = R_target @ R.T
        tr = np.clip((np.trace(E) - 1) / 2, -1, 1)
        ang = math.acos(tr)
        if ang < 1e-8:
            return np.zeros(3)
        v = np.array([E[2, 1] - E[1, 2], E[0, 2] - E[2, 0], E[1, 0] - E[0, 1]]) / (2 * math.sin(ang))
        return v * ang

    def resid(q):
        fr = fk_arm(side, q)
        M = fr["TCP_" + side]
        pe = (M[:3, 3] - target_p) * 1000.0
        re = rot_err(M[:3, :3]) * 120.0
        # 轻微正则让关节不贴近极限、肘部略向外/下
        reg = 0.01 * q
        return np.concatenate([pe * 2.0, re, reg])

    bounds = ([LIMITS[i][0] + 0.03 for i in range(1, 8)],
              [LIMITS[i][1] - 0.03 for i in range(1, 8)])
    rng = np.random.default_rng(7 if is_left else 11)
    best = None
    seeds = [np.zeros(7)]
    for _ in range(24):
        seeds.append(rng.uniform(bounds[0], bounds[1]))
    for s0 in seeds:
        # 用左右镜像初值增加多样性
        for q0 in (s0, s0 * np.array([1, -1, 1, 1, -1, 1, 1])):
            try:
                res = least_squares(resid, np.clip(q0, bounds[0], bounds[1]), bounds=bounds,
                                    max_nfev=400, xtol=1e-10, ftol=1e-10)
            except Exception:
                continue
            c = np.linalg.norm(res.fun)
            if best is None or c < best[0]:
                best = (c, res.x)
    q = best[1]
    fr = fk_arm(side, q)
    p = fr["TCP_" + side][:3, 3] * 1000
    print(side, "cost", round(best[0], 2), "qdeg", np.round(np.degrees(q), 1).tolist(),
          "tcp", np.round(p, 1).tolist())
    return q


# 姿态 (由 IK 计算后固定写入, 页面重建可复现)
Q_LEFT_DEG = [44.9, -51.6, 1.0, -71.2, -118.5, 35.7, 41.9]
Q_RIGHT_DEG = [-44.9, -51.6, -1.0, -71.2, 118.5, 35.7, -41.9]


def set_poses():
    global Q_LEFT_DEG, Q_RIGHT_DEG
    ql = solve_pose("L") if Q_LEFT_DEG is None else np.radians(Q_LEFT_DEG)
    qr = solve_pose("R") if Q_RIGHT_DEG is None else np.radians(Q_RIGHT_DEG)
    Q_LEFT_DEG = np.round(np.degrees(ql), 1).tolist()
    Q_RIGHT_DEG = np.round(np.degrees(qr), 1).tolist()
    return ql, qr


# 肩关节嵌入立柱: 相对官方安装点向内侧/下方平移 (mm), 避免连接处外凸
MOUNT_SHIFT_INWARD_MM = 55.0
MOUNT_SHIFT_DOWN_MM = -169.0   # 负值=上移: URDF 肩高 1121 → 1290 (立柱顶/脖颈交界处, 与底盘中心同轴)


def build_arm(side, q):
    fr = fk_arm(side, q)
    sign = 1.0 if side == "L" else -1.0
    shift = np.array([0.0, -sign * MOUNT_SHIFT_INWARD_MM, -MOUNT_SHIFT_DOWN_MM]) / 1000.0
    for M in fr.values():
        M[:3, 3] += shift
    names = [f"Link{i}_{side}" for i in range(1, 9)] + [f"Link_{'Left' if side=='L' else 'Right'}_wrist", f"Arm_{side}9_Link"]
    out_links = []
    for link in names:
        M = fr[link]
        path, Tvis = link_mesh_path(link)
        if path is None or not os.path.exists(path):
            continue
        verts = read_stl(path)  # m
        pts = (M @ (Tvis @ np.column_stack([verts, np.ones(len(verts))]).T)).T[:, :3] * 1000.0
        mat = LINK_MAT.get(link.split("_")[0], "white")
        if link.startswith("Link") and link[4:5].isdigit():
            mat = LINK_MAT.get("Link" + link[4], "white")
        elif "wrist" in link:
            mat = "black"
        elif link.startswith("Arm_"):
            mat = "black"
        out_links.append({"link": link, "prims": [{"mat": mat, "world": pts}]})
    jpos = [(fr[f"Link{i}_{side}"][:3, 3]) * 1000.0 for i in range(1, 8)]
    tcp = fr["TCP_" + side][:3, 3] * 1000.0
    return out_links, jpos, tcp


def main():
    global Q_LEFT_DEG, Q_RIGHT_DEG
    # 固定姿态 (IK 结果, avoid re-solving every run)
    QL = np.radians(Q_LEFT_DEG)
    QR = np.radians(Q_RIGHT_DEG)
    views = {}
    all_joints = {}
    meta = {"q_left_deg": Q_LEFT_DEG, "q_right_deg": Q_RIGHT_DEG,
            "shoulder_span_mm": 291.0, "shoulder_z_mm": 1290.0,
            "reach_mm": 809.0,
            "source": "Marvin M6S CCS-809 URDF (tianji Pro-m6-809-gripper / M6-S-CCS-809-V4.0)"}
    built = {}
    for side, q in (("left", QL), ("right", QR)):
        built[side] = build_arm(side[:1].upper(), q) if False else build_arm(side[0].upper(), q)
    for view in ("front", "top", "side", "iso"):
        arms_out = {}
        for side in ("left", "right"):
            links, jpos, tcp = built[side]
            lout = []
            for li, item in enumerate(links, 1):
                pp = []
                for pr in item["prims"]:
                    poly = hull2d(projection(view, pr["world"]))
                    if len(poly) >= 3:
                        pp.append({"mat": pr["mat"], "pts": poly, "a": round(area2d(poly), 1)})
                pp.sort(key=lambda x: x["a"], reverse=True)
                lout.append({"link": li, "prims": pp})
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
        f.write("# -*- coding: utf-8 -*-\n# AUTO-GENERATED by tools/gen_m6s_809_arm_views.py — Marvin M6S CCS-809 URDF 2D 投影轮廓\n")
        f.write('ARM_VIEWS_JSON = r"""' + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + '"""\n')
    print("json", out_json, os.path.getsize(out_json), "B ->", geom_py)
    print("pts3", json.dumps(all_joints, ensure_ascii=False))
    for view in views:
        n = sum(len(l["prims"]) for s in views[view].values() for l in s["links"])
        pts = sum(len(p["pts"]) for s in views[view].values() for l in s["links"] for p in l["prims"])
        print(view, "polys", n, "pts", pts)
    # preview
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
            W, H = 900, 800
            sc = min((W - 80) / (maxx - minx + 1e-6), (H - 80) / (maxy - miny + 1e-6))
            ox = 40 + (W - 80 - (maxx - minx) * sc) / 2
            oy = 40 + (H - 80 - (maxy - miny) * sc) / 2
            img = Image.new("RGB", (W, H), "white"); d = ImageDraw.Draw(img)
            xy = lambda p: (ox + (p[0] - minx) * sc, H - oy - (p[1] - miny) * sc)
            fill = {"white": "#eef2f7", "silver": "#c8d3df", "black": "#2b3441"}
            edge = {"white": "#7d8fa3", "silver": "#8a99aa", "black": "#111820"}
            for mat, pts in polys:
                d.polygon([xy(p) for p in pts], fill=fill.get(mat, "#eee"), outline=edge.get(mat, "#777"))
            img.save(f"/tmp/arm809_{view}.png")
    except Exception as e:
        print("preview skip", e)


if __name__ == "__main__":
    # 先 IK 求姿态，再按固定 Q 生成
    ql, qr = set_poses()
    main()

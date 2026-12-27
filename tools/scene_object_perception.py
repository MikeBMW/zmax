# -*- coding: utf-8 -*-
"""摆盘场景对象视觉感知 (scene_marvin_900) —— 真实图像算法, 不是读 scene.json.

输入: 顶视/俯视图像 (JPEG/PNG dataURL 或 base64)
输出:
  tables       : 黄桌 / 灰桌 (HSV 颜色分割 + 最大轮廓 + 几何拟合)
  flip_motors  : flipN / flipS (暗色机体 + 金属叉爪 ROI 几何特征)
  toolchangers : 左/右三工位更换治具 (米色桌面内暗色结构 + 邻近聚类 + 三工位估算)

依赖: opencv-python + numpy (gui-venv311 已有 cv2 5.0.0 / numpy 2.4.6)
限制: 当前为经典 CV 检测 (非 YOLO 权重)；输入视角需能看见目标；遮挡时返回空列表,
      不伪造检测框。返回框为像素坐标 [x,y,w,h]。
"""
from __future__ import annotations

import base64
import time

import cv2
import numpy as np

_MODEL = "classic-cv-scene-objects-v1"


def decode_image(data):
    """data: dataURL / base64 str / bytes -> BGR ndarray."""
    if data is None:
        return None
    if isinstance(data, (bytes, bytearray)):
        raw = bytes(data)
    else:
        s = str(data).strip()
        if s.startswith("data:"):
            s = s.split(",", 1)[-1]
        try:
            raw = base64.b64decode(s)
        except Exception:
            return None
    arr = np.frombuffer(raw, dtype=np.uint8)
    if arr.size == 0:
        return None
    im = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
    if im is None:
        return None
    if im.ndim == 2:
        return cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    if im.ndim == 3 and im.shape[2] == 4:
        # 场景渲染帧透明底: 先合成到白底, 否则透明区域在 BGR 里变黑, 会把所有暗物体连成一块
        a = im[:, :, 3:4].astype(np.float32) / 255.0
        bgr = im[:, :, :3].astype(np.float32)
        return np.clip(bgr * a + 255.0 * (1.0 - a), 0, 255).astype(np.uint8)
    return im


def _fill_contour(shape, cnt):
    m = np.zeros(shape[:2], np.uint8)
    cv2.drawContours(m, [cnt], -1, 255, -1)
    return m


def _bbox_from_contour(cnt):
    x, y, w, h = cv2.boundingRect(cnt)
    return [int(x), int(y), int(w), int(h)]


def _detect_tables(img_bgr, hsv):
    H, W = img_bgr.shape[:2]
    out_tables = []
    # 黄色/米色桌面: HSV 色相 10..35, 饱和 25..110, 明度 120..245
    beige = cv2.inRange(hsv, (10, 25, 120), (35, 110, 245))
    beige = cv2.morphologyEx(beige, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    beige = cv2.morphologyEx(beige, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    cnts, _ = cv2.findContours(beige, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    yellow_cnt = None
    min_area = max(3000.0, 0.004 * W * H)
    if cnts:
        c = max(cnts, key=cv2.contourArea)
        _bb0 = _bbox_from_contour(c)
        # 顶视/高俯视的黄桌是长条竖向台面; 斜视/遮挡帧 (如 topcam 被机器人挡住) 不认成黄桌
        _orient_ok = (_bb0[3] >= _bb0[2] * 0.8) or (cv2.contourArea(c) >= 0.06 * W * H)
        if cv2.contourArea(c) >= min_area and _orient_ok:
            # 桌面可能被料盘/机械臂分成几块米色: 合并同列附近的所有米色块, 否则下半个治具会落在桌面掩膜外
            near = [c]
            x0, y0, w0, h0 = _bb0
            near_min = max(500.0, 0.0006 * W * H)
            for q in cnts:
                if q is c or cv2.contourArea(q) < near_min:
                    continue
                qb = _bbox_from_contour(q)
                qcx = qb[0] + qb[2] / 2.0
                if not (x0 - 0.25 * w0 <= qcx <= x0 + 1.25 * w0):
                    continue
                # 同列且不远离主桌面 (纵向间隔不超过主桌面高度)
                if qb[1] > y0 + h0 + h0 * 0.5 or qb[1] + qb[3] < y0 - h0 * 0.5:
                    continue
                near.append(q)
            if len(near) > 1:
                allpts = np.vstack([q.reshape(-1, 2) for q in near])
                yellow_cnt = cv2.convexHull(allpts)
                bbox = _bbox_from_contour(yellow_cnt)
                area_px = int(round(sum(cv2.contourArea(q) for q in near)))
            else:
                yellow_cnt = c
                bbox = _bbox_from_contour(c)
                area_px = int(round(cv2.contourArea(c)))
            cx = bbox[0] + bbox[2] / 2.0
            cy = bbox[1] + bbox[3] / 2.0
            out_tables.append({
                "id": "yellow_table",
                "name": "黄桌",
                "bbox": bbox,
                "center": [round(cx, 1), round(cy, 1)],
                "area_px": area_px,
                "conf": round(min(0.99, 0.70 + min(0.29, area_px / (W * H * 2.0))), 3),
                "method": "hsv_beige_contours_union",
            })
    # 灰桌: 冷灰 (低饱和/偏蓝灰) 大平面; 若黄桌已检出, 限制在黄桌左侧
    gray = cv2.inRange(hsv, (90, 8, 55), (120, 95, 245))
    gray = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
    gray = cv2.morphologyEx(gray, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    if yellow_cnt is not None:
        yb = _bbox_from_contour(yellow_cnt)
        gray[:, max(0, yb[0] - 2):] = 0
    cnts, _ = cv2.findContours(gray, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if cnts:
        c = max(cnts, key=cv2.contourArea)
        if cv2.contourArea(c) >= max(5000.0, 0.008 * W * H):
            bbox = _bbox_from_contour(c)
            M = cv2.moments(c)
            cx = float(M["m10"] / M["m00"]) if M["m00"] else bbox[0] + bbox[2] / 2.0
            cy = float(M["m01"] / M["m00"]) if M["m00"] else bbox[1] + bbox[3] / 2.0
            out_tables.append({
                "id": "gray_table",
                "name": "灰桌",
                "bbox": bbox,
                "center": [round(cx, 1), round(cy, 1)],
                "area_px": int(round(cv2.contourArea(c))),
                "conf": round(min(0.95, 0.62 + min(0.30, cv2.contourArea(c) / (W * H * 3.0))), 3),
                "method": "hsv_cool_gray_contour",
            })
    return out_tables, yellow_cnt, beige


def _find_dark_boxes(hsv, min_area=150):
    dark = cv2.inRange(hsv, (0, 0, 0), (180, 255, 85))
    # 场景渲染帧是黑色背景 (V≈13): 去掉与图像边框连通的暗色背景, 只保留画面内部暗物体
    nlab, lab = cv2.connectedComponents(dark)
    if nlab > 1:
        border = np.unique(np.concatenate([lab[0, :], lab[-1, :], lab[:, 0], lab[:, -1]]))
        border = border[border > 0]
        if len(border):
            bg = np.isin(lab, border)
            dark[bg] = 0
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    cnts, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in cnts:
        a = cv2.contourArea(c)
        if a < min_area:
            continue
        boxes.append({"bbox": _bbox_from_contour(c), "area": float(a)})
    return boxes, dark


def _fork_feature(img_bgr, bbox):
    """在暗色电机机体右侧找低饱和高亮金属叉/轴, 返回像素中心与最右点."""
    x, y, w, h = bbox
    H, W = img_bgr.shape[:2]
    x0 = max(0, x + w - 5)
    x1 = min(W, x + w + max(40, int(w * 2.4)))
    y0 = max(0, y - max(10, int(h * 0.35)))
    y1 = min(H, y + h + max(10, int(h * 0.35)))
    if x1 <= x0 or y1 <= y0:
        return None
    sub = img_bgr[y0:y1, x0:x1]
    sh = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    metal = cv2.inRange(sh, (0, 0, 80), (180, 70, 245))
    metal = cv2.morphologyEx(metal, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    cnts, _ = cv2.findContours(metal, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for c in cnts:
        a = cv2.contourArea(c)
        bx, by, bw, bh = cv2.boundingRect(c)
        if a < 20 or bw < 8:
            continue
        # 叉指: 横向延伸; 优先面积大且离机体近
        score = a + bw * 1.5 - bx * 0.2
        if best is None or score > best[0]:
            best = (score, c)
    if not best:
        return None
    c = best[1]
    bx, by, bw, bh = cv2.boundingRect(c)
    M = cv2.moments(c)
    cx = x0 + (M["m10"] / M["m00"] if M["m00"] else bx + bw / 2.0)
    cy = y0 + (M["m01"] / M["m00"] if M["m00"] else by + bh / 2.0)
    # 叉尖取轮廓最右点 (平均右侧 5% 点)
    pts = c.reshape(-1, 2)
    pts = pts[np.argsort(pts[:, 0])[-max(1, len(pts) // 20):]]
    tipx = x0 + float(pts[:, 0].mean())
    tipy = y0 + float(pts[:, 1].mean())
    return {"fork_axis_px": [round(cx, 1), round(cy, 1)],
            "fork_tip_px": [round(tipx, 1), round(tipy, 1)],
            "fork_bbox": [int(x0 + bx), int(y0 + by), int(bw), int(bh)]}


def _detect_flip_motors(img_bgr, hsv, tables, yellow_cnt):
    H, W = img_bgr.shape[:2]
    if yellow_cnt is None:
        return []
    boxes, _ = _find_dark_boxes(hsv, min_area=400)
    table_mask = _fill_contour(img_bgr.shape, yellow_cnt) if yellow_cnt is not None else None
    yellow_bbox = _bbox_from_contour(yellow_cnt) if yellow_cnt is not None else None
    yellow_cx = (yellow_bbox[0] + yellow_bbox[2] / 2.0) if yellow_bbox else W / 2.0
    cands = []
    for b in boxes:
        x, y, w, h = b["bbox"]
        a = b["area"]
        cx, cy = x + w / 2.0, y + h / 2.0
        if not (45 <= w <= 165 and 35 <= h <= 135):
            continue
        if a < max(500.0, 0.0004 * W * H):
            continue
        ar = w / max(1.0, float(h))
        if ar < 0.65 or ar > 2.3:
            continue
        if y <= 2 or (y + h) >= H - 2:
            continue                       # 被画面边缘裁掉的半边物体不认
        if table_mask is not None and 0 <= int(cy) < H and 0 <= int(cx) < W:
            if table_mask[int(cy), int(cx)] > 0:
                continue
        # 翻转电机在中间夹桌/黄桌左侧 (世界 x=91, 黄桌中心 x=650); 排除黄桌/红车右侧的暗块
        if yellow_bbox is not None and cx > yellow_cx:
            continue
        # 排除灰桌货架/托盘里的大块 (通常 >165px); 本尺寸段主要剩翻转电机机体
        cands.append(b)
    # 取面积最大前 2 个, 按图像 y 从上到下映射 flipN / flipS (顶视标准: +Y 向上)
    cands = sorted(cands, key=lambda z: z["area"], reverse=True)[:2]
    cands = sorted(cands, key=lambda z: z["bbox"][1])
    out = []
    for i, b in enumerate(cands):
        bbox = b["bbox"]
        x, y, w, h = bbox
        cx, cy = x + w / 2.0, y + h / 2.0
        mid = (i == 0) if len(cands) == 2 else (cy < H / 2.0)
        mid_id = "flipN" if mid else "flipS"
        feat = _fork_feature(img_bgr, bbox) or {}
        out.append({
            "id": mid_id,
            "name": "翻转电机 " + mid_id,
            "bbox": bbox,
            "center": [round(cx, 1), round(cy, 1)],
            "area_px": int(round(b["area"])),
            "conf": round(min(0.96, 0.62 + min(0.34, b["area"] / 8000.0)), 3),
            "method": "dark_body_bbox+metal_fork",
            **feat,
        })
    return out


def _cluster_boxes(boxes, gap=45):
    clusters = []
    for b in sorted(boxes, key=lambda z: (z["bbox"][1], z["bbox"][0])):
        x, y, w, h = b["bbox"]
        placed = False
        for cl in clusters:
            x0 = min(q["bbox"][0] for q in cl)
            y0 = min(q["bbox"][1] for q in cl)
            x1 = max(q["bbox"][0] + q["bbox"][2] for q in cl)
            y1 = max(q["bbox"][1] + q["bbox"][3] for q in cl)
            if not (x > x1 + gap or x + w < x0 - gap or y > y1 + gap or y + h < y0 - gap):
                cl.append(b)
                placed = True
                break
        if not placed:
            clusters.append([b])
    return clusters


def _yellow_inner_boxes(hsv, yellow_cnt, erode=25):
    H, W = hsv.shape[:2]
    if yellow_cnt is None:
        return [], None
    hull = cv2.convexHull(yellow_cnt)
    tmask = np.zeros(hsv.shape[:2], np.uint8)
    cv2.drawContours(tmask, [hull], -1, 255, -1)
    er = cv2.erode(tmask, np.ones((erode, erode), np.uint8))
    boxes, _ = _find_dark_boxes(hsv, min_area=120)
    inside = []
    for b in boxes:
        x, y, w, h = b["bbox"]
        cx, cy = int(x + w / 2), int(y + h / 2)
        if 0 <= cx < W and 0 <= cy < H and er[cy, cx] > 0:
            inside.append(b)
    return inside, er


def _is_pan_box(b):
    x, y, w, h = b["bbox"]
    a = b["area"]
    ar = w / max(1.0, float(h))
    return (82 <= w <= 125 and 105 <= h <= 165 and 0.58 <= ar <= 0.95 and 5000 <= a <= 15000)


def _is_tray_box(b):
    x, y, w, h = b["bbox"]
    a = b["area"]
    ar = w / max(1.0, float(h))
    return (w >= 170 and 100 <= h <= 260 and 1.0 <= ar <= 2.2 and a >= 18000)


def _detect_pans(img_bgr, hsv, yellow_cnt):
    """方盘识别: 黄桌内 12 槽暗色网格 (2x6 视觉排布), 与治具暗块/大 Tray 网格区分."""
    if yellow_cnt is None:
        return []
    inside, _ = _yellow_inner_boxes(hsv, yellow_cnt, erode=25)
    cands = [b for b in inside if _is_pan_box(b)]
    cands = sorted(cands, key=lambda z: z["bbox"][1])
    out = []
    yb = _bbox_from_contour(yellow_cnt)
    ycy = yb[1] + yb[3] / 2.0
    for i, b in enumerate(cands):
        x, y, w, h = b["bbox"]
        cx, cy = x + w / 2.0, y + h / 2.0
        # 方盘在黄桌上下两侧: 上=+Y 对应 L_tab1, 下=-Y 对应 R_tab1
        side = "L" if cy < ycy else "R"
        pid = "L_tab1" if side == "L" else "R_tab1"
        out.append({
            "id": pid, "side": side, "name": "方盘 " + pid,
            "bbox": b["bbox"], "center": [round(cx, 1), round(cy, 1)],
            "area_px": int(round(b["area"])),
            "conf": round(min(0.95, 0.60 + min(0.34, b["area"] / 12000.0)), 3),
            "method": "yellow_table_dark_12slot_grid",
        })
    return out


def _detect_trays(img_bgr, hsv, yellow_cnt):
    """Tray盘识别: 黄桌内大暗色槽网格 (MOD30 3x10 容器)."""
    if yellow_cnt is None:
        return []
    inside, _ = _yellow_inner_boxes(hsv, yellow_cnt, erode=25)
    cands = [b for b in inside if _is_tray_box(b)]
    cands = sorted(cands, key=lambda z: z["bbox"][1])
    out = []
    for i, b in enumerate(cands):
        x, y, w, h = b["bbox"]
        cx, cy = x + w / 2.0, y + h / 2.0
        tid = "tray_%d" % (i + 1)
        out.append({
            "id": tid, "name": "Tray盘 " + tid,
            "bbox": b["bbox"], "center": [round(cx, 1), round(cy, 1)],
            "area_px": int(round(b["area"])),
            "conf": round(min(0.95, 0.62 + min(0.33, b["area"] / 45000.0)), 3),
            "method": "yellow_table_large_dark_grid",
        })
    return out


def _detect_toolchangers(img_bgr, hsv, yellow_cnt):
    if yellow_cnt is None:
        return []
    H, W = img_bgr.shape[:2]
    hull = cv2.convexHull(yellow_cnt)
    tmask = np.zeros(img_bgr.shape[:2], np.uint8)
    cv2.drawContours(tmask, [hull], -1, 255, -1)
    er = cv2.erode(tmask, np.ones((25, 25), np.uint8))
    boxes, _ = _find_dark_boxes(hsv, min_area=120)
    inside = []
    for b in boxes:
        x, y, w, h = b["bbox"]
        cx, cy = int(x + w / 2), int(y + h / 2)
        if 0 <= cx < W and 0 <= cy < H and er[cy, cx] > 0:
            # 排除方盘网格与 Tray 大网格, 只保留治具自身暗色结构(含标签/被臂遮挡的分段)
            if _is_pan_box(b) or _is_tray_box(b):
                continue
            if b["area"] < 400:
                continue
            inside.append(b)
    clusters = _cluster_boxes(inside, gap=30)
    cands = []
    for cl in clusters:
        x0 = min(q["bbox"][0] for q in cl)
        y0 = min(q["bbox"][1] for q in cl)
        x1 = max(q["bbox"][0] + q["bbox"][2] for q in cl)
        y1 = max(q["bbox"][1] + q["bbox"][3] for q in cl)
        w, h = x1 - x0, y1 - y0
        area_sum = sum(q["area"] for q in cl)
        if not (50 <= w <= 270 and 100 <= h <= 330):
            continue
        if area_sum < 3000 or area_sum > 34000:
            continue
        cands.append({"bbox": [int(x0), int(y0), int(w), int(h)],
                      "area": float(area_sum), "n": len(cl)})
    cands = sorted(cands, key=lambda z: z["bbox"][1])
    out = []
    if len(cands) > 2:
        cands = sorted(cands, key=lambda z: z["area"], reverse=True)[:2]
        cands = sorted(cands, key=lambda z: z["bbox"][1])
    for i, b in enumerate(cands):
        x, y, w, h = b["bbox"]
        cx, cy = x + w / 2.0, y + h / 2.0
        upper = (i == 0) if len(cands) == 2 else (cy < H / 2.0)
        side = "L" if upper else "R"
        fid = "toolchanger_" + side
        # 三工位估算: 沿夹具长轴三等分; 顶视顶部=+Y. L 夹具: S/Q/T 从上到下; R 夹具: T/Q/S
        top_key = "S" if side == "L" else "T"
        bot_key = "T" if side == "L" else "S"
        xs = x + w * 0.5
        bays = {
            top_key: [round(xs, 1), round(y + h / 6.0, 1)],
            "Q": [round(xs, 1), round(y + h / 2.0, 1)],
            bot_key: [round(xs, 1), round(y + 5.0 * h / 6.0, 1)],
        }
        out.append({
            "id": fid,
            "side": side,
            "name": "末端执行器更换治具 " + side,
            "bbox": b["bbox"],
            "center": [round(cx, 1), round(cy, 1)],
            "area_px": int(round(b["area"])),
            "conf": round(min(0.94, 0.60 + min(0.34, b["area"] / 30000.0)), 3),
            "bays": bays,
            "bays_method": "vertical_thirds_estimate",
            "method": "beige_table_inner_dark_cluster",
        })
    # 上=+Y 对应 L, 下=-Y 对应 R; 如果映射反了, 按 bbox 相对中心 y 重排
    return out


_REF_H = 1062  # 校准高度: 所有像素阈值按此高度标定, 其他高度先归一化再检测, 输出坐标还原


def _scale_result_xy(obj, sx, sy):
    """把归一化高度图上检测到的结果 (bbox/center/points/area) 还原到原图像素坐标."""
    if not isinstance(obj, dict):
        return obj
    area_s = max(1e-9, sx * sy)
    for k in ("bbox", "fork_bbox"):
        if isinstance(obj.get(k), (list, tuple)) and len(obj[k]) == 4:
            x, y, w, h = obj[k]
            obj[k] = [int(round(x * sx)), int(round(y * sy)), int(round(w * sx)), int(round(h * sy))]
    for k in ("center", "fork_axis_px", "fork_tip_px"):
        if isinstance(obj.get(k), (list, tuple)) and len(obj[k]) == 2:
            obj[k] = [round(obj[k][0] * sx, 1), round(obj[k][1] * sy, 1)]
    if isinstance(obj.get("polygon"), list):
        obj["polygon"] = [[round(p[0] * sx, 1), round(p[1] * sy, 1)]
                          if isinstance(p, (list, tuple)) and len(p) == 2 else p for p in obj["polygon"]]
    if isinstance(obj.get("bays"), dict):
        for k in list(obj["bays"].keys()):
            v = obj["bays"][k]
            if isinstance(v, (list, tuple)) and len(v) == 2:
                obj["bays"][k] = [round(v[0] * sx, 1), round(v[1] * sy, 1)]
    if "area_px" in obj:
        obj["area_px"] = int(round(obj["area_px"] / area_s))
    return obj


def detect_objects(img_bgr):
    t0 = time.time()
    if img_bgr is None or getattr(img_bgr, "size", 0) == 0:
        return {"ok": False, "err": "empty image", "model": _MODEL}
    H0, W0 = img_bgr.shape[:2]
    if H0 != _REF_H:
        wn = max(1, int(round(W0 * (_REF_H / float(H0)))))
        small = cv2.resize(img_bgr, (wn, _REF_H), interpolation=cv2.INTER_AREA)
        sub = detect_objects(small)
        if not sub.get("ok"):
            return sub
        sx, sy = W0 / float(wn), H0 / float(_REF_H)
        for t in sub.get("tables") or []:
            _scale_result_xy(t, sx, sy)
        for f in sub.get("flip_motors") or []:
            _scale_result_xy(f, sx, sy)
        for t in sub.get("toolchangers") or []:
            _scale_result_xy(t, sx, sy)
        for t in sub.get("pans") or []:
            _scale_result_xy(t, sx, sy)
        for t in sub.get("trays") or []:
            _scale_result_xy(t, sx, sy)
        sub["image_size"] = [int(W0), int(H0)]
        sub["stats"] = dict(sub.get("stats") or {})
        sub["stats"]["normalized_height"] = _REF_H
        sub["stats"]["scale_xy"] = [round(sx, 4), round(sy, 4)]
        sub["stats"]["ms"] = round((time.time() - t0) * 1000.0, 2)
        return sub
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    tables, yellow_cnt, _beige = _detect_tables(img_bgr, hsv)
    flips = _detect_flip_motors(img_bgr, hsv, tables, yellow_cnt)
    tools = _detect_toolchangers(img_bgr, hsv, yellow_cnt)
    pans = _detect_pans(img_bgr, hsv, yellow_cnt)
    trays = _detect_trays(img_bgr, hsv, yellow_cnt)
    return {
        "ok": True,
        "model": _MODEL,
        "image_size": [int(W0), int(H0)],
        "tables": tables,
        "flip_motors": flips,
        "toolchangers": tools,
        "pans": pans,
        "trays": trays,
        "counts": {"tables": len(tables), "flip_motors": len(flips), "toolchangers": len(tools),
                   "pans": len(pans), "trays": len(trays)},
        "stats": {"ms": round((time.time() - t0) * 1000.0, 2)},
    }


def perceive_payload(body):
    """HTTP API 入口: body {img|image|frame: dataURL/base64}; 可带 frame_id/ts_ms."""
    body = body if isinstance(body, dict) else {}
    t_recv = time.time()
    raw = body.get("img") or body.get("image") or body.get("frame")
    if not raw:
        return {"ok": False, "err": "missing img/image/frame", "model": _MODEL}
    img = decode_image(raw)
    if img is None:
        return {"ok": False, "err": "image decode failed", "model": _MODEL}
    out = detect_objects(img)
    if out.get("ok"):
        out["frame_id"] = body.get("frame_id")
        out["ts_ms"] = int(body.get("ts_ms") or int(time.time() * 1000))
        out["age_ms"] = max(0, int(time.time() * 1000) - int(out["ts_ms"]))
        out["server_ms"] = round((time.time() - t_recv) * 1000.0, 1)
        out["view"] = body.get("view")
        out["source"] = body.get("source") or "scene_frame"
    return out


if __name__ == "__main__":
    import json
    import sys
    p = sys.argv[1] if len(sys.argv) > 1 else ""
    im = cv2.imread(p) if p else None
    print(json.dumps(detect_objects(im), ensure_ascii=False, indent=1))

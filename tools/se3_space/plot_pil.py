"""PIL 手绘证据图 (环境里没有 matplotlib; 不往在役 venv 里装包)."""
import math

import numpy as np
from PIL import Image, ImageDraw

BG = (250, 250, 252)
FG = (40, 40, 48)
GRID = (222, 226, 232)


def _canvas(w, h):
    im = Image.new("RGB", (w, h), BG)
    return im, ImageDraw.Draw(im)


def _axes(d, box, xlim, ylim, xlab, ylab, title, logy=False, logx=False):
    x0, y0, x1, y1 = box
    d.rectangle(box, outline=FG)

    def fx(v):
        v = math.log10(max(v, 1e-9)) if logx else v
        a, b = (math.log10(max(xlim[0], 1e-9)), math.log10(max(xlim[1], 1e-9))) if logx else xlim
        return x0 + (v - a) / (b - a) * (x1 - x0)

    def fy(v):
        v = math.log10(max(v, 1e-9)) if logy else v
        a, b = (math.log10(max(ylim[0], 1e-9)), math.log10(max(ylim[1], 1e-9))) if logy else ylim
        return y1 - (v - a) / (b - a) * (y1 - y0)

    # 网格 + 刻度数字
    for i in range(1, 5):
        gx = x0 + (x1 - x0) * i / 5
        gy = y0 + (y1 - y0) * i / 5
        d.line([(gx, y0), (gx, y1)], fill=GRID)
        d.line([(x0, gy), (x1, gy)], fill=GRID)
    for i in range(6):
        t = i / 5
        xv = (math.log10(xlim[0]) + (math.log10(xlim[1]) - math.log10(xlim[0])) * t) if logx else (xlim[0] + (xlim[1] - xlim[0]) * t)
        yv = (math.log10(ylim[0]) + (math.log10(ylim[1]) - math.log10(ylim[0])) * t) if logy else (ylim[0] + (ylim[1] - ylim[0]) * t)
        xvv = 10 ** xv if logx else xv
        yvv = 10 ** yv if logy else yv
        lab_x = (f"{xvv:.0f}" if xvv >= 1 else f"{xvv:.2f}")
        lab_y = (f"{yvv:.0f}" if yvv >= 1 else f"{yvv:.2f}")
        d.text((x0 + (x1 - x0) * t - 8, y1 + 6), lab_x, fill=FG)
        d.text((x0 - 46, y0 + (y1 - y0) * (1 - t) - 5), lab_y, fill=FG)
    d.text((x0 + (x1 - x0) / 2 - 40, y1 + 26), xlab, fill=FG)
    d.text((x0, y0 - 22), title, fill=FG)
    d.text((x0 - 46, y0 - 8), ylab, fill=FG)
    return fx, fy


def path_figure(P_mm, segs, out, size=(900, 700)):
    im, d = _canvas(*size)
    box = (70, 50, size[0] - 40, size[1] - 70)
    lo, hi = P_mm.min(0), P_mm.max(0)
    pad = (hi - lo).max() * 0.05 + 1
    xlim = (lo[0] - pad, hi[0] + pad)
    ylim = (lo[1] - pad, hi[1] + pad)
    fx, fy = _axes(d, box, xlim, ylim, "X (mm)", "Y (mm)", "TCP path by segment")
    for name, i0, i1, col in segs:
        pts = [(fx(P_mm[i, 0]), fy(P_mm[i, 1])) for i in range(i0, min(i1, len(P_mm)))]
        if len(pts) > 1:
            d.line(pts, fill=col, width=3)
        if pts:
            d.text((pts[len(pts) // 2][0] + 4, pts[len(pts) // 2][1] - 14), name, fill=col)
    sx, sy = fx(P_mm[0, 0]), fy(P_mm[0, 1])
    d.ellipse([sx - 5, sy - 5, sx + 5, sy + 5], fill=(0, 0, 0))
    d.text((sx + 8, sy + 4), "start", fill=(0, 0, 0))
    im.save(out)


def rollout_figure(series, out, size=(900, 560)):
    """series: {label: (xs, ys, color)}"""
    im, d = _canvas(*size)
    box = (80, 50, size[0] - 40, size[1] - 70)
    allx = max(x for _, (xs, ys, _) in series.items() for x in xs)
    ally = max(y for _, (xs, ys, _) in series.items() for y in ys if y == y)
    fx, fy = _axes(d, box, (1, max(allx, 2)), (1, ally * 2), "rollout steps", "error mm",
                   "closed-loop rollout error (log-log)", logy=True, logx=True)
    for lab, (xs, ys, col) in series.items():
        pts = [(fx(x), fy(y)) for x, y in zip(xs, ys) if y == y]
        if len(pts) > 1:
            d.line(pts, fill=col, width=3)
        for (x, y), p in zip([(x, y) for x, y in zip(xs, ys) if y == y], pts):
            d.ellipse([p[0] - 3, p[1] - 3, p[0] + 3, p[1] + 3], fill=col)
        if pts:
            # 标签沿末端点错开, 避免三条线末端重合时糊在一起
            off = {"SE(3) net": (-92, -18), "hold": (-46, 8), "const-vel": (-92, 26)}.get(lab, (-70, -16))
            d.text((pts[-1][0] + off[0], pts[-1][1] + off[1]), lab, fill=col)
    im.save(out)


def bars_figure(names, vals, colors, out, size=(760, 520)):
    im, d = _canvas(*size)
    box = (80, 50, size[0] - 40, size[1] - 70)
    mx = max(vals) * 1.2
    fx, fy = _axes(d, box, (0, len(vals)), (0, mx), "", "mm", "1-step position error (moving)")
    w = (box[2] - box[0]) / len(vals) * 0.55
    for i, (n, v, c) in enumerate(zip(names, vals, colors)):
        cx = box[0] + (box[2] - box[0]) * (i + 0.5) / len(vals)
        y = fy(v)
        d.rectangle([cx - w / 2, y, cx + w / 2, box[3]], fill=c)
        d.text((cx - 14, y - 18), f"{v:.1f}", fill=FG)
        d.text((cx - 22, box[3] + 8), n, fill=FG)
    im.save(out)

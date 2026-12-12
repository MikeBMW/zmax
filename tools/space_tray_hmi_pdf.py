"""Z100FD 摆盘工位 HMI — 帮助文档配图 + PDF 生成器

产出 (默认目录 zmax_data/space_hmi/):
  fig/ov.png · fig/ctl.png · fig/flw.png · fig/cfg.png   四个界面的实拍图 (1560x880)
  help.pdf                                              帮助文档 A4 PDF (带图)

做法: 用 chromium headless 打开 HMI 页的 ?figure=1 / ?print=1 模式, 截图 / 打印为 PDF。
页面源 (tools/space_tray_hmi_page.py) 或场景页更新后自动重生成。
"""
from __future__ import annotations

import os
import subprocess
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(os.environ.get("ZMAX_DATA", os.path.expanduser("~/zmax_data")), "space_hmi")
FIG = os.path.join(DATA, "fig")
PDF = os.path.join(DATA, "help.pdf")
BASE = "http://127.0.0.1:8888"
SRC = [os.path.join(REPO, "tools", "space_tray_hmi_page.py"),
       os.path.join(REPO, "tools", "space_tray_scene_page.py")]

CHROME = "/snap/bin/chromium"
FIGS = {  # name: (query, width, height)
    "ov":  ("figure=1&pane=ov&demo=150", 1560, 880),
    "ctl": ("figure=1&pane=ctl", 1560, 880),
    "flw": ("figure=1&pane=flw&demo=150", 1560, 880),
    "cfg": ("figure=1&pane=cfg", 1560, 880),
}


def _src_mtime() -> float:
    return max([os.path.getmtime(p) for p in SRC if os.path.exists(p)] or [0])


def _run(args: list[str], timeout: int = 180) -> tuple[int, str]:
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _trim(path: str, pad: int = 10) -> tuple[int, int]:
    """裁掉底部/右侧与背景同色的空白 (面板类配图), 返回新尺寸。"""
    from PIL import Image, ImageChops
    im = Image.open(path).convert("RGB")
    w, h = im.size
    bg = im.getpixel((w - 4, h - 4))
    # 从下往上找第一行"不像背景"的
    px = im.load()
    def row_is_bg(y):
        step = max(1, w // 120)
        return all(_close(px[x, y], bg) for x in range(0, w, step))
    y2 = h
    while y2 > 40 and row_is_bg(y2 - 1):
        y2 -= 1
    def col_is_bg(x):
        step = max(1, h // 120)
        return all(_close(px[x, y], bg) for y in range(0, min(y2, h), step))
    x2 = w
    while x2 > 40 and col_is_bg(x2 - 1):
        x2 -= 1
    if y2 < h or x2 < w:
        im.crop((0, 0, min(w, x2 + pad), min(h, y2 + pad))).save(path)
    return Image.open(path).size


def _close(a, b, tol: int = 6) -> bool:
    return all(abs(int(x) - int(y)) <= tol for x, y in zip(a, b))


def _chrome_common() -> list[str]:
    return [CHROME, "--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
            "--hide-scrollbars", "--force-device-scale-factor=1",
            "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
            "--disable-features=Translate,MediaRouter", "--no-first-run",
            "--user-data-dir=" + os.path.join(DATA, "profile")]


def ensure_figures(force: bool = False) -> dict:
    os.makedirs(FIG, exist_ok=True)
    out = {}
    mt = _src_mtime()
    for name, (q, w, hgt) in FIGS.items():
        dst = os.path.join(FIG, name + ".png")
        fresh = (not force) and os.path.exists(dst) and os.path.getmtime(dst) >= mt and os.path.getsize(dst) > 20000
        if fresh:
            out[name] = {"path": dst, "cached": True, "bytes": os.path.getsize(dst)}
            continue
        url = f"{BASE}/space/tray/hmi?v=fig&{q}"
        rc, log = _run(_chrome_common() + [f"--window-size={w},{hgt}",
                                           "--run-all-compositor-stages-before-draw",
                                           "--virtual-time-budget=25000",
                                           f"--screenshot={dst}", url])
        ok = os.path.exists(dst) and os.path.getsize(dst) > 20000
        if ok and name != "ov":
            _trim(dst)
        out[name] = {"path": dst, "cached": False, "bytes": os.path.getsize(dst) if ok else 0,
                     "rc": rc, "ok": ok, "tail": log[-300:] if not ok else ""}
    return out


def ensure_pdf(force: bool = False) -> dict:
    os.makedirs(DATA, exist_ok=True)
    mt = _src_mtime()
    if (not force) and os.path.exists(PDF) and os.path.getmtime(PDF) >= mt and os.path.getsize(PDF) > 20000:
        return {"path": PDF, "cached": True, "bytes": os.path.getsize(PDF)}
    url = f"{BASE}/space/tray/hmi?v=pdf&print=1"
    rc, log = _run(_chrome_common() + ["--run-all-compositor-stages-before-draw",
                                       "--virtual-time-budget=12000",
                                       "--no-pdf-header-footer",
                                       f"--print-to-pdf={PDF}", url])
    ok = os.path.exists(PDF) and os.path.getsize(PDF) > 20000
    return {"path": PDF, "cached": False, "bytes": os.path.getsize(PDF) if ok else 0,
            "rc": rc, "ok": ok, "tail": log[-400:] if not ok else ""}


def build(force: bool = False) -> dict:
    t0 = time.time()
    figs = ensure_figures(force)
    pdf = ensure_pdf(force)
    return {"figs": figs, "pdf": pdf, "secs": round(time.time() - t0, 1)}


if __name__ == "__main__":
    import json
    import sys
    print(json.dumps(build(force="--force" in sys.argv), ensure_ascii=False, indent=1))

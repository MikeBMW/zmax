#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space_cy_page.py — /space/cy : 六维卡拉比-丘流形切面 (鼠标拖拽旋转)

口径与 8810 的 cy_slice_server 完全同源: 页面模板 PAGE、网格 mesh_payload()、现场值 live_payload()
都从 tools/cy_slice_server.py 取, 这里只把页面内部的资源路径改到 /space/cy/*,
所以 http://<host>:8888/space/cy 与 http://<host>:8810/ 看到的是同一张曲面 (x⁵+y⁵=1, 亏格 g=6)。

几何真源: src/lerobot/manifold/core/calabi_yau.py (逐点残差 ~1e-15, 孔洞数由 Riemann–Hurwitz 推出)。
"""
from __future__ import annotations

import json
import os
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(REPO, "src"), os.path.join(REPO, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import cy_slice_server as _CY                                          # noqa: E402

THREE_JS = os.path.join(REPO, "tools/three.module.js")

# 页面内部资源路径 8810 → /space/cy/*
_SUBS = [
    ("import * as THREE from '/three.module.js'",
     "import * as THREE from '/space/cy/three.module.js'"),
    ("fetch('/slice.json')", "fetch('/space/cy/slice.json')"),
    ('href="/slice.json"', 'href="/space/cy/slice.json"'),
    ('href="/slice.obj"', 'href="/space/cy/slice.obj"'),
    (">/slice.json</a>", ">/space/cy/slice.json</a>"),
    (">/slice.obj</a>", ">/space/cy/slice.obj</a>"),
    ("fetch('/health')", "fetch('/space/cy/health')"),
    ("fetch('/services.json')", "fetch('/space/cy/services.json')"),
    ("fetch('/live.json')", "fetch('/space/cy/live.json')"),
    # 完整推导还在 /space/cy.json 里; 屏上用短式, 保证单行不截断
    ("document.getElementById('deriv').textContent=M.meta.genus_derivation;",
     "document.getElementById('deriv').textContent='2g−2 = 5(−2)+5·4 = 10 ⇒ g = 6';"),
    # 页脚写的是 8810 那台的口径, 在 8888 上必须写对, 否则老倪会以为进错了服务
    (" · 8810 六维CY切面 · up ", " · /space/cy 切面 · up "),
    # 推导公式独占一行 (塞在键值行里会被挤成三行, 工位屏上读不出来); 用短式保证单行
    ('<div class="kv"><i>推导</i><b class="mono" id="deriv" style="font-size:11px">—</b></div>',
     '<div style="font-size:11px;color:#78849a;margin-top:5px;white-space:nowrap">Riemann–Hurwitz:&nbsp;&nbsp;'
     '<span class="mono" id="deriv" style="color:#e6ebf3">—</span></div>'),
]

_BACK = ('<div class="sub">',
         '<div class="sub"><a href="/space/" style="color:#7bdcb5;text-decoration:none">'
         '← space 清单</a> · ')


def page_html() -> str:
    """交互页 (模板漂了就明说, 不静默返回一张坏页)"""
    h = _CY.PAGE
    for a, b in _SUBS:
        if a not in h:
            raise RuntimeError("cy 页面模板漂了, 找不到待替换串: %s" % a)
        h = h.replace(a, b)
    if _BACK[0] not in h:
        raise RuntimeError("cy 页面模板漂了, 找不到 header .sub")
    return h.replace(_BACK[0], _BACK[1], 1)


def port_now() -> int:
    return int(os.environ.get("SPACE_TRAY_PORT") or os.environ.get("ZMAX_SPACE_PORT") or 8888)


def meta_payload() -> dict:
    """清单页 JSON 接口 (/space/cy.json): 几何元数据 + 自证量"""
    m = _CY.mesh_payload()
    return {
        "ok": True, "key": "cy", "name": "卡拉比-丘流形切面",
        "page": "/space/cy", "json": "/space/cy.json",
        "curve": m["meta"]["curve"], "ambient": m["meta"]["ambient"],
        "genus": m["meta"]["genus"], "sheets": m["meta"]["sheets"],
        "branch_points": m["meta"]["branch_points"],
        "verts": len(m["v"]), "tris": len(m["f"]),
        "resid_max": m["meta"]["resid_max"],
        "genus_derivation": m["meta"]["genus_derivation"],
        "interactive": "拖拽旋转 / 滚轮缩放 / W 线框 / R 复位",
        "ts": time.time(),
    }


def health_payload() -> dict:
    m = meta_payload()
    v = _CY.version_now()
    return {"ok": True, "service": "zmax-space-cy", "port": port_now(),
            "version": v.get("version"), "tag": v.get("tag"),
            "genus": m["genus"], "verts": m["verts"], "tris": m["tris"],
            "resid_max": m["resid_max"], "uptime_s": round(time.time() - _CY.START_TS, 1),
            "ts": time.time()}


def three_js_bytes() -> bytes:
    with open(THREE_JS, "rb") as fh:
        return fh.read()


# ---- 薄包装: 给 space_server 的路由用, 语义与 8810 一致 ----
def mesh_payload() -> dict:
    return _CY.mesh_payload()


def obj_payload() -> str:
    return _CY.obj_payload()


def live_payload() -> dict:
    return _CY.live_payload()


def services_payload() -> dict:
    """把 8810 那条换成 8888 本页 (在 8888 上看到 8810 是 ○ 会误以为服务挂了)"""
    d = _CY.services_payload()
    items = [it for it in (d.get("items") or []) if str(it.get("port")) != "8810"]
    items.insert(0, {"port": str(port_now()), "name": "space 清单 / 切面 (本页)",
                     "up": True, "path": "/space/"})
    return {"ts": d.get("ts"), "items": items}


if __name__ == "__main__":
    # 自检: 页面渲染 + 几何 + 路径全部可解析
    html = page_html()
    assert "/space/cy/slice.json" in html and "/space/cy/three.module.js" in html
    assert "'/slice.json'" not in html, "还有未替换的 8810 相对路径"
    mp = meta_payload()
    print(json.dumps({k: mp[k] for k in ("genus", "verts", "tris", "resid_max")},
                     ensure_ascii=False))
    print("html %d B · three.module.js %d B" % (len(html), len(three_js_bytes())))

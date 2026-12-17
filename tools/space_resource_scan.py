#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space 资源巡检: 定期扫描 8888 的服务 / 模型 / 三视图页面, 生成清单报告。

扫描项:
  - /space/ 三视图清单 ITEMS 里每一页 HTTP 状态
  - 关键服务端点: /space/plan/*, /space/model/*, /space/manifold, /space/tray/scene*, /space/list.json
  - 本地模型文件 models/* 与 yolo/intact 在线状态
  - systemd 中 zmax-* 服务状态
  - tools/space_*_page.py 三视图页面模块发现
输出:
  zmax_data/resources/space_resource_inventory.json / .md
用法: /usr/bin/python3 tools/space_resource_scan.py
"""
import glob
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
OUT_DIR = os.path.join(ROOT, "zmax_data", "resources")
BASE = os.environ.get("SPACE_BASE", "http://127.0.0.1:8888")
sys.path.insert(0, TOOLS)


def get(url, timeout=4.0):
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"Cache-Control": "no-store"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            return {"ok": True, "status": r.status, "bytes": len(data), "ms": round((time.time() - t0) * 1000, 1),
                    "body": data[:2000000]}
    except Exception as e:                                     # noqa: BLE001
        return {"ok": False, "status": getattr(e, "code", 0), "bytes": 0,
                "ms": round((time.time() - t0) * 1000, 1), "err": str(e), "body": b""}


def check_json(url, need_key=None, timeout=6.0):
    r = get(url, timeout)
    info = {"url": url, "http": r["status"], "ms": r["ms"], "ok": False}
    if r["ok"] and r["body"]:
        try:
            j = json.loads(r["body"].decode("utf-8"))
            info["json_ok"] = isinstance(j, dict) and bool(j.get("ok", True))
            if need_key:
                info["has_key"] = need_key in j
                info["ok"] = bool(info["json_ok"] and info["has_key"])
            else:
                info["ok"] = bool(info["json_ok"])
            info["summary"] = {k: j.get(k) for k in ("ok", "service", "n_mod", "n", "loaded", "model", "rows")
                               if k in j}
        except Exception as e:                                 # noqa: BLE001
            info["err"] = "json: %s" % e
    else:
        info["err"] = r.get("err") or "empty"
    return info


def main():
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    issues = []

    # 1) index + all three-view pages
    import space_index_page as _IX
    items = list(_IX.ITEMS)
    pages = []
    for key, nm, _dim, _struct, _created in items:
        url = BASE + "/space/" + key
        r = get(url, 5.0)
        ok = r["ok"] and r["status"] == 200
        pages.append({"key": key, "name": nm, "url": url, "status": r["status"],
                      "bytes": r["bytes"], "ms": r["ms"], "ok": ok})
        if not ok:
            issues.append("页面 %s 不可达: %s" % (key, r.get("err") or r["status"]))

    # 2) service endpoints
    endpoints = [
        ("plan_page", "/space/plan", None),
        ("plan_health", "/space/plan/health", "ok"),
        ("plan_task_plan", "/space/plan/task_plan?occ=R:0,L:0&n=1,1&src=", "ok"),
        ("plan_task_ik", "/space/plan/task_ik?occ=R:0,L:0&n=1,1&src=", "ok"),
        ("plan_alias_json", "/space/plan.json", "ok"),
        ("plan_precision", "/space/plan/precision?simulate=1", "ok"),
        ("yolo_page", "/space/model/yolo", None),
        ("yolo_status", "/space/model/api/yolo/status", "ok"),
        ("yolo_alias_json", "/space/model/yolo.json", "ok"),
        ("model_index", "/space/model", None),
        ("model_api_index", "/space/model/api/index.json", "ok"),
        ("intact_status", "/space/model/api/intact/status", "ok"),
        ("manifold_page", "/space/manifold", None),
        ("scene_page", "/space/tray/scene", None),
        ("scene_scene_json", "/space/tray/scene/scene.json", "ok"),
        ("scene_anim_state", "/space/tray/scene/anim_state.json", None),
        ("hmi_page", "/space/tray/hmi", None),
        ("list_json", "/space/list.json", "ok"),
    ]
    svc = []
    for name, path, need in endpoints:
        url = BASE + path
        if path == "/space/plan/task_ik?occ=R:0,L:0&n=1,1&src=":
            # IK 解算较慢, 单独给 15s
            r = get(url, 15.0)
            ok = r["ok"] and r["status"] == 200
            info = {"name": name, "url": url, "http": r["status"], "ok": ok, "ms": r["ms"]}
            if r["ok"]:
                try:
                    j = json.loads(r["body"].decode("utf-8"))
                    info["json_ok"] = bool(j.get("ok"))
                    info["ok"] = bool(ok and j.get("ok"))
                except Exception:                              # noqa: BLE001
                    info["ok"] = False
            if not info["ok"]:
                issues.append("接口 %s 失败" % name)
            svc.append(info)
            continue
        if need or path.endswith(".json") or path.endswith("/health") or "status" in path:
            info = check_json(url, need)
            info["name"] = name
        else:
            r = get(url, 4.0)
            info = {"name": name, "url": url, "http": r["status"], "ok": bool(r["ok"] and r["status"] == 200),
                    "bytes": r["bytes"], "ms": r["ms"], "body": r["body"][:120].decode("utf-8", "ignore")}
        if not info.get("ok"):
            issues.append("接口 %s 失败: %s" % (name, info.get("err") or info.get("http")))
        svc.append(info)

    # 3) local models
    models = []
    for f in sorted(glob.glob(os.path.join(ROOT, "models", "*"))):
        if os.path.isfile(f):
            st = os.stat(f)
            models.append({"file": os.path.relpath(f, ROOT), "bytes": st.st_size,
                           "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime))})
    if not models:
        issues.append("models/ 目录无模型文件")

    # 4) page modules discovered
    mods = sorted(os.path.basename(f) for f in glob.glob(os.path.join(TOOLS, "space_*_page.py")))
    # indexed keys → expected module name (best-effort, only informational)
    indexed = {k.replace("/", "_") for k, *_ in items}

    # 5) systemd zmax-* units
    units = []
    try:
        r = subprocess.run(["systemctl", "list-units", "zmax-*", "--type=service", "--all",
                            "--no-legend", "--no-pager"], capture_output=True, text=True, timeout=8)
        for ln in (r.stdout or "").splitlines():
            parts = ln.split()
            if len(parts) >= 4 and parts[0].startswith("zmax-"):
                units.append({"unit": parts[0], "load": parts[1], "active": parts[2], "sub": parts[3]})
        for u in units:
            if u["unit"] in ("zmax-space-8888.service", "zmax-yolo-model.service") and u["active"] != "active":
                issues.append("关键服务 %s 状态 %s" % (u["unit"], u["active"]))
    except Exception as e:                                     # noqa: BLE001
        issues.append("systemctl: %s" % e)

    report = {
        "ok": len(issues) == 0,
        "checked_at": now,
        "base": BASE,
        "issues": issues,
        "counts": {"index_items": len(items), "pages_ok": sum(1 for p in pages if p["ok"]),
                   "endpoints_ok": sum(1 for s in svc if s.get("ok")), "endpoints": len(svc),
                   "models": len(models), "page_modules": len(mods),
                   "systemd_units": len(units)},
        "pages": pages,
        "endpoints": svc,
        "models": models,
        "page_modules": mods,
        "indexed_modules_guess": sorted(indexed),
        "systemd_units": units,
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    jp = os.path.join(OUT_DIR, "space_resource_inventory.json")
    mp = os.path.join(OUT_DIR, "space_resource_inventory.md")
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    lines = ["# space 资源巡检报告", "", "- 时间: %s" % now, "- 总状态: %s" % ("OK" if report["ok"] else "有告警"),
             "- 统计: %s" % json.dumps(report["counts"], ensure_ascii=False), ""]
    if issues:
        lines += ["## 告警"] + ["- " + x for x in issues] + [""]
    lines += ["## 服务接口", "", "| 名称 | 状态 | HTTP | 耗时ms | 地址 |", "|---|---|---|---|---|"]
    for s in svc:
        lines.append("| %s | %s | %s | %s | %s |" % (s.get("name"), "OK" if s.get("ok") else "FAIL",
                                                    s.get("http"), s.get("ms"), s.get("url")))
    lines += ["", "## 三视图/页面清单 (%d)" % len(pages), "", "| # | key | 名称 | 状态 | HTTP |", "|---|---|---|---|---|"]
    for i, p in enumerate(pages, 1):
        lines.append("| %02d | %s | %s | %s | %s |" % (i, p["key"], p["name"], "OK" if p["ok"] else "FAIL", p["status"]))
    lines += ["", "## 模型文件 (%d)" % len(models), "", "| 文件 | 大小 | 修改时间 |", "|---|---|---|"]
    for m in models:
        lines.append("| %s | %.2f MB | %s |" % (m["file"], m["bytes"] / 1048576.0, m["mtime"]))
    lines += ["", "## systemd zmax-* 服务", ""]
    for u in units:
        lines.append("- %s: %s (%s)" % (u["unit"], u["active"], u["sub"]))
    lines += ["", "## 页面模块 space_*_page.py (%d)" % len(mods), ""] + ["- " + x for x in mods]
    with open(mp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(json.dumps({"ok": report["ok"], "checked_at": now, "counts": report["counts"],
                      "issues": issues[:20], "json": jp, "md": mp}, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

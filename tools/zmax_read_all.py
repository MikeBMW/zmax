#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""zmax_read_all.py — 一条命令读全服务端: 服务清单 / space 页 / 升级包清单 / 校验值

纯标准库, Linux / Windows 的 python 都能直接跑 (不需要装任何包)。

用法:
    python zmax_read_all.py                                  # 默认读 8888 上的服务端
    python zmax_read_all.py http://10.163.149.123:8888       # 指定 550C
    python zmax_read_all.py http://10.163.146.76:8888 --save # 另存 catalog.json / space.json / manifest.json
    python zmax_read_all.py <base> --health                  # 顺带探活每个服务端口 (3s 超时)

输出三段人读文本 + 一份机器目录; 退出码: 0 = 全读到, 1 = 有端点失败。
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import urllib.request

TIMEOUT = 6


def get(url: str):
    with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def probe(host: str, port: int, timeout: float = 3.0) -> bool:
    if not port:
        return False
    s = socket.socket()
    s.settimeout(timeout)
    try:
        return s.connect_ex((host, port)) == 0
    except OSError:
        return False
    finally:
        s.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base", nargs="?", default="http://127.0.0.1:8888")
    ap.add_argument("--save", action="store_true", help="把三份 json 存到当前目录")
    ap.add_argument("--health", action="store_true", help="逐个探活服务端口")
    a = ap.parse_args()
    base = a.base.rstrip("/")
    bad = 0

    try:
        cat = get(base + "/agent/catalog.json")
    except Exception as e:                                      # noqa: BLE001
        print("目录读不到: %s/agent/catalog.json -> %s" % (base, e))
        print("提示: 老服务端没有这条路由时, 改读 %s/update/manifest.json" % base)
        return 1

    print("服务端  : %s" % (cat.get("base") or base))
    print("版本    : v%s  (tag %s, 提交 %s, 生成 %s @ %s)"
          % (cat.get("version"), cat.get("tag"), cat.get("commit_short"),
             cat.get("generated_at"), cat.get("source_host")))
    counts = cat.get("counts") or {}
    print("规模    : 服务 %s 个 · space 页 %s 个 · 升级包 %s 个"
          % (counts.get("services"), counts.get("space"), counts.get("payloads")))
    if cat.get("notes"):
        print("本轮增量:")
        for n in cat["notes"]:
            print("  - " + n)

    print("\n服务 (id / 端口 / 直连 / 健康路径 / 名称):")
    for s in cat.get("services") or []:
        print("  %-14s %6s  %-28s %-18s %s"
              % (s.get("id"), s.get("port"), s.get("url") or "-",
                 s.get("health") or "-", s.get("name")))
    for s in cat.get("local_services") or []:
        print("  %-14s %6s  %-28s %-18s %s (本机服务端)"
              % (s.get("id"), s.get("port"), base, " ".join(s.get("paths") or []), s.get("name")))

    print("\nspace 三视图 %d 项 (key / 名称 / 关键尺寸 / 建立时间):" % len(cat.get("space") or []))
    for s in cat.get("space") or []:
        print("  %-9s %-16s %-34s %s"
              % (s.get("key"), s.get("name"), s.get("size"), s.get("created")))

    print("\n升级包:")
    for p in cat.get("payloads") or []:
        print("  %-14s %8.1f MB  %4s 个  sha256=%s…  %s"
              % (p.get("file"), (p.get("bytes") or 0) / 1048576.0, p.get("n"),
                 (p.get("sha256") or "")[:16], p.get("url")))
    print("  校验: %s (sha256sum -c)" % (cat.get("endpoints") or {}).get("sums"))

    if a.health:
        print("\n探活 (3s):")
        host = base.split("//")[-1].split("/")[0].split(":")[0]
        for s in cat.get("services") or []:
            port = s.get("port") or 0
            if not port:
                print("  %-14s 跳过(无端口: %s)" % (s.get("id"), s.get("name")))
                continue
            ip = (s.get("host_ip") or host)
            ok = probe(ip, port)
            print("  %-14s %s  %s:%s" % (s.get("id"), "✅" if ok else "—", ip, port))
            if s.get("listening_here") is False and ip == host:
                bad += 0        # 注册表标在别的宿主上, 不算失败

    if a.save:
        out = {
            "catalog.json": cat,
            "space.json": {"n": len(cat.get("space") or []), "items": cat.get("space") or []},
            "manifest.json": get(base + "/update/manifest.json"),
        }
        for fn, obj in out.items():
            with open(fn, "w", encoding="utf-8") as fh:
                json.dump(obj, fh, ensure_ascii=False, indent=2)
            print("已保存 %s (%d B)" % (os.path.abspath(fn), os.path.getsize(fn)))

    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""zmax_sync_client.py — 从 550C 版本中转同步到最新版 (纯标准库, 无 PyQt, 跨平台)

为什么不是 git: 550C 上那几份 Z-MAX 目录**都不是 git 仓**(rsync 拷过去的), Mac 上也不一定干净,
所以中转用「版本号 + tar.gz 源码包 + sha256」这条最笨也最稳的路。

用法:
  python tools/zmax_sync_client.py --check          # 只看: 本地 vs 中转版本
  python tools/zmax_sync_client.py --apply          # 拉最新包 → 验 sha256 → 解包 → 覆盖(先备份)
  python tools/zmax_sync_client.py --apply --hub http://10.163.149.123:8081/zmax_sync

行为约定 (安全第一):
  · 只覆盖**代码/文档/配置模板**, 永不触碰: .git/ data/ zmax_data/ config(软链) models/ reports/ logs/ venvs/ *.db *.sav
  · 每个被覆盖的文件先存进 _synced_bak_<时间戳>/ (相对路径保留) ⇒ 一条 cp 就能回滚
  · 版本号不倒退: 中转版本 <= 本地版本 ⇒ 什么都不做
  · 结尾打印一行 JSON: {"ok":true,"from":"5.50.786","to":"5.50.787","written":N,"backup":"..."}
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request

DEFAULT_HUB = os.environ.get("ZMAX_SYNC_HUB") or "http://10.163.149.123:8081/zmax_sync"

# 这些顶层路径一律不动 (数据/运行时/环境)
SKIP_TOP = {
    ".git", "data", "zmax_data", "config", "models", "reports", "logs", "venvs", "venv",
    "_internal", "dist", "dist_nounpack", "_sync_bak", "node_modules", "external",
    "outputs", "runs", "out", "l4_ab", "replay", "scratch", ".venv", ".venv-aoi310",
}
SKIP_SUFFIX = (".db", ".sav", ".log", ".pyc", ".so", ".pyd", ".dll", ".dylib", ".pt", ".pth",
               ".onnx", ".enc", ".safetensors", ".bin", ".npy", ".npz", ".mp4", ".avi")


def ver_tuple(v: str):
    t = str(v or "").lstrip("vV").strip()
    return tuple(int(x) if x.isdigit() else 0 for x in t.split(".")) if t else (0,)


def local_version(root: str) -> str:
    """本地版本: 先 update_checker.CURRENT_VERSION, 退而读 VERSION.md 第一行 vX.Y.Z。"""
    p = os.path.join(root, "tools", "gui", "update_checker.py")
    try:
        with open(p, encoding="utf-8", errors="ignore") as f:
            for line in f:
                if "CURRENT_VERSION" in line and "=" in line:
                    return line.split("=", 1)[1].strip().strip('"\' ')
    except OSError:
        pass
    try:
        with open(os.path.join(root, "VERSION.md"), encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if line.startswith("|") and "v5." in line:
                    for tok in line.replace("|", " ").split():
                        if tok.startswith("v5."):
                            return tok
    except OSError:
        pass
    return "0.0.0"


def http_get(url: str, timeout: float = 20.0) -> bytes:
    req = urllib.request.Request(url, headers={"Cache-Control": "no-store",
                                               "User-Agent": "zmax-sync/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_manifest(hub: str) -> dict:
    raw = http_get(hub.rstrip("/") + "/version.json", timeout=10)
    return json.loads(raw.decode("utf-8", "ignore"))


def safe_extract(tar_path: str, dst: str) -> int:
    n = 0
    with tarfile.open(tar_path, "r:gz") as tf:
        for m in tf.getmembers():
            # 防目录穿越
            if m.name.startswith("/") or ".." in m.name.split("/"):
                continue
            if not (m.isfile() or m.isdir()):
                continue
            tf.extract(m, dst)
            if m.isfile():
                n += 1
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hub", default=DEFAULT_HUB)
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--force", action="store_true", help="同版本也重铺一遍")
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    out = {"ok": False, "from": local_version(root), "to": None, "written": 0,
           "backup": "", "hub": a.hub, "msg": ""}

    try:
        man = fetch_manifest(a.hub)
    except Exception as e:                                    # noqa: BLE001
        out["msg"] = "中转不可达: %s" % str(e)[:120]
        print(json.dumps(out, ensure_ascii=False))
        return 2

    remote = man.get("version") or ""
    out["to"] = remote
    out["manifest"] = {k: man.get(k) for k in ("version", "tarball", "sha256", "size", "updated")}

    if not remote:
        out["msg"] = "中转 version.json 里没有 version 字段"
        print(json.dumps(out, ensure_ascii=False))
        return 2

    need = ver_tuple(remote) > ver_tuple(out["from"]) or (a.force and ver_tuple(remote) >= ver_tuple(out["from"]))
    if not need:
        out.update(ok=True, msg="已是最新 (%s)" % out["from"])
        print(json.dumps(out, ensure_ascii=False))
        return 0

    if a.check and not a.apply:
        out.update(ok=True, msg="有新版 %s (本地 %s), 加 --apply 才真同步" % (remote, out["from"]))
        print(json.dumps(out, ensure_ascii=False))
        return 0

    tarball = man.get("tarball") or ("zmax-%s.tar.gz" % remote.lstrip("v"))
    url = a.hub.rstrip("/") + "/" + tarball.lstrip("/")
    tmpdir = tempfile.mkdtemp(prefix="zmax_sync_")
    tgz = os.path.join(tmpdir, "src.tar.gz")
    try:
        t0 = time.time()
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "zmax-sync/1.0"}),
                                    timeout=120) as r, open(tgz, "wb") as f:
            shutil.copyfileobj(r, f)
        size = os.path.getsize(tgz)
        h = hashlib.sha256()
        with open(tgz, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        got = h.hexdigest()
        want = (man.get("sha256") or "").lower()
        if want and got != want:
            out["msg"] = "sha256 不符 (期望 %s… 实得 %s…), 已中止" % (want[:12], got[:12])
            print(json.dumps(out, ensure_ascii=False))
            return 3
        out["sha256"] = got
        out["download_s"] = round(time.time() - t0, 2)
        out["size"] = size

        src = os.path.join(tmpdir, "src")
        os.makedirs(src, exist_ok=True)
        safe_extract(tgz, src)
        # git archive --prefix=zmax-src/ 会带一层前缀目录 ⇒ 归一(以 tools/ 为锚, 别用"条目数=1"猜)
        def _normalize(d):
            if os.path.isdir(os.path.join(d, "tools")):
                return d
            subs = [x for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))]
            if len(subs) == 1 and os.path.isdir(os.path.join(d, subs[0], "tools")):
                return os.path.join(d, subs[0])
            return d
        src = _normalize(src)
        out["src_root"] = os.path.basename(src) or "."

        stamp = time.strftime("%Y%m%d_%H%M%S")
        backup = os.path.join(root, "_synced_bak_%s" % stamp)
        written = skipped = 0
        for dirpath, dirnames, filenames in os.walk(src):
            rel = os.path.relpath(dirpath, src)
            parts = [] if rel == "." else rel.split(os.sep)
            if parts and parts[0] in SKIP_TOP:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames if d not in SKIP_TOP]
            for fn in filenames:
                if fn.endswith(SKIP_SUFFIX):
                    skipped += 1
                    continue
                s = os.path.join(dirpath, fn)
                relf = os.path.relpath(s, src)
                d = os.path.join(root, relf)
                try:
                    os.makedirs(os.path.dirname(d), exist_ok=True)
                    if os.path.exists(d):
                        b = os.path.join(backup, relf)
                        os.makedirs(os.path.dirname(b), exist_ok=True)
                        shutil.copy2(d, b)
                    shutil.copy2(s, d)
                    written += 1
                except OSError:
                    pass
        now_ver = local_version(root)
        if ver_tuple(now_ver) < ver_tuple(remote):
            out.update(ok=False, written=written, skipped=skipped, backup=backup if written else "",
                       to=remote,
                       msg="❌ 写完自验失败: 本地仍报 %s (期望 %s) —— 多半是解包前缀没归一"
                           % (now_ver, remote))
            print(json.dumps(out, ensure_ascii=False))
            return 5
        out["verified"] = now_ver
        out.update(ok=True, written=written, skipped=skipped, backup=backup if written else "",
                   to=remote,
                   msg="✅ 已同步 %s → %s (写入 %d 个文件, 跳过 %d 个二进制/数据)" % (
                       out["from"], remote, written, skipped))
        print(json.dumps(out, ensure_ascii=False))
        return 0
    except Exception as e:                                    # noqa: BLE001
        out["msg"] = "同步失败: %r" % (e,)
        print(json.dumps(out, ensure_ascii=False))
        return 4
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())

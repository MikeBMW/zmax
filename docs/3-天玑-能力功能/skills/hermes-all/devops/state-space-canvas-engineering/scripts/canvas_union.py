#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""canvas_union.py — 把源画布独有的节点/连线并入目标画布 (只加不删)。

用法: python3 canvas_union.py <target.json> <source.json> [--dry]

规则 (都是踩过的坑, 不要改):
  · 节点按 id 合并; 已存在的保留目标原件 (布局/参以本地为准)
  · 连线按 (f, f_port, t, t_port) 合并 —— 老图大量连线没有 id, 用 id 做键会 KeyError
  · 一个输出口扇出多根线是合法的 ⇒ 只禁止「同源同口同目标」重复边, 不断言 (f,f_port) 唯一
  · 只加不删; 写盘前备份 <target>.bak_merge_<ts>
  · 写盘前全量校验: JSON 可解析 / 节点 id 唯一 / 无悬空连线 / 无重复边
"""
from __future__ import annotations
import json, shutil, sys, time


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def sig(l):
    return (l.get("f"), l.get("f_port"), l.get("t"), l.get("t_port"))


def validate(d, tag):
    ids = [n["id"] for n in d["nodes"]]
    assert len(ids) == len(set(ids)), f"{tag}: 节点 id 重复"
    idset = set(ids)
    lids = [l["id"] for l in d["links"] if l.get("id")]
    assert len(lids) == len(set(lids)), f"{tag}: 连线 id 重复"
    bad = [i for i, l in enumerate(d["links"]) if l.get("f") not in idset or l.get("t") not in idset]
    assert not bad, f"{tag}: 悬空连线 {bad[:5]}"
    seen = {}
    for l in d["links"]:
        seen.setdefault(sig(l), []).append(l.get("id"))
    dup = {k: v for k, v in seen.items() if len(v) > 1}
    assert not dup, f"{tag}: 重复边 {list(dup.items())[:3]}"
    return len(d["nodes"]), len(d["links"])


def merge(target, source):
    t_ids = {n["id"] for n in target["nodes"]}
    added_n, added_l = [], []
    for n in source["nodes"]:
        if n["id"] not in t_ids:
            target["nodes"].append(dict(n))
            t_ids.add(n["id"])
            added_n.append(n["id"])
    t_sig = {sig(l): l for l in target["links"]}
    t_lid = {l["id"] for l in target["links"] if l.get("id")}
    for l in source["links"]:
        s = sig(l)
        if s in t_sig:
            continue
        new = dict(l)
        if new.get("id") and new["id"] in t_lid:
            new["id"] = new["id"] + "_m"
        target["links"].append(new)
        t_sig[s] = new
        if new.get("id"):
            t_lid.add(new["id"])
        added_l.append(new.get("id") or s)
    return added_n, added_l


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    tgt_p, src_p = sys.argv[1], sys.argv[2]
    dry = "--dry" in sys.argv
    tgt, src = load(tgt_p), load(src_p)
    before = validate(tgt, "目标(改前)")
    an, al = merge(tgt, src)
    after = validate(tgt, "目标(合并后)")
    print(f"目标 {tgt_p}")
    print(f"  节点 {before[0]} → {after[0]} (+{len(an)}: {an})")
    print(f"  连线 {before[1]} → {after[1]} (+{len(al)}: {al})")
    if dry:
        print("  --dry 只算不写")
        return
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = f"{tgt_p}.bak_merge_{ts}"
    shutil.copy2(tgt_p, bak)
    with open(tgt_p, "w", encoding="utf-8") as f:
        json.dump(tgt, f, ensure_ascii=False, indent=1)
    print(f"  已写 {tgt_p} · 备份 {bak}")


if __name__ == "__main__":
    main()

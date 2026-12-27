"""状态空间整体工程服务 (/space/state-space)

把 flows/state_space_obs.json 的整个状态空间工程作为 8888 /space 下的一个服务：
- 页面: 可缩放/拖动/搜索画布节点，点节点看详情并挂钩
- 每个画布节点带 hook 字段: state=suspended|enabled, service=/space/...
- 当前所有节点默认 suspended (挂起，不接入主体逻辑)
- 挂钩状态持久化到 zmax_data/state_space_hooks.json，不改核心画布 JSON / 连线
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlparse

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
try:
    import space_memory_bus as MB          # 进程内记忆总线 (同进程 dict 共享, 零序列化)
except Exception:                                                  # noqa: BLE001
    MB = None

ROOT = os.path.dirname(_HERE)
FLOW_PATH = os.path.join(ROOT, "data", "database", "zmax", "sources", "canvas", "state_space_obs.json")
HOOK_PATH = os.path.join(ROOT, "zmax_data", "state_space_hooks.json")
# 节点挂载: 把 /space/structure 的三层结构条目(工艺/功能/服务)映射到画布节点。
# 独立文件, 不改 hook 状态/画布 JSON; 挂载不自动启用 hook。
MOUNT_PATH = os.path.join(ROOT, "zmax_data", "state_space_node_mounts.json")
_CATALOG_CACHE = {"t": 0.0, "data": None}
_CATALOG_TTL = 5.0
# 当前启用节点的真实数据流依赖边 (来源: _run_vision/_run_load/_run_flip 的 MB.put inputs_from
# + INTACT 链 _bus_upstream 真实传参; 页面高亮与 nodes.json active_flow 都以此为准)
ACTIVE_FLOW_EDGES = [
    ("VEH.5.501", "VEH.5.252", "场景帧 → YOLO 视觉引导"),
    ("VEH.5.252", "VEH.5.261", "YOLO 检测/槽位 → 测地线规划"),
    ("VEH.5.252", "VEH.5.267", "YOLO 检测/槽位 → 运动规划 IK"),
    ("VEH.5.261", "VEH.5.435", "规划航点/槽位 → 流形安全通道"),
    ("VEH.5.261", "VEH.5.270", "规划槽位 → 精准放置"),
    ("VEH.5.261", "VEH.5.268", "规划目标位姿 → 翻转朝向判据"),
    ("VEH.5.267", "VEH.5.268", "IK 位姿 → 自动翻转"),
    ("VEH.5.268", "VEH.5.270", "翻转结果 → 精准放置"),
    ("VEH.5.501", "VEH.5.347", "场景帧 → VLM 视觉编码"),
    ("VEH.5.347", "VEH.5.427", "VLM 潜空间 z → 潜空-流形"),
    ("VEH.5.347", "VEH.5.436", "VLM 潜空间 z → 意图解码"),
    ("VEH.5.347", "VEH.5.438", "VLM 潜空间 z → 流形专家预测"),
    ("VEH.5.347", "VEH.5.348", "VLM 潜空间 z → DiT 动作头"),
    ("VEH.5.427", "VEH.5.436", "潜空间 latent → 意图解码"),
    ("VEH.5.427", "VEH.5.437", "潜空间 latent → LoRA 条件"),
    ("VEH.5.427", "VEH.5.435", "潜空间 latent → 流形引擎"),
    ("VEH.5.427", "VEH.5.348", "潜空间 latent → DiT 动作头"),
    ("VEH.5.437", "VEH.5.438", "LoRA 条件 u_lora → 流形专家预测"),
    ("VEH.5.437", "VEH.5.348", "LoRA 条件 u_lora → DiT 动作头"),
    ("VEH.5.438", "VEH.5.348", "流形专家预测 → DiT 动作头"),
    ("VEH.5.435", "VEH.5.436", "流形梯度 Δz → 意图解码"),
    ("VEH.5.435", "VEH.5.438", "流形坐标 p + 测地线 γ → 流形专家"),
    ("VEH.5.436", "VEH.5.437", "意图 m_int → LoRA 条件"),
    ("VEH.5.501", "VEH.5.257", "场景帧/状态 → SU(2) 统一状态空间"),
    ("VEH.5.257", "VEH.5.261", "SU(2) 统一状态 → 测地线规划"),
    ("VEH.5.257", "VEH.5.435", "SU(2) 统一状态 → 流形引擎群约束"),
    ("VEH.5.501", "VEH.5.436", "数据源真帧 → 意图解码输入"),
    ("VEH.5.267", "VEH.5.271", "段表 → 动作执行器"),
    ("VEH.5.268", "VEH.5.267", "翻转序列 → 运动规划"),
    ("VEH.5.270", "VEH.5.267", "放置技能轨迹 → 运动规划"),
    ("VEH.5.348", "VEH.5.267", "DiT 动作 → 运动规划"),
    ("VEH.5.252", "VEH.5.522", "L2 目标检测 → 总调度"),
    ("VEH.5.436", "VEH.5.522", "L4 意图 → 总调度"),
    ("VEH.5.501", "VEH.5.422", "场景帧/状态 → 物理世界导航"),
    ("VEH.5.422", "VEH.5.522", "导航状态 → 总调度"),
    ("VEH.5.522", "VEH.5.271", "总调度仲裁 → 动作执行器"),
]
STATE_DIR = os.path.join(ROOT, "zmax_data", "state_space")
FUSION_LOG_PATH = os.path.join(ROOT, "zmax_data", "state_space_fusion.jsonl")
FRAMES_PATH = os.path.join(STATE_DIR, "scene_vision_frames.json")
RUN_PATH = os.path.join(STATE_DIR, "last_run.json")
EXEC_PATH = os.path.join(STATE_DIR, "executor_last.json")
LOCK = threading.RLock()

DEFAULT_HOOK = {
    "state": "suspended",
    "kind": "service",          # service | function | db
    "service": None,
    "target": None,             # function: "module:func" / db: sqlite 路径
    "endpoint": None,           # service: 具体接口路径 (可选, 缺省按 service 推导)
    "method": "GET",
    "body": None,
    "note": "",
    "hooked_at": None,
}


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _load_flow():
    with open(FLOW_PATH, encoding="utf-8") as f:
        j = json.load(f)
    nodes = [n for n in (j.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
    links = [l for l in (j.get("links") or []) if isinstance(l, dict)]
    return j, nodes, links


def _read_registry():
    if not os.path.isfile(HOOK_PATH):
        return {}
    try:
        with open(HOOK_PATH, encoding="utf-8") as f:
            j = json.load(f)
        nodes = j.get("nodes") if isinstance(j, dict) else {}
        return nodes if isinstance(nodes, dict) else {}
    except Exception:                                             # noqa: BLE001
        return {}


def _atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp.%s" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _ensure_registry(flow_nodes=None):
    """保证每个画布节点都有一条 hook 记录；默认 suspended。"""
    with LOCK:
        if flow_nodes is None:
            _, flow_nodes, _ = _load_flow()
        reg = _read_registry()
        changed = False
        for n in flow_nodes:
            nid = str(n["id"])
            entry = reg.get(nid)
            if not isinstance(entry, dict):
                entry = {}
                changed = True
            for k, v in DEFAULT_HOOK.items():
                if k not in entry:
                    entry[k] = v
                    changed = True
            # 节点名/类型变化时同步，hook 状态保留
            if entry.get("name") != n.get("name"):
                entry["name"] = n.get("name")
                changed = True
            if entry.get("type") != n.get("type"):
                entry["type"] = n.get("type")
                changed = True
            if entry.get("state") not in ("suspended", "enabled", "hooked"):
                entry["state"] = "suspended"
                changed = True
            if entry.get("state") == "hooked":
                entry["state"] = "enabled"
                changed = True
            # 挂起的节点不允许保留已生效 hook (统一默认挂起)
            if entry.get("state") == "suspended" and (entry.get("service") or entry.get("target") or entry.get("endpoint")):
                entry["service"] = None
                entry["target"] = None
                entry["endpoint"] = None
                entry["hooked_at"] = None
                changed = True
            reg[nid] = entry
        # 只保留当前画布里存在的节点 (避免孤儿)
        live = {str(n["id"]) for n in flow_nodes}
        for k in list(reg.keys()):
            if k not in live:
                reg.pop(k, None)
                changed = True
        if changed or not os.path.isfile(HOOK_PATH):
            _atomic_write(HOOK_PATH, {
                "version": 1,
                "service": "/space/state-space",
                "default_state": "suspended",
                "source": os.path.relpath(FLOW_PATH, ROOT),
                "updated_at": _now_iso(),
                "nodes": reg,
            })
        return reg


def _save_registry(reg):
    _atomic_write(HOOK_PATH, {
        "version": 1,
        "service": "/space/state-space",
        "default_state": "suspended",
        "source": os.path.relpath(FLOW_PATH, ROOT),
        "updated_at": _now_iso(),
        "nodes": reg,
    })


def _fn_category(fn_id):
    s = str(fn_id or "")
    for token, name in (("-PERC-", "感知类"), ("-PLAN-", "规划类"), ("-EXEC-", "执行类"),
                        ("-INTERACT-", "交互类"), ("-SAFE-", "安全类")):
        if token in s:
            return name
    return "其他"


def _mount_catalog(force=False):
    """从 /space/structure 读三层结构, 生成节点挂载目录 (带缓存)。"""
    now = time.time()
    if not force and _CATALOG_CACHE.get("data") is not None \
            and now - float(_CATALOG_CACHE.get("t") or 0) < _CATALOG_TTL:
        return _CATALOG_CACHE["data"]
    import space_structure_page as SP
    p = SP.structure_payload()
    label_defs = p.get("labels") or []
    label_by = {str(x.get("id")): x for x in label_defs if x.get("id")}
    fn_labels = p.get("function_labels") or {}
    items = []

    def add_item(kind, kid, name, group_key, group_title, kind_label, labels=None,
                 status="", desc="", meta=""):
        items.append({
            "key": kind + ":" + str(kid), "kind": kind, "kind_label": kind_label,
            "id": str(kid), "name": str(name or kid),
            "group_key": group_key, "group_title": group_title,
            "labels": labels or [], "status": str(status or ""),
            "desc": str(desc or "")[:800], "meta": str(meta or ""),
        })

    # 第一层 工艺 / 流程
    for f in (p.get("flows") or []):
        fid = f.get("flow_id") or ""
        if not fid:
            continue
        desc = "组成: %s | 说明: %s" % (f.get("composition") or "", f.get("note") or "")
        add_item("flow", fid, f.get("name") or fid, "flow", "工艺 · 第一层", "工艺",
                 status=f.get("scope_label") or "场景流程", desc=desc)
    # 第二层 功能 (场景功能; label 作为能力标签跟着显示)
    flow_funcs = p.get("functions") or []
    for f in sorted(flow_funcs, key=lambda x: (["感知类", "规划类", "执行类", "交互类", "安全类", "其他"].index(
            _fn_category(x.get("fn_id"))) if _fn_category(x.get("fn_id")) in
            ["感知类", "规划类", "执行类", "交互类", "安全类", "其他"] else 6,
            str(x.get("fn_id") or ""))):
        fid = f.get("fn_id") or ""
        if not fid:
            continue
        cat = _fn_category(fid)
        lids = [str(x) for x in (fn_labels.get(fid) or []) if str(x) in label_by]
        labels = [{"id": x, "name": label_by[x].get("name") or x} for x in lids]
        desc = "输入: %s | 输出: %s | 判据: %s | 状态: %s" % (
            f.get("input") or "", f.get("output") or "", f.get("criteria") or "",
            f.get("status") or f.get("note_state") or "")
        add_item("function", fid, f.get("name") or fid, "function:" + cat,
                 "功能 · " + cat, "功能", labels=labels,
                 status=f.get("status") or f.get("note_state") or "", desc=desc,
                 meta=f.get("system_name") or f.get("system") or "")
    # 第三层 服务
    svc_order = {"算法服务": 0, "策略服务": 1, "学习服务": 2, "数据服务": 3, "接口服务": 4}
    for s in sorted((p.get("services") or []), key=lambda x: (
            svc_order.get(x.get("svc_type_label") or "", 9), str(x.get("svc_id") or ""))):
        sid = s.get("svc_id") or ""
        if not sid:
            continue
        tl = s.get("svc_type_label") or s.get("svc_type") or "服务"
        desc = "接口: %s | 来源: %s | 状态: %s" % (
            s.get("endpoint") or "", s.get("source") or "", s.get("status") or "")
        add_item("service", sid, s.get("name") or sid, "service:" + str(tl),
                 "服务 · " + str(tl), "服务", status=s.get("status") or "", desc=desc,
                 meta=s.get("svc_type") or "")

    # 分组按场景顺序排 (工艺 → 功能感知/规划/执行/交互/安全 → 服务算法/策略/学习/数据/接口)
    gorder = {"flow": 0, "function:感知类": 1, "function:规划类": 2, "function:执行类": 3,
              "function:交互类": 4, "function:安全类": 5, "function:其他": 6,
              "service:算法服务": 7, "service:策略服务": 8, "service:学习服务": 9,
              "service:数据服务": 10, "service:接口服务": 11}
    group_map = {}
    for it in items:
        gk = it["group_key"]
        if gk not in group_map:
            group_map[gk] = {"key": gk, "title": it["group_title"], "kind_label": it["kind_label"], "items": []}
        group_map[gk]["items"].append(it)
    groups = sorted(group_map.values(), key=lambda g: (gorder.get(g["key"], 99), g["title"]))
    for gi, g in enumerate(groups):
        g["title"] = g["title"] + " (" + str(len(g["items"])) + ")"
        g["order"] = gi
    catalog = {
        "ok": True,
        "source": "/space/structure",
        "generated_at": _now_iso(),
        "labels": [{"id": x.get("id"), "name": x.get("name") or "", "desc": x.get("desc") or ""}
                   for x in label_defs],
        "function_labels": fn_labels,
        "groups": groups,
        "items": items,
        "n": len(items),
        "counts": {"flow": sum(1 for x in items if x["kind"] == "flow"),
                   "function": sum(1 for x in items if x["kind"] == "function"),
                   "service": sum(1 for x in items if x["kind"] == "service")},
        "note": "挂载 = 把 /space/structure 的工艺/功能/服务映射到节点, 独立持久化, 不自动启用 hook",
    }
    _CATALOG_CACHE["t"] = now
    _CATALOG_CACHE["data"] = catalog
    return catalog


def _read_mounts():
    if not os.path.isfile(MOUNT_PATH):
        return {}
    try:
        with open(MOUNT_PATH, encoding="utf-8") as f:
            j = json.load(f)
        nodes = j.get("nodes") if isinstance(j, dict) else {}
        if not isinstance(nodes, dict):
            return {}
        out = {}
        for nid, keys in nodes.items():
            if isinstance(keys, list):
                out[str(nid)] = [str(k) for k in keys if isinstance(k, str) and k]
        return out
    except Exception:                                             # noqa: BLE001
        return {}


def _ensure_mounts(flow_nodes=None):
    """保证每个画布节点有个挂载列表 (可能为空); 清理孤儿节点。"""
    with LOCK:
        if flow_nodes is None:
            _, flow_nodes, _ = _load_flow()
        mounts = _read_mounts()
        live = {str(n["id"]) for n in flow_nodes}
        changed = False
        for nid in list(mounts.keys()):
            if nid not in live:
                mounts.pop(nid, None)
                changed = True
        for nid in live:
            if nid not in mounts:
                mounts[nid] = []
        if changed:
            _save_mounts(mounts)
        return mounts


def _save_mounts(mounts):
    clean = {str(nid): [str(k) for k in (keys or []) if isinstance(k, str) and k]
             for nid, keys in (mounts or {}).items() if keys}
    _atomic_write(MOUNT_PATH, {
        "version": 1,
        "service": "/space/state-space",
        "source": "/space/structure",
        "updated_at": _now_iso(),
        "nodes": clean,
    })


def _mount_view(keys, by_key):
    out = []
    for key in keys or []:
        it = by_key.get(key)
        if it:
            out.append({"key": key, "kind": it.get("kind"), "kind_label": it.get("kind_label"),
                        "id": it.get("id"), "name": it.get("name"),
                        "labels": it.get("labels") or [], "group_title": it.get("group_title"),
                        "status": it.get("status") or ""})
        else:
            out.append({"key": key, "kind": "unknown", "kind_label": "未知",
                        "id": key, "name": key, "labels": [], "group_title": "", "status": ""})
    return out


def mounts_payload():
    with LOCK:
        _, flow_nodes, _ = _load_flow()
        mounts = _ensure_mounts(flow_nodes)
        cat = _mount_catalog()
        by_key = {it["key"]: it for it in cat.get("items", [])}
        nodes, total = {}, 0
        for n in flow_nodes:
            nid = str(n["id"])
            keys = mounts.get(nid) or []
            if keys:
                vs = _mount_view(keys, by_key)
                nodes[nid] = vs
                total += len(vs)
        return {
            "ok": True,
            "service": "/space/state-space",
            "source": "/space/structure",
            "registry": os.path.relpath(MOUNT_PATH, ROOT),
            "n": total,
            "n_nodes_mounted": len(nodes),
            "nodes": nodes,
            "catalog_n": cat.get("n"),
            "updated_at": _now_iso(),
        }


def mount_node(node_id, key=None, op="toggle"):
    """挂载/取消挂载: node_id + structure item key (flow:ID / function:FN-... / service:SVC-...)."""
    with LOCK:
        _, flow_nodes, _ = _load_flow()
        live = {str(n["id"]) for n in flow_nodes}
        nid = str(node_id or "").strip()
        if nid not in live:
            raise KeyError("节点不存在: %r" % node_id)
        k = str(key or "").strip()
        cat = _mount_catalog()
        by_key = {it["key"]: it for it in cat.get("items", [])}
        if k not in by_key:
            raise ValueError("结构条目不存在: %r" % key)
        mounts = _ensure_mounts(flow_nodes)
        cur = list(mounts.get(nid) or [])
        act = str(op or "toggle").strip().lower()
        if act in ("remove", "unmount", "del", "delete"):
            if k in cur:
                cur.remove(k)
        elif act in ("add", "mount"):
            if k not in cur:
                cur.append(k)
        elif act == "toggle":
            if k in cur:
                cur.remove(k)
            else:
                cur.append(k)
        else:
            raise ValueError("op 只能是 toggle/add/remove")
        mounts[nid] = cur
        _save_mounts(mounts)
        return {
            "ok": True, "node_id": nid, "op": act, "key": k,
            "item": by_key[k],
            "mounted": _mount_view(cur, by_key),
            "mounted_keys": cur,
            "count": len(cur),
            "registry": os.path.relpath(MOUNT_PATH, ROOT),
            "updated_at": _now_iso(),
        }


def _norm_service(service):
    if not isinstance(service, str):
        raise ValueError("service 必须是 /space/... 路径")
    s = service.strip()
    if not s:
        raise ValueError("service 不能为空")
    if s.startswith("http://") or s.startswith("https://"):
        u = urlparse(s)
        s = u.path + (("?" + u.query) if u.query else "")
    if not s.startswith("/space"):
        raise ValueError("只允许 hook 8888 的 /space 路径 (收到 %r)" % service)
    if s == "/space":
        s = "/space/"
    return s


def _hook_view(entry):
    st = entry.get("state") or "suspended"
    on = st in ("enabled", "hooked")
    st = "enabled" if on else "suspended"
    service = entry.get("service") if on else None
    kind = (entry.get("kind") or "service") if on else "service"
    return {
        "state": st,
        "mode": st,
        "enabled": on,
        "connected_to_main": bool(on),       # 启用的节点才接入；挂起节点不接主体逻辑
        "replaces_node_code": bool(on),      # hook 后由后台服务替代画布节点原有代码
        "implementation": "service" if on else "node_code",
        "hook_kind": kind,                   # service | function | db
        "label": "启用" if on else "挂起",
        "service": service,
        "target": (entry.get("target") or None) if on else None,
        "endpoint": (entry.get("endpoint") or None) if on else None,
        "method": entry.get("method") or "GET",
        "body": entry.get("body"),
        "note": entry.get("note") or "",
        "hooked_at": entry.get("hooked_at") if on else None,
    }


def _node_payload(n, entry, mounts=None):
    p = n.get("params") if isinstance(n.get("params"), dict) else {}
    desc = str(p.get("desc") or p.get("role") or "")
    if len(desc) > 360:
        desc = desc[:360].rstrip() + " …"
    layer = p.get("layer") or p.get("kind") or p.get("cap_level") or ""
    if isinstance(p.get("state_space"), str) and p.get("state_space"):
        layer = p.get("state_space")
    if isinstance(layer, (dict, list, bool)):
        layer = "" if isinstance(layer, bool) else json.dumps(layer, ensure_ascii=False)
    pos = entry.get("pos") if isinstance(entry.get("pos"), dict) else {}
    x = pos.get("x", n.get("x", 0))
    y = pos.get("y", n.get("y", 0))
    return {
        "id": n["id"],
        "name": n.get("name") or n["id"],
        "type": n.get("type") or "model",
        "icon": n.get("icon") or "",
        "color": n.get("color") or "",
        "x": x,
        "y": y,
        "w": n.get("w") or 280,
        "h": n.get("h") or 110,
        "layer": str(layer)[:120],
        "desc": desc,
        "source": str(p.get("source") or ""),
        "source_symbol": str(p.get("source_symbol") or ""),
        "hook": _hook_view(entry),
        "mounts": mounts or [],
        "mount_count": len(mounts or []),
    }


def _counts(reg):
    hooked = sum(1 for e in reg.values() if isinstance(e, dict) and e.get("state") in ("enabled", "hooked"))
    total = len(reg)
    return {"total": total, "suspended": total - hooked, "hooked": hooked, "enabled": hooked}


def _executor_record(enabled=None):
    """读统一执行器最近一次记录; enabled 给定时只在启用集合一致时采用。"""
    if not os.path.isfile(EXEC_PATH):
        return None
    try:
        j = json.load(open(EXEC_PATH, encoding="utf-8"))
    except Exception:                                              # noqa: BLE001
        return None
    if not isinstance(j, dict) or not j.get("ok"):
        return None
    if enabled is not None:
        try:
            if sorted(j.get("enabled_nodes") or []) != sorted(enabled):
                return None
        except Exception:                                          # noqa: BLE001
            return None
    return j


def _active_flow_payload(flow_nodes, links, reg):
    """当前启用节点的真实数据流: 优先用统一执行器记录的真实 inputs_from, 对齐全画布 links。

    执行器 (run_hooked / run_unified_executor) 每跑一个节点都把 inputs_from 写入记忆总线,
    并累积落盘 EXEC_PATH; 只有没跑过/启用集合变了才回退到代码声明的 ACTIVE_FLOW_EDGES。
    """
    enabled = {str(nid) for nid, e in reg.items()
               if isinstance(e, dict) and e.get("state") in ("enabled", "hooked")}
    by_pair = {}
    for l in (links or []):
        if not isinstance(l, dict):
            continue
        by_pair.setdefault((str(l.get("f") or ""), str(l.get("t") or "")), []).append(l)
    rec = _executor_record(enabled)
    if rec is not None:
        edge_src = []
        for e in (rec.get("edges") or []):
            if not isinstance(e, dict):
                continue
            f, t = str(e.get("f") or ""), str(e.get("t") or "")
            if f in enabled and t in enabled:
                edge_src.append((f, t, e.get("label") or ""))
        flow_source = "统一执行器真实记录 (executor_last.json: 按拓扑执行, MB.put inputs_from)"
    else:
        edge_src = [(f, t, lab) for f, t, lab in ACTIVE_FLOW_EDGES
                    if f in enabled and t in enabled]
        flow_source = "代码声明数据流 (executor_last.json 缺失或启用集合变化时的回退)"
    edges, active_links, missing, seen = [], [], [], set()
    for f, t, lab in edge_src:
        ms = by_pair.get((f, t), [])
        if not ms:
            missing.append({"f": f, "t": t, "label": lab})
            edges.append({"f": f, "t": t, "label": lab, "link_ids": [], "present": False})
            continue
        ids = []
        for l in ms:
            lid = l.get("id")
            if lid:
                ids.append(lid)
            if lid and lid not in seen:
                seen.add(lid)
                active_links.append({"id": lid, "f": f, "t": t,
                                     "label": l.get("label") or lab})
        edges.append({"f": f, "t": t, "label": lab, "link_ids": ids, "present": True})
    links_between_enabled = sum(1 for l in (links or []) if isinstance(l, dict)
                                and str(l.get("f") or "") in enabled
                                and str(l.get("t") or "") in enabled)
    return {
        "ok": True,
        "source": flow_source,
        "executor_ran_at": rec.get("ran_at") if rec else None,
        "enabled_nodes": sorted(enabled),
        "edges": edges,
        "links": active_links,
        "missing": missing,
        "global_check": {
            "n_nodes": len(flow_nodes), "n_links": len(links or []),
            "links_between_enabled": links_between_enabled,
            "n_enabled": len(enabled), "n_active_edges": len(edges),
            "n_active_canvas_links": len(active_links),
            "missing_links": len(missing),
        },
    }


def status_payload():
    with LOCK:
        j, flow_nodes, links = _load_flow()
        reg = _ensure_registry(flow_nodes)
        mounts = _ensure_mounts(flow_nodes)
        c = _counts(reg)
        sha = hashlib.sha256(open(FLOW_PATH, "rb").read()).hexdigest()[:16]
        return {
            "ok": True,
            "service": "/space/state-space",
            "name": "状态空间整体工程服务",
            "source": os.path.relpath(FLOW_PATH, ROOT),
            "source_sha256_16": sha,
            "flow_name": j.get("name"),
            "flow_version": j.get("version"),
            "sim": j.get("sim") or {},
            "n_nodes": len(flow_nodes),
            "n_links": len(links),
            "node_types": {t: sum(1 for n in flow_nodes if n.get("type") == t)
                           for t in sorted({n.get("type") or "model" for n in flow_nodes})},
            "hooks": {
                "default_state": "suspended",
                "registry": os.path.relpath(HOOK_PATH, ROOT),
                **c,
            },
            "mounts": {
                "registry": os.path.relpath(MOUNT_PATH, ROOT),
                "source": "/space/structure",
                "total": sum(len(v or []) for v in mounts.values()),
                "nodes_mounted": sum(1 for v in mounts.values() if v),
            },
            "updated_at": _now_iso(),
            "endpoints": {
                "page": "/space/state-space",
                "status": "/space/state-space/status",
                "nodes": "/space/state-space/nodes.json",
                "hooks": "/space/state-space/hooks.json",
                "services": "/space/state-space/services.json",
                "mount_catalog": "/space/state-space/mount_catalog.json",
                "mounts": "/space/state-space/mounts.json",
                "mount": "POST /space/state-space/mount {node_id,key,op:toggle|add|remove}",
                "hook": "POST /space/state-space/hook",
                "unhook": "POST /space/state-space/unhook",
                "suspend_all": "POST /space/state-space/suspend_all",
                "layout": "POST /space/state-space/layout",
                "layout_reset": "POST /space/state-space/layout/reset",
                "vision_frames": "POST /space/state-space/vision_frames",
                "frames": "GET /space/state-space/frames.json",
                "run": "POST /space/state-space/run {stage: vision|load|flip|nav|all|scene_state|tray_swap|handover|toolchange|prepare_yellow|alt_piece|dual_arm|teacher|teacher_loop|student|student_learn|action|flow_all|reset}",
                "run_last": "GET /space/state-space/run/last.json",
                "runtime": "GET /space/state-space/runtime",
                "runtime_trigger": "POST /space/state-space/runtime/trigger {mode: teacher|student, op: toggle|start|stop} 场景页教师/学生按钮自动触发",
                "runtime_action": "POST /space/state-space/runtime/action {action,...}",
                "runtime_flow": "POST /space/state-space/runtime/flow {dry_run?, max_trays?, max_steps?, fusion?, fusion_mode?=fusion|policy|rule, gate?{left_mm,right_mm,min_placed,timeout_s}, model_per_tray?, session?} (融合调度/门限/兜底/规则算法全在后端 runtime)",
                "runtime_stop": "POST /space/state-space/runtime/stop {}",
                "run_hooked": "POST /space/state-space/run_hooked {按 links 拓扑跑全部已启用 hook}",
                "bus": "GET /space/state-space/bus.json?values=1",
                "bus_call": "POST /space/state-space/bus/call {node_id}",
                "bus_clear": "POST /space/state-space/bus/clear {node_id?}",
            },
            "memory_bus": ({"scope": "inproc(8888)", "n": MB.snapshot(with_value=False)["n"],
                            "seq": MB.snapshot(with_value=False)["seq"]} if MB is not None else None),
        }


def nodes_payload():
    with LOCK:
        j, flow_nodes, links = _load_flow()
        reg = _ensure_registry(flow_nodes)
        mounts = _ensure_mounts(flow_nodes)
        cat = _mount_catalog()
        by_key = {it["key"]: it for it in cat.get("items", [])}
        c = _counts(reg)
        nodes = [_node_payload(n, reg[str(n["id"])],
                               _mount_view(mounts.get(str(n["id"])), by_key)
                               if mounts.get(str(n["id"])) else [])
                 for n in flow_nodes]
        total_mounts = sum(len(x.get("mounts") or []) for x in nodes)
        return {
            "ok": True,
            "service": "/space/state-space",
            "name": "状态空间整体工程服务",
            "n_nodes": len(nodes),
            "n_links": len(links),
            "hooks": {"default_state": "suspended", **c},
            "mounts": {"total": total_mounts,
                       "nodes_mounted": sum(1 for x in nodes if x.get("mounts")),
                       "catalog_n": cat.get("n"), "registry": os.path.relpath(MOUNT_PATH, ROOT)},
            "sim": j.get("sim") or {},
            "nodes": nodes,
            "links": [{"id": l.get("id"), "f": l.get("f"), "t": l.get("t"),
                       "f_port": l.get("f_port"), "t_port": l.get("t_port"),
                       "label": l.get("label") or ""} for l in links],
            "active_flow": _active_flow_payload(flow_nodes, links, reg),
            "updated_at": _now_iso(),
        }


def hooks_payload():
    with LOCK:
        _, flow_nodes, _ = _load_flow()
        reg = _ensure_registry(flow_nodes)
        return {
            "ok": True,
            "default_state": "suspended",
            "counts": _counts(reg),
            "updated_at": _now_iso(),
            "nodes": {k: _hook_view(v) for k, v in reg.items()},
        }


def services_payload():
    """列出 /space 下可挂钩的服务页/接口 (供页面选择；也可直接输入 /space/... 路径)。"""
    items = []
    try:
        import space_index_page as IX
        for key, name, dim, struct, created in IX.ITEMS:
            items.append({"key": key, "name": name, "page": "/space/" + key,
                          "json": "/space/" + key + ".json"})
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "err": "读 space_index_page 失败: %s" % e, "services": []}
    return {
        "ok": True,
        "base": "http://127.0.0.1:8888",
        "note": "可 hook 任意 /space 路径；页面下拉仅列清单项，也可手动输入接口路径",
        "n": len(items),
        "services": items,
        "scene900": {
            "perception": {"node": "VEH.5.252", "path": "/space/model/yolo/scene900/state"},
            "plan": {"node": "VEH.5.261", "path": "/space/plan/scene900/state"},
            "dispatch": {"node": "VEH.5.522", "path": "/space/skill/orchestrate/scene900"},
            "control": {"node": "VEH.5.267", "path": "/space/plan/ik/scene900/state"},
            "unified": "/space/state-space/scene900",
        },
        "features": {"page": "/space/features", "json": "/space/features.json",
                     "note": "平台能力(工程库) + 摆盘场景功能(scene_marvin_900)"},
    }


def hook_node(node_id, service=None, method="GET", body=None, note="", kind=None,
              target=None, endpoint=None, db=None, sql=None):
    """挂一个 hook: kind=service (/space 服务) | function (module:func) | db (sqlite 只读)."""
    with LOCK:
        j, flow_nodes, _ = _load_flow()
        reg = _ensure_registry(flow_nodes)
        nid = str(node_id or "").strip()
        if nid not in reg:
            raise KeyError("节点不存在: %r" % node_id)
        entry = reg[nid]
        k = str(kind or "").strip().lower() or ("service" if service else "")
        if k == "service":
            svc = _norm_service(service)
            meth = str(method or "GET").upper()
            if meth not in ("GET", "POST"):
                raise ValueError("method 只能是 GET 或 POST")
            ep = None
            if endpoint:
                ep = _norm_service(endpoint)
            entry.update({"state": "enabled", "kind": "service", "service": svc, "target": None,
                          "endpoint": ep, "method": meth, "body": body})
        elif k == "function":
            if MB is None:
                raise RuntimeError("space_memory_bus 不可用")
            tgt = str(target or "").strip()
            if not tgt or (":" not in tgt and "." not in tgt):
                raise ValueError("function hook 需要 target='module:func'")
            entry.update({"state": "enabled", "kind": "function", "service": None, "target": tgt,
                          "endpoint": None, "method": "CALL",
                          "body": body if isinstance(body, dict) else None})
        elif k == "db":
            if MB is None:
                raise RuntimeError("space_memory_bus 不可用")
            dbp = str(db or target or "").strip() or "data/database/zmax/zmax_engineering.db"
            sql_s = sql or ((body or {}).get("sql") if isinstance(body, dict) else None)
            if not sql_s:
                raise ValueError("db hook 需要 sql (只读语句)")
            MB.validate_sql(sql_s)
            MB.resolve_db_path(dbp)
            b = dict(body) if isinstance(body, dict) else {}
            b["sql"] = sql_s
            entry.update({"state": "enabled", "kind": "db", "service": None, "target": dbp,
                          "endpoint": None, "method": "SQL", "body": b})
        else:
            raise ValueError("kind 只能是 service / function / db (收到 %r)" % (kind or service or ""))
        entry["note"] = str(note or "")[:500]
        entry["hooked_at"] = _now_iso()
        _save_registry(reg)
        return {"ok": True, "node_id": nid, "name": entry.get("name"), "hook": _hook_view(entry)}


def unhook_node(node_id):
    with LOCK:
        _, flow_nodes, _ = _load_flow()
        reg = _ensure_registry(flow_nodes)
        nid = str(node_id or "").strip()
        if nid not in reg:
            raise KeyError("节点不存在: %r" % node_id)
        entry = reg[nid]
        for k, v in DEFAULT_HOOK.items():
            entry[k] = v
        _save_registry(reg)
        return {"ok": True, "node_id": nid, "name": entry.get("name"), "hook": _hook_view(entry)}


def suspend_all():
    with LOCK:
        _, flow_nodes, _ = _load_flow()
        reg = _ensure_registry(flow_nodes)
        for entry in reg.values():
            if isinstance(entry, dict):
                for k, v in DEFAULT_HOOK.items():
                    entry[k] = v
        _save_registry(reg)
        return {"ok": True, "counts": _counts(reg), "hooks": {"default_state": "suspended", **_counts(reg)}}


def set_layout(node_id, x, y):
    with LOCK:
        _, flow_nodes, _ = _load_flow()
        reg = _ensure_registry(flow_nodes)
        nid = str(node_id or "").strip()
        if nid not in reg:
            raise KeyError("节点不存在: %r" % node_id)
        try:
            x = float(x)
            y = float(y)
        except Exception:                                         # noqa: BLE001
            raise ValueError("x/y 必须是数字")
        if not (-1e6 < x < 1e6 and -1e6 < y < 1e6):
            raise ValueError("x/y 超出范围")
        reg[nid]["pos"] = {"x": round(x, 1), "y": round(y, 1)}
        _save_registry(reg)
        return {"ok": True, "node_id": nid, "pos": reg[nid]["pos"]}


def reset_layout():
    with LOCK:
        _, flow_nodes, _ = _load_flow()
        reg = _ensure_registry(flow_nodes)
        for entry in reg.values():
            if isinstance(entry, dict):
                entry.pop("pos", None)
        _save_registry(reg)
        return {"ok": True, "layout": "source"}


def save_frames(payload):
    """保存场景页渲染的顶视相机帧 (供状态空间执行器跑 ① 视觉引导)。"""
    if not isinstance(payload, dict):
        raise ValueError("body 必须是 JSON 对象")
    frames = payload.get("frames") or []
    if not isinstance(frames, list) or not frames or len(frames) > 4:
        raise ValueError("frames 需要 1~4 帧")
    for f in frames:
        if not isinstance(f, dict) or not f.get("img") or not f.get("side"):
            raise ValueError("每帧需要 side 和 img")
    with LOCK:
        os.makedirs(STATE_DIR, exist_ok=True)
        obj = {"ok": True, "updated_at": _now_iso(), "n_frames": len(frames),
               "frames": frames}
        _atomic_write(FRAMES_PATH, obj)
        return {"ok": True, "n_frames": len(frames),
                "sides": [f.get("side") for f in frames],
                "bytes": os.path.getsize(FRAMES_PATH), "path": os.path.relpath(FRAMES_PATH, ROOT)}


def frames_status():
    if not os.path.isfile(FRAMES_PATH):
        return {"ok": True, "have_frames": False, "n_frames": 0}
    try:
        j = json.load(open(FRAMES_PATH, encoding="utf-8"))
    except Exception as e:                                         # noqa: BLE001
        return {"ok": False, "err": str(e), "have_frames": False}
    return {"ok": True, "have_frames": True,
            "updated_at": j.get("updated_at"), "n_frames": j.get("n_frames"),
            "sides": [f.get("side") for f in (j.get("frames") or [])],
            "bytes": os.path.getsize(FRAMES_PATH)}


# ───────────────────────── 数据流执行器 (① 视觉引导 / ② 上料主链) ─────────────────────────
SPACE_BASE = os.environ.get("ZMAX_SPACE_BASE", "http://127.0.0.1:8888")
RUN_NODES = {
    "scene":  {"id": "VEH.5.501", "name": "数据源 AR场景⇄仿真⇄真机", "service": "/space/tray/scene"},
    "yolo":   {"id": "VEH.5.252", "name": "YOLO 目标检测", "service": "/space/model/yolo",
               "adapter_note": "唯一 YOLO = 场景 YOLO3D (models/yolo_tray_mod3d_pose.pt, YOLO11n-Pose 4角点+PnP); /space/model/yolo 与 /space/tray/scene/yolo_vision 共用 8888 进程内同一单例权重, 2D peg 已退役"},
    "plan":   {"id": "VEH.5.261", "name": "测地线规划引导", "service": "/space/plan"},
    "ik":     {"id": "VEH.5.267", "name": "运动规划", "service": "/space/plan/ik"},
    "manifold": {"id": "VEH.5.435", "name": "流形引擎", "service": "/space/manifold"},
    "flip":   {"id": "VEH.5.268", "name": "自动翻转", "service": "/space/skill/flip"},
    "place":  {"id": "VEH.5.270", "name": "放置", "service": "/space/skill/precision"},
    "nav":    {"id": "VEH.5.422", "name": "物理世界导航", "service": "/space/tray/scene/nav"},
}


def _svc_req(method, path, body=None, timeout=120):
    """调 /space 服务 (优先进程内适配器; 返回 code, json, ms, transport)."""
    if MB is not None:
        return MB.call_service(path, method, body, timeout=timeout)
    url = SPACE_BASE + path
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                j = json.loads(raw)
            except Exception:                                      # noqa: BLE001
                j = {"raw": raw[:300]}
            return r.status, j, round((time.time() - t0) * 1000, 1), "http-loopback"
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read().decode("utf-8", "replace"))
        except Exception:                                          # noqa: BLE001
            j = {"err": str(e)}
        return e.code, j, round((time.time() - t0) * 1000, 1), "http-loopback"


def _svc_req_http(method, path, body=None, timeout=120):
    """强制 8888 loopback HTTP (独立进程/调试进程 fallback 用)。"""
    url = SPACE_BASE + path
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                j = json.loads(raw)
            except Exception:                                      # noqa: BLE001
                j = {"raw": raw[:300]}
            return int(getattr(r, "status", 200) or 200), j, round((time.time() - t0) * 1000, 1), "http-loopback"
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read().decode("utf-8", "replace"))
        except Exception:                                          # noqa: BLE001
            j = {"err": str(e)}
        return int(e.code), j, round((time.time() - t0) * 1000, 1), "http-loopback"
    except Exception as e:                                         # noqa: BLE001
        return 0, {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, round((time.time() - t0) * 1000, 1), "http-loopback"


def _need_hook(reg, key):
    spec = RUN_NODES[key]
    nid = spec["id"]
    entry = reg.get(nid)
    if not isinstance(entry, dict):
        raise RuntimeError("节点未注册: %s" % nid)
    if entry.get("state") not in ("enabled", "hooked"):
        raise RuntimeError("节点 %s (%s) 当前是 %s，未启用" % (nid, spec["name"], entry.get("state")))
    svc = str(entry.get("service") or "").rstrip("/")
    want = spec["service"].rstrip("/")
    if svc != want:
        raise RuntimeError("节点 %s hook 指向 %s，不是 %s" % (nid, svc or "(空)", want))
    return nid, entry


def _vision_map(raw, frames):
    """复刻场景页 visionFromYolo(): YOLO 3D boxes → src / occ / dets (只做检测结果到槽位的 14mm 对齐)."""
    import space_tray_scene_page as SP
    # 与 scene_marvin_900_state 页面同一份场景几何 (single_tray=True, marvin_robot=True):
    # 否则灰桌 x=-660/黄桌方盘等标准场景坐标会和页面实际渲染的 x=-370 对不上 → 全部 unmapped。
    d = SP.scene_payload(single_tray=True, marvin_robot=True)
    ps = d["pan"]["spec"]
    N = 12
    pt = float(ps["modW"]) + 2.0
    _allp = d["pan"].get("stack_pos") or []
    _gray = [st for st in _allp if st.get("on") == "table_gray"]
    # 与场景页 sourcePanStacks() 同口径: 后灰桌中间两盘优先, 旧场景才退回黄桌 table
    pans = _gray if _gray else [st for st in _allp if st.get("on") == "table"]
    pslots = []
    for st in pans:
        x0, y0, z0 = st["xyz"]
        side = "R" if y0 < 250 else "L"
        for k in range(N):
            lx = -N * pt / 2.0 + float(ps["modW"]) / 2.0 + k * pt
            pslots.append({"id": st["id"], "k": k, "x": x0, "y": y0 + lx,
                           "z": z0 + float(ps["H"]) / 2.0 - float(ps["modH"]) / 2.0 - 4.0,
                           "side": side})
    ts = d["tray"]["spec"]
    nX, nY = int(ts["nX"]), int(ts["nY"])
    mX, mY, gap = float(ts["mX"]), float(ts["mY"]), float(ts["gap"])
    T = float(ts.get("T") or 10.0)
    mH = float((d.get("module") or {}).get("H") or 10.0)
    spanX = nX * mX + (nX - 1) * gap
    spanY = nY * mY + (nY - 1) * gap
    tslots = []
    for st in (d["tray"].get("stacks") or []):
        tid = (st.get("ids") or [None])[0]
        if not tid:
            continue
        wx, wy, wz = st["pos"]
        for r in range(nX):
            for c in range(nY):
                lx = -spanX / 2.0 + mX / 2.0 + r * (mX + gap)
                ly = -spanY / 2.0 + mY / 2.0 + c * (mY + gap)
                tslots.append({"tid": tid, "r": r, "c": c, "x": wx + lx, "y": wy + ly,
                               "z": wz + T / 2.0 - mH / 2.0, "bit": (1 << (r * nY + c))})
    side_of_tid = {"R_tray1": "R", "L_tray1": "L"}
    occ = {sd: {"tid": tid, "mask": 0, "busy": 0, "free": nX * nY}
           for sd, tid in (("R", "R_tray1"), ("L", "L_tray1"))}
    src = {"R": [], "L": []}
    dets, seen_pan, seen_tray = [], {}, {}
    per_side = {"R": 0, "L": 0}
    conf_sum, n_box, n_pan, n_tray, n_unmapped = 0.0, 0, 0, 0, 0
    for fr in (raw.get("frames") or []):
        fside = str(fr.get("side") or "")
        for b in (fr.get("boxes_3d") or []):
            n_box += 1
            conf_sum += float(b.get("conf") or 0.0)
            c = b.get("center_mm") or [0, 0, 0]
            # 单类 module 模型: 不再按 class_id 区分 pan/tray; 按 3D 位置就近归到
            # 源方盘槽(±14mm,z±8) 或 tray 槽(±14mm,z±7), 与场景页 visionFromYolo() 同口径
            cand = []
            for q in pslots:
                dd = (c[0] - q["x"]) ** 2 + (c[1] - q["y"]) ** 2
                if dd <= 196 and abs(c[2] - q["z"]) <= 8:
                    cand.append({"kind": "pan", "dd": dd, "q": q})
            for q in tslots:
                dd = (c[0] - q["x"]) ** 2 + (c[1] - q["y"]) ** 2
                if dd <= 196 and abs(c[2] - q["z"]) <= 7:
                    cand.append({"kind": "tray", "dd": dd, "q": q})
            cand.sort(key=lambda x: x["dd"])
            hit = cand[0] if cand else None
            if not hit:
                n_unmapped += 1
                continue
            if hit["kind"] == "pan":
                best = hit["q"]
                n_pan += 1
                key = "%s:%d" % (best["id"], best["k"])
                if key not in seen_pan:
                    seen_pan[key] = 1
                    sid = "y_%s_%d_%d" % (str(best["id"]).replace("-", "_"), best["k"], len(dets))
                    src[best["side"]].append("%s@%s:%d@%s" % (
                        sid, best["id"], best["k"],
                        ",".join(str(round(float(v) * 10) / 10.0) for v in c)))
                    dets.append({"side": best["side"], "kind": "pan", "slot": key,
                                 "xyz": c, "yaw": b.get("yaw_deg"), "conf": b.get("conf"),
                                 "cls": b.get("class_name"), "frame": fside})
                    per_side[best["side"]] += 1
            else:
                best = hit["q"]
                n_tray += 1
                key = "%s:%d:%d" % (best["tid"], best["r"], best["c"])
                if key not in seen_tray:
                    seen_tray[key] = 1
                    sd = side_of_tid.get(best["tid"], "R" if str(best["tid"]).startswith("R") else "L")
                    o = occ[sd]
                    if not (o["mask"] & best["bit"]):
                        o["mask"] |= best["bit"]
                        o["busy"] += 1
                        o["free"] = nX * nY - o["busy"]
                    dets.append({"side": sd, "kind": "tray", "slot": key,
                                 "xyz": c, "yaw": b.get("yaw_deg"), "conf": b.get("conf"),
                                 "cls": b.get("class_name"), "frame": fside})
                    per_side[sd] += 1
    stats = {"nBox": n_box, "nPan": n_pan, "nTray": n_tray, "nUnmapped": n_unmapped,
             "conf": round(conf_sum / n_box, 4) if n_box else 0.0,
             "perSide": per_side, "ms": raw.get("ms"), "server_ms": raw.get("server_ms"),
             "weights": raw.get("weights"),
             "frames": [{"side": f.get("side"), "n": f.get("n")} for f in (raw.get("frames") or [])]}
    return {"src": src, "occ": occ, "dets": dets, "stats": stats,
            "src_str": ";".join(src["R"] + src["L"]),
            "occ_str": "R:%d,L:%d" % (occ["R"]["mask"], occ["L"]["mask"]),
            "n_str": "%d,%d" % (min(occ["R"]["free"], len(src["R"])),
                                min(occ["L"]["free"], len(src["L"])))}


def _load_frames(payload):
    frames = payload.get("frames")
    if isinstance(frames, list) and frames:
        return frames, "request"
    if os.path.isfile(FRAMES_PATH):
        j = json.load(open(FRAMES_PATH, encoding="utf-8"))
        fr = j.get("frames") or []
        if fr:
            return fr, "saved(%s)" % (j.get("updated_at") or os.path.relpath(FRAMES_PATH, ROOT))
    raise RuntimeError("没有场景顶视帧: 先在 /space/tray/scene 点 ① 视觉引导 或 POST /space/state-space/vision_frames")


def _run_vision(payload, reg):
    """① 视觉引导: 数据源(501) → YOLO(252)."""
    nid_s, _ = _need_hook(reg, "scene")
    nid_y, ent_y = _need_hook(reg, "yolo")
    steps = []
    t_all = time.time()
    code, scene, ms, tr_s = _svc_req("GET", "/space/tray/scene/scene.json", timeout=30)
    if code != 200 or not isinstance(scene, dict):
        raise RuntimeError("数据源服务 /space/tray/scene/scene.json 失败: HTTP %s %s" % (code, str(scene)[:200]))
    if MB is not None:
        MB.put(nid_s, scene, kind="service", target="/space/tray/scene",
               endpoint="GET /space/tray/scene/scene.json", transport=tr_s, ok=True, ms=ms)
    steps.append({"node_id": nid_s, "name": RUN_NODES["scene"]["name"], "hook_service": "/space/tray/scene",
                  "endpoint": "GET /space/tray/scene/scene.json", "transport": tr_s, "ok": True, "ms": ms,
                  "summary": {"sides": scene.get("sides"), "has_table": bool(scene.get("table")),
                              "has_arms": bool(scene.get("arms"))}})
    frames, frame_src = _load_frames(payload)
    code, raw, ms, tr_y = _svc_req("POST", "/space/tray/scene/yolo_vision", {"frames": frames}, timeout=180)
    if code != 200 or not raw.get("ok"):
        if MB is not None:
            MB.put(nid_y, raw, kind="service", target="/space/model/yolo",
                   endpoint="POST /space/tray/scene/yolo_vision", transport=tr_y, ok=False,
                   err="HTTP %s" % code, ms=ms, inputs_from=[nid_s])
        raise RuntimeError("YOLO 3D 服务失败: HTTP %s %s" % (code, str(raw)[:300]))
    vis = _vision_map(raw, frames)
    if MB is not None:
        MB.put(nid_y, vis, kind="service", target="/space/model/yolo",
               endpoint="POST /space/tray/scene/yolo_vision", transport=tr_y,
               ok=True, ms=ms, inputs_from=[nid_s], meta={"frames_from": frame_src})
    steps.append({"node_id": nid_y, "name": RUN_NODES["yolo"]["name"], "hook_service": ent_y.get("service"),
                  "endpoint": "POST /space/tray/scene/yolo_vision", "transport": tr_y,
                  "ok": True, "ms": ms,
                  "adapter_note": RUN_NODES["yolo"].get("adapter_note"),
                  "summary": {"frames_from": frame_src, "frames": vis["stats"]["frames"],
                              "nBox": vis["stats"]["nBox"], "nPan": vis["stats"]["nPan"],
                              "nTray": vis["stats"]["nTray"], "nUnmapped": vis["stats"]["nUnmapped"],
                              "perSide": vis["stats"]["perSide"], "conf": vis["stats"]["conf"],
                              "weights": vis["stats"]["weights"], "occ": vis["occ_str"],
                              "n": vis["n_str"], "src_n": len(vis["src"]["R"]) + len(vis["src"]["L"])}})
    return steps, vis, round((time.time() - t_all) * 1000, 1)


def _run_load(payload, reg, vis):
    """② 上料主链: 规划(261) → IK(267) → 安全通道(435) → 放置技能(270)."""
    nid_p, _ = _need_hook(reg, "plan")
    nid_i, _ = _need_hook(reg, "ik")
    nid_m, _ = _need_hook(reg, "manifold")
    nid_pl, _ = _need_hook(reg, "place")
    steps = []
    t_all = time.time()
    nid_y0, _ = _need_hook(reg, "yolo")
    if vis is None and MB is not None:
        # 记忆总线: 下游节点直接读上游 YOLO 节点 (VEH.5.252) 留在进程内的结果, 不再绕 HTTP 传一遍
        vis = MB.value(nid_y0)
    if not isinstance(vis, dict) or "occ_str" not in vis:
        raise RuntimeError("记忆总线里没有 YOLO 节点 (VEH.5.252) 的视觉结果, 先跑 vision")
    inp = {"occ": vis["occ_str"], "n": vis["n_str"], "src": vis["src_str"]}
    # 261 规划
    code, plan, ms, tr_p = _svc_req("POST", "/space/plan/task_plan", inp, timeout=180)
    if code != 200 or not plan.get("ok"):
        raise RuntimeError("规划服务失败: HTTP %s %s" % (code, str(plan)[:300]))
    if MB is not None:
        MB.put(nid_p, plan, kind="service", target="/space/plan", endpoint="POST /space/plan/task_plan",
               transport=tr_p, ok=True, ms=ms, inputs_from=[nid_y0])
    sides = plan.get("sides") or []
    steps.append({"node_id": nid_p, "name": RUN_NODES["plan"]["name"], "hook_service": "/space/plan",
                  "endpoint": "POST /space/plan/task_plan", "transport": tr_p, "ok": True, "ms": ms,
                  "summary": {"n_mod": plan.get("n_mod"), "task": plan.get("task"),
                              "safe_all": plan.get("safe_all"),
                              "sides": [{"side": s.get("side"), "steps": len(s.get("steps") or []),
                                         "travel_mm": s.get("travel_mm"), "t_s": s.get("t_s"),
                                         "n_waypoints": s.get("n_waypoints")} for s in sides]}})
    # 267 IK
    code, ik, ms, tr_i = _svc_req("POST", "/space/plan/task_ik", inp, timeout=180)
    if code != 200 or not ik.get("ok"):
        raise RuntimeError("IK 服务失败: HTTP %s %s" % (code, str(ik)[:300]))
    if MB is not None:
        MB.put(nid_i, ik, kind="service", target="/space/plan/ik", endpoint="POST /space/plan/task_ik",
               transport=tr_i, ok=True, ms=ms, inputs_from=[nid_y0])
    ik_sides = ik.get("sides") or []
    errs = []
    for s in ik_sides:
        for kf in (s.get("kf") or []):
            try:
                errs.append(float(kf.get("err")))
            except Exception:                                      # noqa: BLE001
                pass
    steps.append({"node_id": nid_i, "name": RUN_NODES["ik"]["name"], "hook_service": "/space/plan/ik",
                  "endpoint": "POST /space/plan/task_ik", "transport": tr_i, "ok": True, "ms": ms,
                  "summary": {"n": ik.get("n"), "kf_total": sum(len(s.get("kf") or []) for s in ik_sides),
                              "errMax": max(errs) if errs else None,
                              "sides": [{"side": s.get("side"), "kf": len(s.get("kf") or [])} for s in ik_sides]}})
    # 435 流形安全通道 (取第一步 pick → place 作为真实起终点)
    first_step = None
    for s in sides:
        if s.get("steps"):
            first_step = s["steps"][0]
            break
    if not first_step:
        raise RuntimeError("规划结果没有步骤, 无法跑安全通道")
    wps = first_step.get("wps") or []
    start_wp = next((w for w in wps if w.get("n") == "pick"), wps[0] if wps else None)
    goal_wp = next((w for w in wps if w.get("n") == "place"), wps[-1] if wps else None)
    if not start_wp or not goal_wp:
        raise RuntimeError("规划步骤缺少 pick/place 航点")
    code, cfg, ms1, tr_m1 = _svc_req("POST", "/space/manifold/api/v1/manifold/constraints",
                             {"task_id": "state-space-run"}, timeout=30)
    if code != 200:
        raise RuntimeError("流形 constraints 失败: HTTP %s %s" % (code, str(cfg)[:200]))
    code, cor, ms2, tr_m2 = _svc_req("POST", "/space/manifold/api/v1/manifold/plan", {
        "config_id": cfg.get("config_id"),
        "start_pose": {"x": start_wp["xyz"][0], "y": start_wp["xyz"][1], "z": start_wp["xyz"][2]},
        "goal_pose": {"x": goal_wp["xyz"][0], "y": goal_wp["xyz"][1], "z": goal_wp["xyz"][2]},
        "up_mm": 50.0, "env_mm": 20.0}, timeout=120)
    if code != 200 or not cor.get("corridor_id"):
        raise RuntimeError("流形 plan 失败: HTTP %s %s" % (code, str(cor)[:300]))
    code, corr, ms3, tr_m3 = _svc_req("POST", "/space/manifold/api/v1/manifold/correct", {
        "corridor_id": cor["corridor_id"],
        "current_pose": {"x": start_wp["xyz"][0], "y": start_wp["xyz"][1], "z": start_wp["xyz"][2]},
        "force_torque": [0, 0, 0, 0, 0, 0], "reset_cursor": True}, timeout=30)
    if code != 200:
        raise RuntimeError("流形 correct 失败: HTTP %s %s" % (code, str(corr)[:200]))
    if MB is not None:
        MB.put(nid_m, {"constraints": cfg, "plan": cor, "correct": corr}, kind="service",
               target="/space/manifold",
               endpoint="POST /space/manifold/api/v1/manifold/{constraints,plan,correct}",
               transport="+".join(sorted({tr_m1, tr_m2, tr_m3})), ok=True,
               ms=round(ms1 + ms2 + ms3, 1), inputs_from=[nid_p])
    steps.append({"node_id": nid_m, "name": RUN_NODES["manifold"]["name"], "hook_service": "/space/manifold",
                  "endpoint": "POST /space/manifold/api/v1/manifold/{constraints,plan,correct}",
                  "transport": "+".join(sorted({tr_m1, tr_m2, tr_m3})),
                  "ok": True, "ms": round(ms1 + ms2 + ms3, 1),
                  "summary": {"config_id": cfg.get("config_id"), "corridor_id": cor.get("corridor_id"),
                              "status": cor.get("status"), "length_mm": (cor.get("metrics") or {}).get("length_mm"),
                              "min_clearance_mm": (cor.get("metrics") or {}).get("min_clearance_mm"),
                              "pass": (cor.get("metrics") or {}).get("pass"),
                              "solve_ms": cor.get("solve_ms"),
                              "correct_delta": [corr.get("delta_x"), corr.get("delta_y"), corr.get("delta_z")],
                              "correct_error_mm": corr.get("error_norm_mm"),
                              "correct_warning": corr.get("warning")}})
    # 270 精准放置技能 (目标 = 该步骤槽位)
    slot_xyz = (first_step.get("slot") or {}).get("xyz")
    if not slot_xyz and goal_wp:
        slot_xyz = goal_wp.get("xyz")
    code, prec, ms4, tr_p4 = _svc_req("POST", "/space/skill/precision", {
        "target": {"xyz": slot_xyz, "yaw_deg": 0.0}, "simulate": "1", "max_ticks": 20}, timeout=30)
    if code != 200 or not prec.get("ok"):
        raise RuntimeError("精准放置技能失败: HTTP %s %s" % (code, str(prec)[:300]))
    if MB is not None:
        MB.put(nid_pl, prec, kind="service", target="/space/skill/precision",
               endpoint="POST /space/skill/precision", transport=tr_p4, ok=True, ms=ms4,
               inputs_from=[nid_p])
    res = prec.get("result") or {}
    steps.append({"node_id": nid_pl, "name": RUN_NODES["place"]["name"], "hook_service": "/space/skill/precision",
                  "endpoint": "POST /space/skill/precision", "transport": tr_p4, "ok": True, "ms": ms4,
                  "summary": {"target_xyz": slot_xyz, "converged": prec.get("converged"),
                              "ticks": res.get("ticks"), "veto": res.get("veto"),
                              "final_err": res.get("final_err") or res.get("err")}})
    return steps, {"plan": {"n_mod": plan.get("n_mod"), "n": plan.get("n"), "safe_all": plan.get("safe_all"),
                            "sides": [{"side": s.get("side"), "n": len(s.get("steps") or []),
                                       "travel_mm": s.get("travel_mm"), "t_s": s.get("t_s")} for s in sides]},
                   "ik": {"n": ik.get("n"), "errMax": max(errs) if errs else None,
                          "kf_total": sum(len(s.get("kf") or []) for s in ik_sides)},
                   "manifold": {"corridor_id": cor.get("corridor_id"),
                                "length_mm": (cor.get("metrics") or {}).get("length_mm"),
                                "min_clearance_mm": (cor.get("metrics") or {}).get("min_clearance_mm"),
                                "pass": (cor.get("metrics") or {}).get("pass"),
                                "delta": corr.get("delta"), "warning": corr.get("warning")},
                   "precision": {"converged": prec.get("converged"), "ticks": res.get("ticks"),
                                 "veto": res.get("veto"), "target_xyz": slot_xyz}}, round((time.time() - t_all) * 1000, 1)


def _run_flip(payload, reg, vis):
    """⑦ 上料翻面主链: 视觉(252) → 规划引导(261) → 运动规划(IK 267) → 自动翻转(268 SK13) → 放置(270)."""
    nid_y, _ = _need_hook(reg, "yolo")
    nid_p, _ = _need_hook(reg, "plan")
    nid_i, _ = _need_hook(reg, "ik")
    nid_f, _ = _need_hook(reg, "flip")
    nid_pl, _ = _need_hook(reg, "place")
    steps = []
    t_all = time.time()
    if vis is None and MB is not None:
        vis = MB.value(nid_y)
    if not isinstance(vis, dict) or "occ_str" not in vis:
        raise RuntimeError("记忆总线里没有 YOLO 节点 (VEH.5.252) 的视觉结果, 先跑 vision")
    inp = {"occ": vis["occ_str"], "n": vis["n_str"], "src": vis["src_str"]}
    # 261 规划引导 (绿色拉环上料先走同一规划服务取得基础轨迹/槽位)
    code, plan, ms, tr_p = _svc_req("POST", "/space/plan/task_plan", inp, timeout=180)
    if code != 200 or not plan.get("ok"):
        raise RuntimeError("规划服务失败: HTTP %s %s" % (code, str(plan)[:300]))
    if MB is not None:
        MB.put(nid_p, plan, kind="service", target="/space/plan", endpoint="POST /space/plan/task_plan",
               transport=tr_p, ok=True, ms=ms, inputs_from=[nid_y])
    sides = plan.get("sides") or []
    steps.append({"node_id": nid_p, "name": RUN_NODES["plan"]["name"], "hook_service": "/space/plan",
                  "endpoint": "POST /space/plan/task_plan", "transport": tr_p, "ok": True, "ms": ms,
                  "summary": {"n_mod": plan.get("n_mod"), "task": plan.get("task"),
                              "safe_all": plan.get("safe_all"),
                              "sides": [{"side": s.get("side"), "steps": len(s.get("steps") or []),
                                         "travel_mm": s.get("travel_mm"), "t_s": s.get("t_s")} for s in sides]}})
    # 267 运动规划 (IK 关键帧)
    code, ik, ms, tr_i = _svc_req("POST", "/space/plan/task_ik", inp, timeout=180)
    if code != 200 or not ik.get("ok"):
        raise RuntimeError("IK 服务失败: HTTP %s %s" % (code, str(ik)[:300]))
    if MB is not None:
        MB.put(nid_i, ik, kind="service", target="/space/plan/ik", endpoint="POST /space/plan/task_ik",
               transport=tr_i, ok=True, ms=ms, inputs_from=[nid_y])
    ik_sides = ik.get("sides") or []
    errs = []
    for s in ik_sides:
        for kf in (s.get("kf") or []):
            try:
                errs.append(float(kf.get("err")))
            except Exception:                                      # noqa: BLE001
                pass
    steps.append({"node_id": nid_i, "name": RUN_NODES["ik"]["name"], "hook_service": "/space/plan/ik",
                  "endpoint": "POST /space/plan/task_ik", "transport": tr_i, "ok": True, "ms": ms,
                  "summary": {"n": ik.get("n"), "kf_total": sum(len(s.get("kf") or []) for s in ik_sides),
                              "errMax": max(errs) if errs else None,
                              "sides": [{"side": s.get("side"), "kf": len(s.get("kf") or [])} for s in ik_sides]}})
    # 268 自动翻转 (SK13 真实契约)
    code, flip, ms, tr_f = _svc_req("POST", "/space/skill/flip", {"side": payload.get("side") or "both"}, timeout=60)
    if code != 200 or not flip.get("ok"):
        raise RuntimeError("自动翻转技能失败: HTTP %s %s" % (code, str(flip)[:300]))
    if MB is not None:
        MB.put(nid_f, flip, kind="service", target="/space/skill/flip",
               endpoint="POST /space/skill/flip", transport=tr_f, ok=True, ms=ms, inputs_from=[nid_p, nid_i])
    fsides = flip.get("sides") or []
    steps.append({"node_id": nid_f, "name": RUN_NODES["flip"]["name"], "hook_service": "/space/skill/flip",
                  "endpoint": "POST /space/skill/flip", "transport": tr_f, "ok": True, "ms": ms,
                  "summary": {"skill": flip.get("skill"), "flip_ms": (flip.get("flip") or {}).get("duration_ms"),
                              "theta": [(flip.get("flip") or {}).get("from_deg"), (flip.get("flip") or {}).get("to_deg")],
                              "parallel": (flip.get("flip") or {}).get("parallel"),
                              "sides": [{"side": x.get("side"), "unit": x.get("unit_id"),
                                         "clamp": x.get("clamp_center"), "source": x.get("source", {}).get("xyz"),
                                         "target": x.get("target", {}).get("xyz"),
                                         "steps": len(x.get("steps") or [])} for x in fsides]}})
    # 270 放置 (逐侧调用精准放置技能, 目标取翻转技能返回的 tray 槽位)
    prec_out = []
    ms_sum = 0.0
    trs = []
    for fs in fsides:
        tgt_xyz = (fs.get("target") or {}).get("xyz")
        code, prec, ms, tr_p4 = _svc_req("POST", "/space/skill/precision", {
            "target": {"xyz": tgt_xyz, "yaw_deg": 0.0}, "simulate": "1", "max_ticks": 20}, timeout=30)
        if code != 200 or not prec.get("ok"):
            raise RuntimeError("精准放置技能失败: HTTP %s %s" % (code, str(prec)[:300]))
        res = prec.get("result") or {}
        ms_sum += float(ms or 0)
        trs.append(tr_p4)
        prec_out.append({"side": fs.get("side"), "target_xyz": tgt_xyz,
                         "converged": prec.get("converged"), "ticks": res.get("ticks"),
                         "veto": res.get("veto"),
                         "final_err": res.get("final_err") or res.get("err")})
    if MB is not None:
        MB.put(nid_pl, {"sides": prec_out}, kind="service", target="/space/skill/precision",
               endpoint="POST /space/skill/precision", transport="+".join(sorted(set(trs))),
               ok=all(bool(x.get("converged")) for x in prec_out), ms=round(ms_sum, 1),
               inputs_from=[nid_f])
    steps.append({"node_id": nid_pl, "name": RUN_NODES["place"]["name"], "hook_service": "/space/skill/precision",
                  "endpoint": "POST /space/skill/precision", "transport": "+".join(sorted(set(trs))),
                  "ok": True, "ms": round(ms_sum, 1),
                  "summary": {"sides": prec_out,
                              "target_xyz": (prec_out[0]["target_xyz"] if prec_out else None),
                              "converged": all(bool(x.get("converged")) for x in prec_out),
                              "ticks": max([x.get("ticks") or 0 for x in prec_out] or [0]),
                              "veto": any(x.get("veto") for x in prec_out)}})
    return steps, {"flip": {"skill": flip.get("skill"), "node_id": nid_f,
                            "flip_ms": (flip.get("flip") or {}).get("duration_ms"),
                            "from_deg": (flip.get("flip") or {}).get("from_deg"),
                            "to_deg": (flip.get("flip") or {}).get("to_deg"),
                            "sides": [{"side": x.get("side"), "unit": x.get("unit_id"),
                                       "clamp": x.get("clamp_center"),
                                       "source": x.get("source", {}).get("xyz"),
                                       "target": x.get("target", {}).get("xyz"),
                                       "steps": len(x.get("steps") or [])} for x in fsides]},
                   "plan": {"n_mod": plan.get("n_mod"), "n": plan.get("n"), "safe_all": plan.get("safe_all"),
                            "sides": [{"side": s.get("side"), "n": len(s.get("steps") or []),
                                       "travel_mm": s.get("travel_mm"), "t_s": s.get("t_s")} for s in sides]},
                   "ik": {"n": ik.get("n"), "errMax": max(errs) if errs else None,
                          "kf_total": sum(len(s.get("kf") or []) for s in ik_sides)},
                   "precision": {"target_xyz": (prec_out[0]["target_xyz"] if prec_out else None),
                                 "converged": all(bool(x.get("converged")) for x in prec_out),
                                 "ticks": max([x.get("ticks") or 0 for x in prec_out] or [0]),
                                 "sides": prec_out}}, round((time.time() - t_all) * 1000, 1)


def _run_nav(payload, reg):
    """VEH.5.422 物理世界导航: 经 hook 服务 /space/tray/scene/nav 驱动场景里的
    红/蓝车移动、换车、蓝车 tray 上车、红车 tray 下车 (场景页 80ms 轮询执行并回传)."""
    payload = payload if isinstance(payload, dict) else {}
    nid, ent = _need_hook(reg, "nav")
    action = str(payload.get("action") or "status").strip().lower()
    body = {"action": action}
    for k in ("cart", "target", "speed"):
        if payload.get(k) is not None:
            body[k] = payload.get(k)
    timeout = 15 if action in ("status", "nav_status", "state") else (
        70 if action in ("move", "nav_move") else 110)
    code, res, ms, tr = _svc_req("POST", "/space/tray/scene/nav", body, timeout=timeout)
    res = res if isinstance(res, dict) else {"ok": False, "raw": str(res)[:300]}
    # 独立调试进程里 inproc 导航适配器看不到 8888 常驻进程的页面心跳 -> 强制走 8888 HTTP 真服务
    if not (code == 200 and bool(res.get("ok"))) and tr != "http-loopback":
        code, res, ms, tr = _svc_req_http("POST", "/space/tray/scene/nav", body, timeout=timeout)
        res = res if isinstance(res, dict) else {"ok": False, "raw": str(res)[:300]}
    ok = code == 200 and bool(res.get("ok"))
    if MB is not None:
        MB.put(nid, res, kind="service", target="/space/tray/scene/nav",
               endpoint="POST /space/tray/scene/nav", transport=tr, ok=ok, ms=ms,
               inputs_from=[])
    st = res.get("state") if isinstance(res.get("state"), dict) else {}
    route = res.get("route") if isinstance(res.get("route"), dict) else None
    summ = {
        "action": res.get("action") or action,
        "cart": body.get("cart"), "target": body.get("target"),
        "cmd_id": res.get("cmd_id"), "elapsed_ms": res.get("elapsed_ms"),
        "stat": res.get("stat") or res.get("err"),
        "station_cart": st.get("station_cart"),
        "blue": st.get("blue"), "red": st.get("red"),
        "desk_trays": st.get("desk_trays"),
    }
    if route:
        summ["route"] = {k: route.get(k) for k in ("color", "from", "to", "moved", "route",
                                                   "length_mm", "detour", "ms")}
    steps = [{"node_id": nid, "name": RUN_NODES["nav"]["name"],
              "hook_service": "/space/tray/scene/nav",
              "endpoint": "POST /space/tray/scene/nav", "transport": tr,
              "ok": ok, "ms": ms, "summary": summ}]
    out = {"ok": ok, "service": "/space/tray/scene/nav", "node_id": nid,
           "action": res.get("action") or action, "cmd_id": res.get("cmd_id"),
           "state": st, "route": route, "stat": res.get("stat"),
           "err": res.get("err")}
    return steps, {"nav": out}, ms


def run_pipeline(payload):
    """POST /space/state-space/run — 按 hook 调服务跑数据流, 或走后端场景运行时执行动作/7盘流程."""
    payload = payload if isinstance(payload, dict) else {}
    stage = str(payload.get("stage") or "all").lower()
    runtime_stages = ("scene_state", "tray_swap", "handover", "toolchange", "tool_change",
                      "prepare_yellow", "alt_piece", "dual_arm", "teacher", "teacher_loop",
                      "student", "student_learn", "action", "flow_all", "reset")
    if stage in runtime_stages:
        import space_scene_runtime as RT
        t0 = time.time()
        if stage in ("flow_all", "teacher_loop"):
            p = dict(payload)
            if stage == "teacher_loop":
                p.setdefault("task", "teacher")
                p.setdefault("record", True)
            res = RT.start_flow(p)
            nid, name, ep = "VEH.5.522", "总调度 · 后端 7 盘流程", "POST /space/state-space/runtime/flow"
        elif stage in ("teacher", "student", "student_learn"):
            res = RT.trigger({"mode": "teacher" if stage.startswith("teacher") else "student",
                              "op": payload.get("op") or "start", **payload})
            nid, name, ep = "VEH.5.522", "总调度 · 训练接管", "POST /space/state-space/runtime/trigger"
        else:
            res = RT.run_action(stage, payload)
            nid, name = "VEH.5.271", "动作执行器 · 场景运行时"
            ep = "POST /space/state-space/runtime/action"
        ok = bool(res.get("ok"))
        ms = round((time.time() - t0) * 1000, 1)
        if MB is not None:
            MB.put(nid, res, kind="runtime", target=ep, endpoint=ep,
                   transport="inproc-runtime", ok=ok, ms=ms, inputs_from=[])
        out = {"ok": ok, "service": "/space/state-space/run", "stage": stage,
               "ran_at": _now_iso(), "nodes": [{
                   "node_id": nid, "name": name, "hook_service": ep,
                   "endpoint": ep, "transport": "inproc-runtime", "ok": ok, "ms": ms,
                   "summary": {"action": res.get("action"), "cmd_id": res.get("cmd_id"),
                               "job_id": res.get("job_id"), "running": res.get("running"),
                               "trays_done": (res.get("job") or {}).get("trays_done")},
                   "err": None if ok else res.get("err")}],
               "outputs": {"runtime": res}, "ms": ms}
        if not ok:
            out["err"] = res.get("err")
        _atomic_write(RUN_PATH, out)
        return out
    if stage not in ("vision", "load", "flip", "nav", "all"):
        raise ValueError("stage 只能是 vision / load / flip / nav / all / %s" %
                         " / ".join(runtime_stages))
    with LOCK:
        _, flow_nodes, _ = _load_flow()
        reg = _ensure_registry(flow_nodes)
    t0 = time.time()
    out = {"ok": True, "service": "/space/state-space/run", "stage": stage,
           "ran_at": _now_iso(), "nodes": [], "outputs": {}}
    try:
        vis = payload.get("vision") if isinstance(payload.get("vision"), dict) else None
        if stage in ("vision", "all"):
            steps, vis, ms = _run_vision(payload, reg)
            out["nodes"].extend(steps)
            out["outputs"]["vision"] = {"stats": vis["stats"], "occ": vis["occ_str"],
                                        "n": vis["n_str"], "src_n": len(vis["src"]["R"]) + len(vis["src"]["L"]),
                                        "dets_n": len(vis["dets"])}
            out["vision_ms"] = ms
        if stage in ("load", "all"):
            if vis is None:
                steps, vis, ms = _run_vision(payload, reg)
                out["nodes"].extend(steps)
                out["outputs"]["vision"] = {"stats": vis["stats"], "occ": vis["occ_str"],
                                            "n": vis["n_str"],
                                            "src_n": len(vis["src"]["R"]) + len(vis["src"]["L"])}
                out["vision_ms"] = ms
            steps2, out2, ms2 = _run_load(payload, reg, None if stage == "all" else vis)
            out["nodes"].extend(steps2)
            out["outputs"].update(out2)
            out["load_ms"] = ms2
        if stage in ("flip", "all"):
            if vis is None:
                steps, vis, ms = _run_vision(payload, reg)
                out["nodes"].extend(steps)
                out["outputs"]["vision"] = {"stats": vis["stats"], "occ": vis["occ_str"],
                                            "n": vis["n_str"],
                                            "src_n": len(vis["src"]["R"]) + len(vis["src"]["L"])}
                out["vision_ms"] = ms
            steps3, out3, ms3 = _run_flip(payload, reg, None if stage == "all" else vis)
            out["nodes"].extend(steps3)
            out["outputs"].update(out3)
            out["flip_ms"] = ms3
        if stage == "nav":
            steps_n, out_n, msn = _run_nav(payload, reg)
            out["nodes"].extend(steps_n)
            out["outputs"].update(out_n)
            out["nav_ms"] = msn
        if MB is not None:
            b = MB.snapshot(with_value=False)
            out["memory_bus"] = {"scope": "inproc(8888)", "n": b["n"],
                                 "keys": sorted(b["entries"].keys()),
                                 "transports": {k: v.get("transport") for k, v in b["entries"].items()}}
        out["ms"] = round((time.time() - t0) * 1000, 1)
        out["ok"] = all(n.get("ok") for n in out["nodes"])
    except Exception as e:                                         # noqa: BLE001
        out["ok"] = False
        out["err"] = str(e)
        out["ms"] = round((time.time() - t0) * 1000, 1)
    with LOCK:
        _atomic_write(RUN_PATH, out)
    return out


def _topo_order(nodes, links):
    """按画布 links 拓扑排序 (Kahn); 环或缺失的按给定顺序追加。"""
    ids = list(dict.fromkeys(nodes))
    idset = set(ids)
    indeg = {n: 0 for n in ids}
    adj = {n: [] for n in ids}
    for l in (links or []):
        if not isinstance(l, dict):
            continue
        f = str(l.get("f") or l.get("from") or "")
        t = str(l.get("t") or l.get("to") or "")
        if f in idset and t in idset and f != t:
            adj[f].append(t)
            indeg[t] += 1
    q = [n for n in ids if indeg[n] == 0]
    out = []
    while q:
        n = q.pop(0)
        out.append(n)
        for m in adj[n]:
            indeg[m] -= 1
            if indeg[m] == 0:
                q.append(m)
    for n in ids:
        if n not in out:
            out.append(n)
    return out


def call_node_hook(node_id, inputs=None):
    """按 hook 记录对单个已启用节点求值一次 (service/function/db), 结果写入记忆总线。"""
    if MB is None:
        raise RuntimeError("space_memory_bus 不可用")
    with LOCK:
        _, flow_nodes, links = _load_flow()
        reg = _ensure_registry(flow_nodes)
        nid = str(node_id or "").strip()
        if nid not in reg:
            raise KeyError("节点不存在: %r" % node_id)
        entry = dict(reg[nid])
    if entry.get("state") not in ("enabled", "hooked"):
        raise ValueError("节点未启用 (state=%s): %s" % (entry.get("state"), nid))
    if inputs is None:
        inputs = MB.upstream_values(links, nid)
    ent = MB.call_hook(entry, nid, inputs=inputs)
    return {"ok": bool(ent.get("ok")), "node_id": nid, "name": entry.get("name"),
            "kind": entry.get("kind"), "bus": ent, "bus_n": MB.snapshot(with_value=False)["n"]}


def _exec_edges_from_bus(links, enabled):
    """从记忆总线 entries 的真实 inputs_from 读边, 只保留画布 links 上真实存在的边。"""
    labels = {}
    for l in (links or []):
        if not isinstance(l, dict):
            continue
        f = str(l.get("f") or "")
        t = str(l.get("t") or "")
        if f and t:
            labels.setdefault((f, t), l.get("label") or "数据流")
    edges = {}
    if MB is None:
        return edges
    snap = MB.snapshot(with_value=False)
    for nid, ent in (snap.get("entries") or {}).items():
        if nid not in enabled or not isinstance(ent, dict):
            continue
        for fid in (ent.get("inputs_from") or []):
            fid = str(fid)
            if fid in enabled and (fid, nid) in labels:
                edges[(fid, nid)] = labels[(fid, nid)]
    return edges


def run_hooked(payload=None):
    """统一执行器: 按画布 links 拓扑序遍历所有已启用节点, 每个节点从记忆总线取上游值,
    调 hook/service 并把结果写回 MB; 执行器同时记录真实 inputs_from 边到 EXEC_PATH,
    页面 active_flow 高亮直接读这份记录 (可视化与程序执行同源)。

    主链节点 (场景/YOLO/规划/IK/流形/翻转/放置/导航) 走其真实服务适配器; 其余启用节点
    (INTACT 链/SmolVLA/DiT/执行器/总调度等) 走通用 MB.call_hook(entry, nid, inputs=upstream)。
    """
    payload = payload if isinstance(payload, dict) else {}
    if MB is None:
        raise RuntimeError("space_memory_bus 不可用")
    with LOCK:
        _, flow_nodes, links = _load_flow()
        reg = _ensure_registry(flow_nodes)
    enabled = {nid for nid, e in reg.items()
               if isinstance(e, dict) and e.get("state") in ("enabled", "hooked")}
    enabled_order = [str(n.get("id")) for n in flow_nodes if str(n.get("id")) in enabled]
    order = [nid for nid in _topo_order(enabled_order, links) if nid in enabled]
    t0 = time.time()
    out = {"ok": True, "service": "/space/state-space/run_hooked",
           "ran_at": _now_iso(), "mode": "unified_hook_executor",
           "executor": {"order": order, "groups": [], "nodes_ran": [],
                        "edges": [], "semantics": [
                            "topo_order(enabled nodes, canvas links)",
                            "MB.upstream_values(links, nid) -> MB.call_hook(entry, nid, inputs)",
                            "MB.put(value, inputs_from) -> executor edges -> active_flow"]},
           "nodes": [], "outputs": {}, "errors": []}
    node_group = {
        "VEH.5.501": "vision", "VEH.5.252": "vision",
        "VEH.5.261": "load", "VEH.5.267": "load", "VEH.5.435": "load", "VEH.5.270": "load",
        "VEH.5.268": "flip", "VEH.5.422": "nav",
    }
    macros = {
        "vision": lambda: _run_vision(payload, reg),
        "load": lambda: _run_load(payload, reg, None),
        "flip": lambda: _run_flip(payload, reg, None),
        "nav": lambda: _run_nav({"action": "status"}, reg),
    }
    group_done = set()
    steps_by = {}
    all_edges = {}

    def _merge_edges():
        all_edges.update(_exec_edges_from_bus(links, enabled))

    try:
        for nid in order:
            grp = node_group.get(nid)
            if grp:
                if grp in group_done:
                    continue
                group_done.add(grp)
                if grp == "nav" and "VEH.5.422" not in enabled:
                    continue
                try:
                    steps, res, ms = macros[grp]()
                    out["executor"]["groups"].append({"group": grp, "ok": True, "ms": ms,
                                                      "nodes": [s.get("node_id") for s in (steps or [])]})
                    if isinstance(res, dict):
                        out["outputs"].update(res)
                    for s in (steps or []):
                        if isinstance(s, dict) and s.get("node_id"):
                            steps_by[str(s["node_id"])] = s
                except Exception as e:                             # noqa: BLE001
                    out["errors"].append("%s: %s: %s" % (grp, type(e).__name__, e))
                    out["executor"]["groups"].append({"group": grp, "ok": False,
                                                      "err": "%s: %s" % (type(e).__name__, e)})
                _merge_edges()
                continue
            try:
                entry = reg[nid]
                ups = MB.upstream_values(links, nid)
                # hook 可声明 consumes=[node_id...] (字段级路由契约): 只把真实消费的上游传进去并记账,
                # 未声明时保持节点级全量透传 (兼容历史 hook)
                cons = entry.get("consumes")
                if isinstance(cons, list):
                    keep = {str(x) for x in cons}
                    ups = {k: v for k, v in ups.items() if str(k) in keep}
                ent = MB.call_hook(entry, nid, inputs=ups)
                steps_by[nid] = {
                    "node_id": nid, "name": entry.get("name"), "kind": entry.get("kind"),
                    "target": entry.get("target") or entry.get("service"),
                    "transport": ent.get("transport"), "ok": ent.get("ok"),
                    "err": ent.get("err"), "ms": ent.get("ms"),
                    "age_s": ent.get("age_s"),
                    "inputs_from": ent.get("inputs_from") or [],
                }
                if not ent.get("ok"):
                    out["errors"].append("%s: %s" % (nid, ent.get("err")))
            except Exception as e:                                 # noqa: BLE001
                out["errors"].append("%s: %s: %s" % (nid, type(e).__name__, e))
                steps_by[nid] = {"node_id": nid, "name": reg.get(nid, {}).get("name"),
                                 "ok": False, "err": "%s: %s" % (type(e).__name__, e)}
            _merge_edges()

        out["nodes"] = [steps_by[nid] for nid in order if nid in steps_by]
        out["executor"]["nodes_ran"] = [s.get("node_id") for s in out["nodes"]]
        order_pos = {nid: i for i, nid in enumerate(order)}
        edges = [{"f": f, "t": t, "label": lab}
                 for (f, t), lab in sorted(all_edges.items(),
                                           key=lambda kv: (order_pos.get(kv[0][0], 999),
                                                           order_pos.get(kv[0][1], 999)))]
        out["executor"]["edges"] = edges
        b = MB.snapshot(with_value=False)
        out["bus"] = {"scope": "inproc", "n": b["n"], "seq": b["seq"],
                      "transports": {k: v.get("transport") for k, v in b["entries"].items()}}
        out["ok"] = bool(all(n.get("ok") for n in out["nodes"])) and not out["errors"]
        out["ms"] = round((time.time() - t0) * 1000, 1)
        rec = {"ok": out["ok"], "ran_at": out["ran_at"], "mode": out["mode"],
               "enabled_nodes": sorted(enabled), "order": order,
               "edges": edges, "nodes": out["nodes"], "errors": out["errors"],
               "ms": out["ms"]}
        with LOCK:
            _atomic_write(EXEC_PATH, rec)
    except Exception as e:                                         # noqa: BLE001
        out["ok"] = False
        out["err"] = str(e)
        out["errors"].append(str(e))
        out["ms"] = round((time.time() - t0) * 1000, 1)
    with LOCK:
        _atomic_write(RUN_PATH, out)
    return out


# ───────────────────────── 页面 ─────────────────────────
PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>状态空间工程服务</title>
<style>
:root{--bg:#f8fafc;--tx:#0f172a;--dim:#64748b;--line:#e2e8f0;--cy:#0b7f8b;--ok:#15803d;--warn:#b45309}
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif;color:var(--tx);background:var(--bg);display:flex;flex-direction:column}
header{display:flex;align-items:center;gap:12px;padding:10px 14px;border-bottom:1px solid var(--line);background:#fff;flex:0 0 auto}
h1{font-size:16px;margin:0;font-weight:600;white-space:nowrap}
.sub{font-size:12px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.chips{display:flex;gap:6px;margin-left:auto;flex-wrap:nowrap}
.chip{font-size:12px;padding:3px 8px;border:1px solid var(--line);border-radius:999px;background:#f8fafc;white-space:nowrap}
a.chip{color:#0b7f8b;border-color:#bae6fd;background:#f0f9ff;text-decoration:none}
a.chip:hover{background:#e0f2fe}
.chip.ok{color:var(--ok);border-color:#bbf7d0;background:#f0fdf4}
#toolbar{display:flex;align-items:center;gap:6px;padding:7px 14px;border-bottom:1px solid var(--line);background:#fff;flex:0 0 auto}
button{font:inherit;font-size:12px;padding:5px 9px;border:1px solid var(--line);background:#fff;border-radius:5px;cursor:pointer;color:var(--tx);white-space:nowrap}
button:hover{border-color:var(--cy);color:var(--cy)}
button.primary{background:var(--cy);border-color:var(--cy);color:#fff}
button.primary:hover{opacity:.9;color:#fff}
button:disabled{opacity:.45;cursor:default}
#msg{font-size:12px;color:var(--dim);margin-left:auto;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:45vw}
#main{flex:1;min-height:0;display:flex}
#view{flex:1;min-width:0;position:relative;overflow:hidden;background:#fbfdff;cursor:grab;touch-action:none}
#view.grabbing{cursor:grabbing}
svg{width:100%;height:100%;display:block;user-select:none}
.bgbox{fill:rgba(148,163,184,.07);stroke:rgba(148,163,184,.28);stroke-width:2;pointer-events:none}
.link{fill:none;stroke:#94a3b8;stroke-opacity:.30;stroke-width:2.4}
.link.dim-link{stroke:#94a3b8;stroke-opacity:.34;stroke-width:2.6;stroke-dasharray:8 6}
.link.active-link{stroke:#0b7f8b;stroke-opacity:1;stroke-width:7;filter:drop-shadow(0 0 5px rgba(11,127,139,.55))}
.node{cursor:pointer}
.node.dim-node{opacity:.68}
.node.dim-node:hover,.node.dim-node.sel{opacity:1}
.node rect.box{fill:#fff;stroke:#94a3b8;stroke-width:2.5}
.node.dim-node rect.box{fill:#f1f5f9;stroke:#94a3b8;stroke-width:3;stroke-dasharray:12 7}
.node.dim-node text.name{fill:#64748b}
.node.dim-node text.meta{fill:#64748b}
.node.dim-node .badge-bg{fill:#e2e8f0}
.node.dim-node .badge-tx{fill:#475569}
.node.hooked{opacity:1}
.node.hooked rect.box{fill:#ecfdf5;stroke:#0b7f8b;stroke-width:5}
.node.hooked text.name{fill:#065f46}
.node.hooked text.meta{fill:#0f766e}
.node:hover rect.box{stroke:#0b7f8b}
.node.sel rect.box{stroke:#0b7f8b;stroke-width:5}
.node text.name{font-size:30px;font-weight:600;fill:#0f172a;pointer-events:none;dominant-baseline:middle}
.node text.meta{font-size:21px;fill:#64748b;pointer-events:none}
.node .badge-bg{fill:#e2e8f0}
.node.hooked .badge-bg{fill:#dcfce7}
.node .badge-tx{font-size:20px;fill:#475569;font-weight:600;pointer-events:none}
.node.hooked .badge-tx{fill:#15803d}
#panel{width:320px;flex:0 0 320px;border-left:1px solid var(--line);background:#fff;overflow:auto;padding:12px}
.panel-h{font-size:11px;color:var(--dim);text-transform:uppercase;letter-spacing:.04em;margin:12px 0 5px}
.panel-h:first-child{margin-top:0}
#q,#inpSvc,#selKind,#selMethod,#inpNote,#inpTarget,#inpEp,#inpSql{width:100%;font:inherit;font-size:12px;padding:6px 7px;border:1px solid var(--line);border-radius:5px;background:#fff;color:var(--tx)}
#nodeList{margin-top:6px;border:1px solid var(--line);border-radius:6px;background:#fff;max-height:300px;overflow:auto;padding:3px}
.nrow{display:flex;align-items:stretch;gap:2px;border-radius:5px}
.nrow:hover{background:#f1f5f9}
.nrow.sel{background:#e0f2fe;box-shadow:inset 0 0 0 1px #7dd3fc}
.nmain{flex:1;min-width:0;text-align:left;border:0;background:transparent;padding:5px 5px 5px 7px;font:inherit;font-size:11.5px;color:var(--tx);cursor:pointer;display:block;white-space:normal}
.nmain:hover{color:var(--cy)}
.nmain1{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nmountline{font-size:10.5px;color:#0e7490;line-height:1.35;margin-top:2px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;word-break:break-word;white-space:normal;overflow-wrap:anywhere}
.nsub{flex:0 0 auto;margin:2px 2px 2px 0;padding:2px 5px;font-size:10.5px;border:1px solid var(--line);border-radius:4px;background:#f8fafc;color:#0b7f8b;cursor:pointer;white-space:nowrap}
.nsub:hover,.nsub.on{border-color:var(--cy);background:#ecfeff}
.nsub.has{border-color:#86efac;background:#f0fdf4;color:#15803d}
.nsubwrap{margin:2px 2px 6px 8px;border:1px solid #bae6fd;border-radius:6px;background:#f8fdff;padding:5px}
.msearch{width:100%;font:inherit;font-size:11px;padding:4px 6px;border:1px solid var(--line);border-radius:4px;background:#fff;color:var(--tx)}
.mlist{max-height:300px;overflow:auto;margin-top:4px}
.mgroup{font-size:10px;color:var(--dim);font-weight:700;margin:6px 2px 2px;letter-spacing:.02em}
.mitem{display:flex;align-items:flex-start;gap:4px;padding:3px 4px;border-radius:4px;cursor:pointer;line-height:1.35}
.mitem:hover{background:#e0f2fe}
.mitem.on{background:#ecfdf5}
.mchk{flex:0 0 auto;font-size:12px;line-height:1.35;color:#64748b}
.mitem.on .mchk{color:#15803d}
.mbody{flex:1;min-width:0}
.mid{font-family:ui-monospace,monospace;font-size:10px;color:#0369a1;word-break:break-all}
.mname{font-size:11.5px;color:var(--tx);word-break:break-word}
.mlbl{display:inline-block;font-size:9.5px;line-height:1.4;color:#0e7490;background:#cffafe;border:1px solid #a5f3fc;border-radius:8px;padding:0 4px;margin:2px 3px 0 0;white-space:nowrap}
.mmeta{font-size:10px;color:var(--dim);margin-top:1px;word-break:break-word}
.mempty{font-size:11px;color:var(--dim);padding:6px}
#mountChips{display:flex;flex-direction:column;gap:4px;margin-top:4px}
.mchip{display:flex;align-items:flex-start;gap:4px;font-size:11px;line-height:1.4;border:1px solid #a5f3fc;background:#ecfeff;border-radius:5px;padding:3px 5px;word-break:break-word}
.mchip b{font-family:ui-monospace,monospace;font-weight:700;color:#0369a1;font-size:10px}
.mrm{flex:0 0 auto;border:0;background:transparent;color:#64748b;cursor:pointer;font-size:12px;line-height:1;padding:0 2px}
.mrm:hover{color:#dc2626}
.mpop{position:fixed;z-index:9999;width:min(370px,calc(100vw - 24px));max-height:min(62vh,540px);overflow:auto;background:#fff;border:1px solid #a5f3fc;border-radius:10px;box-shadow:0 12px 32px rgba(15,23,42,.18);padding:10px 11px;font-size:12px;color:#334155}
.mpop-h{display:flex;align-items:flex-start;gap:8px;margin-bottom:4px}
.mpop-t{flex:1;min-width:0}
.mpop-title{font-size:13px;font-weight:700;color:#0f172a;line-height:1.35;word-break:break-word}
.mpop-sub{font-size:10.5px;color:#64748b;margin-top:2px}
.mpop-x{flex:0 0 auto;border:0;background:transparent;color:#64748b;cursor:pointer;font-size:16px;line-height:1;padding:0 2px}
.mpop-x:hover{color:#dc2626}
.mpop-list{display:flex;flex-direction:column;gap:5px;margin-top:4px}
.mpop-item{border:1px solid #a5f3fc;background:#f0fdff;border-radius:6px;padding:5px 7px;line-height:1.45;word-break:break-word}
.mpop-item .k{color:#64748b;font-size:10px;margin-right:2px}
.mpop-item b{font-family:ui-monospace,monospace;font-weight:700;color:#0369a1;font-size:10.5px}
.mpop-empty{color:#64748b;padding:8px 2px;line-height:1.5}
.mpop-foot{font-size:10.5px;color:#64748b;margin-top:7px;border-top:1px solid #e2e8f0;padding-top:6px}
#nodeInfo{font-size:12px;line-height:1.55;color:#334155;word-break:break-word}
#nodeInfo .k{color:var(--dim)}
#nodeInfo .nm{font-size:14px;font-weight:600;color:var(--tx);margin-bottom:4px}
#nodeInfo .badge{display:inline-block;font-size:11px;padding:1px 7px;border-radius:999px;background:#f1f5f9;color:#475569;border:1px solid var(--line);margin:2px 0}
#nodeInfo .badge.hooked{background:#dcfce7;color:#15803d;border-color:#bbf7d0}
.row{display:flex;gap:6px;margin-top:6px}
.row button{flex:1}
.hint{font-size:11px;color:var(--dim);margin-top:6px;line-height:1.45}
.hidden{display:none}
@media (max-width:860px){#panel{width:270px;flex-basis:270px}.sub{display:none}}
</style></head>
<body>
<header>
  <h1>状态空间工程服务</h1>
  <div class="chips">
    <span class="chip" id="cTotal">节点 —</span>
    <span class="chip" id="cSusp">挂起 —</span>
    <span class="chip ok" id="cHook">启用 —</span>
    <span class="chip" id="cMount">挂载 —</span>
    <span class="chip ok" id="cFlow" title="当前启用节点在代码中真实传递数据的连线 (来自 inputs_from / 链式传参)">真实连线 —</span>
    <a class="chip" href="/space/tray/scene_marvin_900_state" target="_blank" title="打开对应场景页: 调试策略模型与规则算法模型融合">融合调试场景</a>
  </div>
</header>
<div id="toolbar">
  <button id="bFit">适应画布</button>
  <button id="bResetLayout">重置布局</button>
  <button id="bSuspendAll">全部挂起</button>
  <button id="bRefresh">刷新</button>
  <span id="msg"></span>
</div>
<div id="main">
  <div id="view">
    <svg id="svg" xmlns="http://www.w3.org/2000/svg">
      <g id="world">
        <g id="bgs"></g>
        <g id="links"></g>
        <g id="nodes"></g>
      </g>
    </svg>
  </div>
  <aside id="panel">
    <div class="panel-h">节点</div>
    <input id="q" placeholder="搜索节点 / 挂载功能 ID / 名称">
    <div id="nodeList" role="listbox" aria-label="节点列表"><div class="hint" style="padding:6px">加载中…</div></div>
    <div class="hint">已挂载节点置顶并显示挂载功能；搜索可搜功能 ID/名称；点右侧「挂载」打开子菜单。</div>
    <div class="panel-h">当前节点</div>
    <div id="nodeInfo"><span class="hint">在画布上点节点，或从列表选一个。</span></div>
    <div class="panel-h">Hook 点 (服务 / 功能 / 数据库)</div>
    <select id="selKind" title="hook 类型">
      <option value="service">服务 · /space 路径</option>
      <option value="function">功能 · Python module:func</option>
      <option value="db">数据库 · sqlite 只读 SQL</option>
    </select>
    <input id="inpSvc" list="svcList" placeholder="/space/... (8888 space 路径)" style="margin-top:6px">
    <datalist id="svcList"></datalist>
    <input id="inpEp" placeholder="具体接口 (可选, 如 /space/plan/task_plan)" style="margin-top:6px">
    <input id="inpTarget" placeholder="功能 module:func / sqlite 路径" style="margin-top:6px">
    <input id="inpSql" placeholder="SQL (只读 SELECT, 仅数据库)" style="margin-top:6px">
    <div class="row">
      <select id="selMethod" title="HTTP 方法"><option value="GET">GET</option><option value="POST">POST</option></select>
      <button class="primary" id="bHook">挂钩</button>
      <button id="bUnhook">挂起</button>
    </div>
    <input id="inpNote" placeholder="备注 (可选)" style="margin-top:6px">
    <div class="hint">未启用节点=灰色「透传」节点，灰色虚线为透传连线（信号直通不断链）。hook 点三种: 服务 /space、功能 module:func、数据库只读 SQL。服务返回与功能/查询结果都写进<b>进程内记忆总线</b> (按 node_id 存, 带 ts/age/transport), 下游节点按画布 links 从总线取上游值。</div>
  </aside>
</div>
<script>
(() => {
  const $ = id => document.getElementById(id);
  const svg = $('svg'), view = $('view'), world = $('world'), gBgs = $('bgs'), gLinks = $('links'), gNodes = $('nodes');
  let DATA = {nodes: [], links: [], active_flow: {links: [], edges: []}}, BY = {}, SEL = null, viewState = {tx: 0, ty: 0, scale: 1};
  let drag = null, pan = null, moved = false, nodeEls = {};
  let svcList = [];
  let CAT = {groups: [], items: [], labels: []}, CAT_BY = {}, MOUNT_MAP = {};
  let MENU_OPEN = null, MENU_FILTER = '';

  function msg(s, t) { const el = $('msg'); el.textContent = s || ''; if (t) setTimeout(() => { if (el.textContent === s) el.textContent = ''; }, t); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
  async function getJSON(u) { const r = await fetch(u, {cache: 'no-store'}); const j = await r.json(); if (!r.ok || j.ok === false) throw new Error(j.err || ('HTTP ' + r.status)); return j; }
  async function postJSON(u, body) {
    const r = await fetch(u, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok || j.ok === false) throw new Error(j.err || j.detail || ('HTTP ' + r.status));
    return j;
  }

  function applyView() {
    world.setAttribute('transform', `translate(${viewState.tx},${viewState.ty}) scale(${viewState.scale})`);
  }
  function fit() {
    const ns = DATA.nodes || [];
    if (!ns.length) return;
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const n of ns) {
      const w = n.w || 280, h = n.h || 110;
      x0 = Math.min(x0, n.x); y0 = Math.min(y0, n.y);
      x1 = Math.max(x1, n.x + w); y1 = Math.max(y1, n.y + h);
    }
    const W = Math.max(100, view.clientWidth), H = Math.max(100, view.clientHeight);
    const pad = 40;
    const s = Math.min((W - pad * 2) / Math.max(1, x1 - x0), (H - pad * 2) / Math.max(1, y1 - y0));
    viewState.scale = Math.max(0.02, Math.min(2, s));
    viewState.tx = pad - x0 * viewState.scale + (W - pad * 2 - (x1 - x0) * viewState.scale) / 2;
    viewState.ty = pad - y0 * viewState.scale + (H - pad * 2 - (y1 - y0) * viewState.scale) / 2;
    applyView();
  }
  function centerNode(n) {
    const w = view.clientWidth, h = view.clientHeight;
    viewState.scale = Math.max(0.45, Math.min(1.1, 0.9));
    viewState.tx = w / 2 - (n.x + (n.w || 280) / 2) * viewState.scale;
    viewState.ty = h / 2 - (n.y + (n.h || 110) / 2) * viewState.scale;
    applyView();
  }

  function linkPath(l) {
    const a = BY[l.f], b = BY[l.t];
    if (!a || !b) return '';
    const ax = a.x + (a.w || 280) / 2, ay = a.y + (a.h || 110) / 2;
    const bx = b.x + (b.w || 280) / 2, by = b.y + (b.h || 110) / 2;
    const dx = bx - ax, dy = by - ay;
    const c1x = ax + dx * 0.5, c1y = ay + dy * 0.1;
    const c2x = bx - dx * 0.5, c2y = by - dy * 0.1;
    return `M${ax.toFixed(1)},${ay.toFixed(1)} C${c1x.toFixed(1)},${c1y.toFixed(1)} ${c2x.toFixed(1)},${c2y.toFixed(1)} ${bx.toFixed(1)},${by.toFixed(1)}`;
  }
  function renderScene() {
    BY = {}; for (const n of DATA.nodes) BY[n.id] = n;
    gBgs.innerHTML = ''; gLinks.innerHTML = ''; gNodes.innerHTML = ''; nodeEls = {};
    // 行背景
    for (const n of DATA.nodes) {
      if (n.type !== 'row_bg') continue;
      const r = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
      r.setAttribute('x', n.x); r.setAttribute('y', n.y);
      r.setAttribute('width', n.w || 280); r.setAttribute('height', n.h || 110);
      r.setAttribute('rx', 28); r.setAttribute('class', 'bgbox');
      gBgs.appendChild(r);
    }
    // 连线: 非真实数据流压暗当背景, 代码真实数据流高亮并后画盖在上面
    const activeIds = new Set((((DATA.active_flow || {}).links) || []).map(x => x && x.id).filter(Boolean));
    const linksOrdered = DATA.links.slice().sort((a, b) => (activeIds.has(a.id) ? 1 : 0) - (activeIds.has(b.id) ? 1 : 0));
    for (const l of linksOrdered) {
      const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      const on = activeIds.has(l.id);
      p.setAttribute('d', linkPath(l));
      p.setAttribute('class', 'link ' + (on ? 'active-link' : 'dim-link'));
      if (on) p.setAttribute('data-active', '1');
      gLinks.appendChild(p);
    }
    // 普通节点
    for (const n of DATA.nodes) {
      if (n.type === 'row_bg') continue;
      const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
      const isHooked = !!(n.hook && (n.hook.state === 'enabled' || n.hook.state === 'hooked'));
      g.setAttribute('class', 'node' + (n.id === SEL ? ' sel' : '') + (isHooked ? ' hooked' : ' dim-node pass-node'));
      g.setAttribute('transform', `translate(${n.x},${n.y})`);
      g.dataset.id = n.id;
      const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
      rect.setAttribute('class', 'box');
      const w = n.w || 280, h = n.h || 110;
      rect.setAttribute('width', w); rect.setAttribute('height', h); rect.setAttribute('rx', 14);
      g.appendChild(rect);
      const title = (n.icon && !String(n.name).includes(n.icon) ? n.icon + ' ' : '') + n.name;
      const t = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      t.setAttribute('class', 'name'); t.setAttribute('x', 16); t.setAttribute('y', 38);
      t.textContent = title.length > 22 ? title.slice(0, 21) + '…' : title;
      g.appendChild(t);
      const meta = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      meta.setAttribute('class', 'meta'); meta.setAttribute('x', 16); meta.setAttribute('y', 74);
      meta.textContent = n.id + ' · ' + (isHooked ? '启用' : '挂起·透传')
        + ((n.mounts && n.mounts.length) ? ' · 挂载' + n.mounts.length : '');
      g.appendChild(meta);
      // badge
      const bg = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
      bg.setAttribute('class', 'badge-bg'); bg.setAttribute('x', w - 86); bg.setAttribute('y', 10);
      bg.setAttribute('width', 74); bg.setAttribute('height', 28); bg.setAttribute('rx', 14);
      g.appendChild(bg);
      const bt = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      bt.setAttribute('class', 'badge-tx'); bt.setAttribute('x', w - 75); bt.setAttribute('y', 30);
      bt.textContent = isHooked ? '启用' : '透传';
      g.appendChild(bt);
      gNodes.appendChild(g);
      nodeEls[n.id] = g;
    }
    updateSummary();
  }
  function updateSummary() {
    const ns = DATA.nodes || [];
    const hooked = ns.filter(n => n.hook && (n.hook.state === 'enabled' || n.hook.state === 'hooked')).length;
    $('cTotal').textContent = `节点 ${ns.length}`;
    $('cSusp').textContent = `挂起 ${ns.length - hooked}`;
    $('cHook').textContent = `启用 ${hooked}`;
    const nmount = ns.reduce((a, n) => a + ((n.mounts && n.mounts.length) || 0), 0);
    const nmounted = ns.filter(n => n.mounts && n.mounts.length).length;
    $('cMount').textContent = `挂载 ${nmount}` + (nmounted ? ` · ${nmounted}节点` : '');
    const af = DATA.active_flow || {};
    const nAl = ((af.links) || []).length;
    $('cFlow').textContent = `真实连线 ${nAl}` + ((af.missing && af.missing.length) ? ` · 缺 ${af.missing.length}` : '');
  }

  function cssEsc(s) {
    if (window.CSS && CSS.escape) return CSS.escape(String(s));
    return String(s).replace(/(["\\])/g, '\\$1');
  }
  function nodeOrder(id) {
    const m = String(id || '').match(/(\d+)(?!.*\d)/);
    return m ? parseInt(m[1], 10) : 999999;
  }
  function nodeMounted(n) { return (n && n.mounts) ? n.mounts : []; }
  function nodeCmp(a, b) {
    const ma = nodeMounted(a).length ? 0 : 1;
    const mb = nodeMounted(b).length ? 0 : 1;
    if (ma !== mb) return ma - mb;
    return nodeOrder(a.id) - nodeOrder(b.id) || String(a.id).localeCompare(String(b.id), 'zh-CN');
  }
  function nodeMountText(n) {
    return nodeMounted(n).map(m => [m.id, m.name, (m.labels || []).map(l => l.id + ' ' + l.name).join(' ')].join(' ')).join(' ');
  }
  function nodeSearchText(n) {
    return (n.id + ' ' + n.name + ' ' + (n.layer || '') + ' ' + nodeMountText(n)).toLowerCase();
  }
  function renderList() {
    const q = ($('q').value || '').trim().toLowerCase();
    const box = $('nodeList');
    if (!box) return;
    const rows = DATA.nodes.filter(n => n.type !== 'row_bg').filter(n => {
      if (!q) return true;
      return nodeSearchText(n).includes(q);
    }).sort(nodeCmp);
    if (MENU_OPEN && !rows.some(n => n.id === MENU_OPEN)) MENU_OPEN = null;
    box.innerHTML = '';
    if (!rows.length) {
      box.innerHTML = '<div class="hint" style="padding:6px">无匹配节点</div>';
      return;
    }
    for (const n of rows) {
      const isOn = n.hook && (n.hook.state === 'enabled' || n.hook.state === 'hooked');
      const mcount = nodeMounted(n).length;
      const ms = nodeMounted(n);
      const row = document.createElement('div');
      row.className = 'nrow' + (n.id === SEL ? ' sel' : '');
      row.dataset.id = n.id;
      const main = document.createElement('button');
      main.type = 'button'; main.className = 'nmain';
      const line1 = document.createElement('div');
      line1.className = 'nmain1';
      line1.textContent = (isOn ? '● ' : '○ ') + n.id + ' · ' + n.name;
      main.appendChild(line1);
      if (ms.length) {
        const ml = document.createElement('div');
        ml.className = 'nmountline';
        ml.textContent = '↳ 挂载: ' + ms.map(m => m.name || m.id).join(' · ');
        main.appendChild(ml);
      }
      main.title = n.id + ' · ' + n.name
        + (ms.length ? '\n挂载: ' + ms.map(m => m.id + ' ' + m.name).join('\n') : '');
      main.onclick = () => selectNode(n.id, true);
      row.appendChild(main);
      const sb = document.createElement('button');
      sb.type = 'button';
      sb.className = 'nsub' + (MENU_OPEN === n.id ? ' on' : '') + (mcount ? ' has' : '');
      sb.textContent = (MENU_OPEN === n.id ? '收起' : ('挂载' + (mcount ? ' ' + mcount : ''))) + ' ▾';
      sb.title = '打开该节点的结构功能挂载子菜单';
      sb.onclick = (ev) => { ev.stopPropagation(); toggleSubmenu(n.id); };
      row.appendChild(sb);
      box.appendChild(row);
      if (MENU_OPEN === n.id) box.appendChild(buildSubmenu(n.id));
    }
  }
  function toggleSubmenu(id) {
    if (MENU_OPEN === id) {
      MENU_OPEN = null;
    } else {
      MENU_OPEN = id;
      MENU_FILTER = '';
      if (SEL !== id && BY[id]) selectNode(id, false);
    }
    renderList();
    const box = $('nodeList');
    const wrap = box && box.querySelector('.nsubwrap');
    if (wrap) wrap.scrollIntoView({block: 'nearest'});
    const inp = box && box.querySelector('.msearch');
    if (inp) inp.focus();
  }
  function buildSubmenu(nid) {
    const n = BY[nid] || {};
    const wrap = document.createElement('div');
    wrap.className = 'nsubwrap';
    const inp = document.createElement('input');
    inp.className = 'msearch';
    inp.placeholder = '筛选 ID / 名称 / label / 状态…';
    inp.value = MENU_FILTER || '';
    const list = document.createElement('div');
    list.className = 'mlist';
    function draw() {
      const f = (MENU_FILTER || '').trim().toLowerCase();
      const mounted = new Set(nodeMounted(n).map(x => x && x.key).filter(Boolean));
      list.innerHTML = '';
      let shown = 0;
      for (const g of (CAT.groups || [])) {
        const its = (g.items || []).filter(it => {
          if (!f) return true;
          const hay = [it.id, it.name, it.kind_label, it.status,
            (it.labels || []).map(x => x.id + ' ' + x.name).join(' '), it.desc].join(' ').toLowerCase();
          return hay.includes(f);
        });
        if (!its.length) continue;
        const gh = document.createElement('div');
        gh.className = 'mgroup';
        gh.textContent = g.title;
        list.appendChild(gh);
        for (const it of its) {
          shown++;
          const on = mounted.has(it.key);
          const row = document.createElement('div');
          row.className = 'mitem' + (on ? ' on' : '');
          row.dataset.key = it.key;
          row.title = it.desc || it.name;
          const labels = (it.labels || []).map(l => '<span class="mlbl">' + esc(l.id) + ' ' + esc(l.name) + '</span>').join('');
          row.innerHTML = '<span class="mchk">' + (on ? '☑' : '☐') + '</span>'
            + '<div class="mbody"><div class="mid">' + esc(it.id) + '</div>'
            + '<div class="mname">' + esc(it.name) + '</div>'
            + labels
            + (it.status ? '<div class="mmeta">' + esc(it.status) + '</div>' : '')
            + '</div>';
          row.onclick = () => toggleMount(nid, it.key);
          list.appendChild(row);
        }
      }
      if (!shown) list.innerHTML = '<div class="mempty">没有匹配的结构条目</div>';
    }
    inp.oninput = () => { MENU_FILTER = inp.value; draw(); };
    wrap.appendChild(inp);
    wrap.appendChild(list);
    const foot = document.createElement('div');
    foot.className = 'hint'; foot.style.marginTop = '4px';
    foot.textContent = '勾选即保存；再点取消。挂载不改 hook 启用状态。';
    wrap.appendChild(foot);
    draw();
    return wrap;
  }
  async function toggleMount(nid, key) {
    if (!nid || !key) return;
    try {
      const r = await postJSON('/space/state-space/mount', {node_id: nid, key: key, op: 'toggle'});
      const n = BY[nid];
      if (n) {
        n.mounts = r.mounted || [];
        n.mount_count = n.mounts.length;
      }
      renderList();
      renderScene();
      if (SEL === nid) renderPanel();
      const wrap = document.querySelector('#nodeList .nsubwrap');
      if (wrap) wrap.scrollIntoView({block: 'nearest'});
      msg((n && n.mount_count ? '已挂载 ' : '已取消挂载 ') + key + ' @ ' + nid, 1800);
    } catch (e) { msg('挂载失败: ' + e.message, 5000); }
  }
  function renderPanel() {
    const box = $('nodeInfo');
    if (!SEL || !BY[SEL]) {
      box.innerHTML = '<span class="hint">在画布上点节点，或从列表选一个。</span>';
      $('bHook').disabled = true; $('bUnhook').disabled = true;
      return;
    }
    const n = BY[SEL], hk = n.hook || {};
    const on = (hk.state === 'enabled' || hk.state === 'hooked');
    const mounts = n.mounts || [];
    const mountRows = mounts.map(m => '<div class="mchip"><span><span class="k">' + esc(m.kind_label || '') + '</span> <b>' + esc(m.id) + '</b> ' + esc(m.name || '')
      + (m.labels || []).map(l => '<span class="mlbl">' + esc(l.id) + ' ' + esc(l.name) + '</span>').join('')
      + '</span><button type="button" class="mrm" data-key="' + esc(m.key) + '" title="取消挂载">×</button></div>').join('');
    box.innerHTML = `
      <div class="nm">${esc((n.icon && !String(n.name).includes(n.icon)) ? n.icon + ' ' + n.name : n.name)}</div>
      <span class="badge ${on ? 'hooked' : ''}">${on ? '启用' : '挂起 → 透传'}</span>
      <div><span class="k">ID</span> ${esc(n.id)}</div>
      <div><span class="k">类型</span> ${esc(n.type)}${n.layer ? ' · <span class="k">层</span> ' + esc(n.layer) : ''}</div>
      ${on ? '<div><span class="k">实现</span> hook · ' + esc(hk.hook_kind || 'service') + '</div>' : ''}
      ${n.desc ? `<div style="margin-top:5px"><span class="k">说明</span> ${esc(n.desc)}</div>` : ''}
      ${on ? `<div style="margin-top:5px"><span class="k">服务</span> ${esc(hk.service || '')} <span class="k">(${esc(hk.method || 'GET')})</span></div>
              ${hk.target ? `<div><span class="k">目标</span> ${esc(hk.target)}</div>` : ''}
              ${hk.endpoint ? `<div><span class="k">接口</span> ${esc(hk.endpoint)}</div>` : ''}
              <div><span class="k">挂钩时间</span> ${esc(hk.hooked_at || '')}</div>
              ${hk.note ? `<div><span class="k">备注</span> ${esc(hk.note)}</div>` : ''}` : ''}
      <div class="panel-h" style="margin-top:10px">结构挂载 (${mounts.length})</div>
      ${mounts.length ? `<div id="mountChips">${mountRows}</div>`
        : '<div class="hint">未挂载；点上方节点列表条目右侧「挂载 ▾」打开该条目的子菜单。</div>'}`;
    $('inpSvc').value = on ? (hk.service || '') : ($('inpSvc').value || '');
    $('selKind').value = on ? (hk.hook_kind || 'service') : 'service';
    $('inpEp').value = on ? (hk.endpoint || '') : '';
    $('inpTarget').value = on ? (hk.target || '') : '';
    $('inpSql').value = (on && hk.hook_kind === 'db' && hk.body && hk.body.sql) ? hk.body.sql : '';
    $('selMethod').value = on ? (hk.method || 'GET') : 'GET';
    $('inpNote').value = on ? (hk.note || '') : '';
    $('bUnhook').disabled = !on;
    $('bHook').disabled = false;
  }
  function selectNode(id, focus) {
    if (!BY[id]) return;
    SEL = id;
    document.querySelectorAll('#nodeList .nrow.sel').forEach(el => el.classList.remove('sel'));
    const nr = document.querySelector('#nodeList .nrow[data-id="' + cssEsc(id) + '"]');
    if (nr) {
      nr.classList.add('sel');
      if (focus) nr.scrollIntoView({block: 'nearest'});
    }
    document.querySelectorAll('.node.sel').forEach(el => el.classList.remove('sel'));
    if (nodeEls[id]) nodeEls[id].classList.add('sel');
    renderPanel();
    if (focus) centerNode(BY[id]);
  }

  // 画布拖拽/缩放
  function pt(ev) {
    const r = svg.getBoundingClientRect();
    return {x: ev.clientX - r.left, y: ev.clientY - r.top};
  }
  function isActiveNode(n) {
    return !!(n && n.hook && (n.hook.state === 'enabled' || n.hook.state === 'hooked'));
  }
  let mountPop = null;
  function closeMountPopup() {
    if (mountPop) { mountPop.remove(); mountPop = null; }
    const old = document.getElementById('mountPop');
    if (old) old.remove();
  }
  function openMountPopup(nid, ev) {
    closeMountPopup();
    const n = BY[nid];
    if (!n || !isActiveNode(n)) return;
    const ms = n.mounts || [];
    const pop = document.createElement('div');
    pop.id = 'mountPop';
    pop.className = 'mpop';
    const title = (n.icon && !String(n.name).includes(n.icon) ? n.icon + ' ' : '') + n.name;
    const rows = ms.length ? ms.map(m => {
      const lbls = (m.labels || []).map(l => '<span class="mlbl">' + esc(l.id) + ' ' + esc(l.name) + '</span>').join('');
      return '<div class="mpop-item"><div><span class="k">' + esc(m.kind_label || m.kind || '') + '</span> <b>' + esc(m.id) + '</b> ' + esc(m.name || '')
        + '</div>' + (lbls ? '<div>' + lbls + '</div>' : '') + '</div>';
    }).join('') : '<div class="mpop-empty">该节点尚未挂载功能 / 服务</div>';
    pop.innerHTML = '<div class="mpop-h"><div class="mpop-t"><div class="mpop-title">' + esc(title) + '</div>'
      + '<div class="mpop-sub">' + esc(n.id) + ' · 已挂载 ' + ms.length + ' 项</div></div>'
      + '<button type="button" class="mpop-x" title="关闭">×</button></div>'
      + '<div class="mpop-list">' + rows + '</div>'
      + '<div class="mpop-foot">点击节点右侧「挂载」可修改；Esc 关闭</div>';
    pop.addEventListener('pointerdown', e => e.stopPropagation());
    pop.addEventListener('click', e => e.stopPropagation());
    pop.querySelector('.mpop-x').onclick = e => { e.stopPropagation(); closeMountPopup(); };
    document.body.appendChild(pop);
    mountPop = pop;
    const pad = 10;
    const r = pop.getBoundingClientRect();
    let x = (ev ? ev.clientX : window.innerWidth / 2) + 16;
    let y = (ev ? ev.clientY : window.innerHeight / 2) + 16;
    if (x + r.width > window.innerWidth - pad) x = Math.max(pad, window.innerWidth - r.width - pad);
    if (y + r.height > window.innerHeight - pad) y = Math.max(pad, window.innerHeight - r.height - pad);
    pop.style.left = x + 'px';
    pop.style.top = y + 'px';
  }
  document.addEventListener('pointerdown', ev => {
    if (mountPop && !mountPop.contains(ev.target)) closeMountPopup();
  }, true);
  document.addEventListener('keydown', ev => {
    if (ev.key === 'Escape') closeMountPopup();
  });
  svg.addEventListener('pointerdown', ev => {
    if (ev.target.closest && ev.target.closest('.node')) return;
    const p = pt(ev);
    pan = {sx: p.x, sy: p.y, tx: viewState.tx, ty: viewState.ty};
    view.classList.add('grabbing');
    svg.setPointerCapture && svg.setPointerCapture(ev.pointerId);
  });
  svg.addEventListener('pointermove', ev => {
    if (pan) {
      const p = pt(ev);
      viewState.tx = pan.tx + (p.x - pan.sx);
      viewState.ty = pan.ty + (p.y - pan.sy);
      applyView();
      return;
    }
    if (drag) {
      const p = pt(ev);
      const dx = (p.x - drag.sx) / viewState.scale, dy = (p.y - drag.sy) / viewState.scale;
      if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
      const n = BY[drag.id];
      const nx = drag.nx + dx, ny = drag.ny + dy;
      if (nodeEls[drag.id]) nodeEls[drag.id].setAttribute('transform', `translate(${nx},${ny})`);
      drag.cx = nx; drag.cy = ny;
    }
  });
  svg.addEventListener('pointerup', ev => {
    if (pan) { pan = null; view.classList.remove('grabbing'); return; }
    if (drag) {
      const d = drag; drag = null;
      if (moved && d.cx != null) {
        const n = BY[d.id];
        n.x = Math.round(d.cx); n.y = Math.round(d.cy);
        postJSON('/space/state-space/layout', {node_id: d.id, x: n.x, y: n.y}).catch(e => msg('布局保存失败: ' + e.message, 4000));
        renderScene();
        selectNode(d.id, false);
      } else {
        selectNode(d.id, false);
        if (d.btn === 0) openMountPopup(d.id, ev);
      }
      moved = false;
    }
  });
  svg.addEventListener('pointercancel', () => { pan = null; drag = null; moved = false; view.classList.remove('grabbing'); });
  gNodes.addEventListener('pointerdown', ev => {
    const g = ev.target.closest && ev.target.closest('.node');
    if (!g) return;
    ev.stopPropagation();
    if (ev.button !== 0) return;
    const id = g.dataset.id, n = BY[id];
    if (!n) return;
    const p = pt(ev);
    drag = {id, btn: ev.button, sx: p.x, sy: p.y, nx: n.x, ny: n.y, cx: n.x, cy: n.y};
    moved = false;
    selectNode(id, false);
    svg.setPointerCapture && svg.setPointerCapture(ev.pointerId);
  });
  view.addEventListener('wheel', ev => {
    ev.preventDefault();
    const p = pt(ev);
    const old = viewState.scale;
    const z = ev.deltaY < 0 ? 1.15 : 1 / 1.15;
    const ns = Math.max(0.02, Math.min(3, old * z));
    const wx = (p.x - viewState.tx) / old, wy = (p.y - viewState.ty) / old;
    viewState.scale = ns;
    viewState.tx = p.x - wx * ns;
    viewState.ty = p.y - wy * ns;
    applyView();
  }, {passive: false});

  $('q').addEventListener('input', renderList);
  $('nodeInfo').addEventListener('click', ev => {
    const b = ev.target.closest && ev.target.closest('.mrm');
    if (!b || !SEL) return;
    toggleMount(SEL, b.dataset.key);
  });
  $('bFit').onclick = fit;
  $('bResetLayout').onclick = async () => {
    try { await postJSON('/space/state-space/layout/reset', {}); await load(); msg('布局已重置为画布真源', 2500); }
    catch (e) { msg('重置布局失败: ' + e.message, 5000); }
  };
  $('bSuspendAll').onclick = async () => {
    try { await postJSON('/space/state-space/suspend_all', {}); await load(); msg('全部节点已挂起', 2500); }
    catch (e) { msg('全部挂起失败: ' + e.message, 5000); }
  };
  $('bRefresh').onclick = () => load().then(() => msg('已刷新', 1500)).catch(e => msg('刷新失败: ' + e.message, 5000));
  $('bHook').onclick = async () => {
    if (!SEL) return;
    const kind = $('selKind').value || 'service';
    const payload = {node_id: SEL, kind, method: $('selMethod').value, note: $('inpNote').value};
    if (kind === 'service') {
      const service = ($('inpSvc').value || '').trim();
      if (!service) return msg('先填 /space/... 服务路径', 3000);
      payload.service = service;
      const ep = ($('inpEp').value || '').trim();
      if (ep) payload.endpoint = ep;
    } else if (kind === 'function') {
      const target = ($('inpTarget').value || '').trim();
      if (!target) return msg('先填功能 module:func', 3000);
      payload.target = target;
    } else {
      const db = ($('inpTarget').value || '').trim();
      const sql = ($('inpSql').value || '').trim();
      if (!sql) return msg('先填只读 SQL (SELECT)', 3000);
      payload.db = db || 'data/database/zmax/zmax_engineering.db';
      payload.sql = sql;
    }
    try {
      const r = await postJSON('/space/state-space/hook', payload);
      BY[SEL].hook = r.hook;
      renderScene(); selectNode(SEL, false);
      msg('启用: ' + SEL + ' (' + kind + ')', 3000);
    } catch (e) { msg('挂钩失败: ' + e.message, 6000); }
  };
  $('bUnhook').onclick = async () => {
    if (!SEL) return;
    try {
      const r = await postJSON('/space/state-space/unhook', {node_id: SEL});
      BY[SEL].hook = r.hook;
      renderScene(); selectNode(SEL, false);
      msg('已挂起: ' + SEL, 2500);
    } catch (e) { msg('挂起失败: ' + e.message, 5000); }
  };

  async function loadServices() {
    try {
      const j = await getJSON('/space/state-space/services.json');
      svcList = j.services || [];
      const dl = $('svcList'); dl.innerHTML = '';
      for (const s of svcList) {
        const o = document.createElement('option');
        o.value = s.page;
        o.label = s.name.length > 28 ? s.name.slice(0, 27) + '…' : s.name;
        dl.appendChild(o);
      }
    } catch (e) { msg('服务清单加载失败: ' + e.message, 5000); }
  }
  async function loadCatalog() {
    try {
      const j = await getJSON('/space/state-space/mount_catalog.json');
      CAT = j || {groups: [], items: []};
      CAT_BY = {};
      for (const it of (CAT.items || [])) CAT_BY[it.key] = it;
      MOUNT_MAP = {};
      for (const n of (DATA.nodes || [])) {
        if (n.mounts && n.mounts.length) MOUNT_MAP[n.id] = n.mounts;
      }
    } catch (e) { msg('结构挂载目录加载失败: ' + e.message, 6000); }
  }
  async function load() {
    const j = await getJSON('/space/state-space/nodes.json');
    DATA = {nodes: j.nodes || [], links: j.links || [], active_flow: j.active_flow || {links: [], edges: []}};
    const keepView = DATA.nodes.length && viewState.scale !== 1;
    renderScene(); renderList(); renderPanel();
    if (!keepView) fit();
  }
  Promise.all([loadServices(), loadCatalog()]).then(() => load()).catch(e => msg('加载失败: ' + e.message, 8000));
  window.addEventListener('resize', () => { /* 保持当前视图 */ });
})();
</script>
</body></html>
"""


def page_bytes():
    return PAGE.encode("utf-8")


def fusion_log_payload(limit=50):
    """读取 scene_marvin_900_state 页上报的策略+规则融合调试记录（jsonl 尾部）。"""
    try:
        lim = max(1, min(500, int(limit or 50)))
    except Exception:
        lim = 50
    recs = []
    if os.path.isfile(FUSION_LOG_PATH):
        try:
            with open(FUSION_LOG_PATH, encoding="utf-8") as fh:
                lines = fh.readlines()
            for ln in lines:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    rec = json.loads(ln)
                except Exception:
                    rec = {"raw": ln}
                # 只认状态空间后端 runtime 写出的记录；前端旧页/本地调试记录不进入正式口径
                if isinstance(rec, dict) and rec.get("source") == "space-state-space-runtime":
                    recs.append(rec)
            recs = recs[-lim:]
        except Exception as e:
            return {"ok": False, "err": str(e), "records": [], "path": FUSION_LOG_PATH}
    return {"ok": True, "path": FUSION_LOG_PATH, "count": len(recs), "records": recs}


def append_fusion_log(body):
    rec = dict(body) if isinstance(body, dict) else {"value": body}
    if rec.get("source") != "space-state-space-runtime":
        return {"ok": False, "rejected": "only space-state-space-runtime records are accepted"}
    rec.setdefault("ts", int(time.time() * 1000))
    rec.setdefault("iso", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    try:
        os.makedirs(os.path.dirname(FUSION_LOG_PATH), exist_ok=True)
        with open(FUSION_LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        # 防止无限增长: 超过 4000 行时裁到最近 2000 行
        try:
            with open(FUSION_LOG_PATH, encoding="utf-8") as fh:
                n = sum(1 for _ in fh)
            if n > 4000:
                with open(FUSION_LOG_PATH, encoding="utf-8") as fh:
                    tail = fh.readlines()[-2000:]
                tmp = FUSION_LOG_PATH + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    fh.writelines(tail)
                os.replace(tmp, FUSION_LOG_PATH)
        except Exception:
            pass
        return {"ok": True, "saved": True, "path": FUSION_LOG_PATH, "ts": rec.get("ts"),
                "decision": rec.get("decision"), "session": rec.get("session")}
    except Exception as e:
        return {"ok": False, "err": str(e)}


def dispatch_get(sub):
    """给 space_server 的 GET 分发。sub 形如 /status /nodes.json ..."""
    s = (sub or "").split("?")[0].rstrip("/").lower()
    if s == "/scene900" or s.startswith("/scene900/"):
        import scene900_merged_service as _S9
        return _S9.dispatch_get(s[len("/scene900"):] or "/")
    if s in ("", "/", "/page", "/index.html"):
        return 200, page_bytes(), "text/html; charset=utf-8"
    if s in ("/status", "/status.json", "/health", "/api/status"):
        return 200, status_payload()
    if s in ("/nodes", "/nodes.json", "/api/nodes"):
        return 200, nodes_payload()
    if s in ("/hooks", "/hooks.json", "/api/hooks"):
        return 200, hooks_payload()
    if s in ("/services", "/services.json", "/api/services"):
        return 200, services_payload()
    if s in ("/mount_catalog", "/mount_catalog.json", "/structure.json", "/api/mount_catalog"):
        return 200, _mount_catalog(force=("fresh=1" in (sub or "")))
    if s in ("/mounts", "/mounts.json", "/node_mounts", "/api/mounts"):
        return 200, mounts_payload()
    if s in ("/frames", "/frames.json", "/api/frames"):
        return 200, frames_status()
    if s in ("/run/last", "/run/last.json", "/last_run.json"):
        if os.path.isfile(RUN_PATH):
            return 200, json.load(open(RUN_PATH, encoding="utf-8"))
        return 200, {"ok": True, "have_run": False}
    if s in ("/runtime", "/runtime.json", "/runtime/status", "/scene-runtime", "/scene-runtime.json"):
        import space_scene_runtime as RT
        return 200, RT.status_payload()
    if s in ("/fusion_log", "/fusion_log.json", "/fusion", "/api/fusion_log"):
        qs = parse_qs(urlparse(sub or "").query)
        lim = (qs.get("limit") or ["50"])[0]
        return 200, fusion_log_payload(int(lim) if str(lim).isdigit() else 50)
    if s in ("/bus", "/bus.json", "/memory_bus", "/api/bus"):
        if MB is None:
            return 200, {"ok": False, "err": "space_memory_bus 不可用", "entries": {}}
        return 200, MB.snapshot(with_value=False)
    return 404, {"ok": False, "err": "state-space: unknown GET %s" % sub}


def dispatch_post(sub, body):
    s = (sub or "").split("?")[0].rstrip("/").lower()
    if not isinstance(body, dict):
        body = {}
    if s == "/scene900" or s.startswith("/scene900/"):
        import scene900_merged_service as _S9
        return _S9.dispatch_post(s[len("/scene900"):] or "/", body)
    if s in ("/hook", "/api/hook"):
        return 200, hook_node(body.get("node_id"), body.get("service"),
                              body.get("method") or "GET", body.get("body"), body.get("note") or "",
                              kind=body.get("kind"), target=body.get("target"),
                              endpoint=body.get("endpoint"), db=body.get("db"), sql=body.get("sql"))
    if s in ("/unhook", "/api/unhook"):
        return 200, unhook_node(body.get("node_id"))
    if s in ("/mount", "/node_mount", "/mounts", "/api/mount"):
        return 200, mount_node(body.get("node_id"),
                               body.get("key") or body.get("item_key") or body.get("id"),
                               body.get("op") or "toggle")
    if s in ("/unmount", "/node_unmount", "/api/unmount"):
        return 200, mount_node(body.get("node_id"),
                               body.get("key") or body.get("item_key") or body.get("id"),
                               "remove")
    if s in ("/bus/call", "/api/bus/call", "/run_node"):
        return 200, call_node_hook(body.get("node_id"), body.get("inputs"))
    if s in ("/bus/clear", "/api/bus/clear"):
        return 200, MB.clear(body.get("node_id")) if MB is not None else {"ok": False}
    if s in ("/bus/values", "/api/bus/values"):
        if MB is None:
            return 200, {"ok": False, "err": "space_memory_bus 不可用"}
        nid = str(body.get("node_id") or "").strip()
        ent = MB.get(nid, with_value=True, max_chars=int(body.get("max_chars") or 6000))
        if ent is None:
            return 404, {"ok": False, "err": "记忆总线没有该节点: %s" % nid}
        return 200, {"ok": True, "entry": ent}
    if s in ("/run_hooked", "/api/run_hooked"):
        return 200, run_hooked(body)
    if s in ("/suspend_all", "/suspend-all", "/api/suspend_all"):
        return 200, suspend_all()
    if s in ("/layout", "/api/layout"):
        return 200, set_layout(body.get("node_id"), body.get("x"), body.get("y"))
    if s in ("/layout/reset", "/layout_reset", "/api/layout/reset"):
        return 200, reset_layout()
    if s in ("/vision_frames", "/frames", "/api/vision_frames"):
        return 200, save_frames(body)
    if s in ("/run", "/api/run"):
        return 200, run_pipeline(body)
    if s in ("/fusion_log", "/fusion_log.json", "/fusion", "/api/fusion_log"):
        return 200, append_fusion_log(body)
    if s in ("/runtime/action", "/runtime/run_action", "/scene-runtime/action"):
        import space_scene_runtime as RT
        return 200, RT.run_action(body.get("action") or body.get("stage") or "scene_state", body)
    if s in ("/runtime/flow", "/runtime/start", "/scene-runtime/flow"):
        import space_scene_runtime as RT
        return 200, RT.start_flow(body)
    if s in ("/runtime/stop", "/scene-runtime/stop"):
        import space_scene_runtime as RT
        return 200, RT.stop_flow(body)
    if s in ("/runtime/trigger", "/trigger", "/scene-runtime/trigger"):
        import space_scene_runtime as RT
        return 200, RT.trigger(body)
    if s in ("/runtime/student/start", "/runtime/student/run"):
        import space_scene_runtime as RT
        return 200, RT.start_student(body)
    if s in ("/runtime/student/stop",):
        import space_scene_runtime as RT
        return 200, RT.stop_student(body)
    return 404, {"ok": False, "err": "state-space: unknown POST %s" % sub}


if __name__ == "__main__":
    import sys
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "status").lower()
    if cmd == "status":
        print(json.dumps(status_payload(), ensure_ascii=False, indent=1))
    elif cmd == "nodes":
        out = nodes_payload()
        print(json.dumps({"ok": out["ok"], "n_nodes": out["n_nodes"], "hooks": out["hooks"]}, ensure_ascii=False, indent=1))
    elif cmd == "hooks":
        print(json.dumps(hooks_payload(), ensure_ascii=False, indent=1)[:4000])
    else:
        print("usage: space_state_space_service.py [status|nodes|hooks]")

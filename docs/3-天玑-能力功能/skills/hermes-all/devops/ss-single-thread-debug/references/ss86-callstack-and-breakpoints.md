# 86 节点单步：嵌套钩子链 + 断点面板写入

两份可直接照抄的实现。路径以 `/home/ubuntu/zmax` 为例。

## 1. 嵌套钩子链（callstack 看得到 86 层）

```python
# tools/ss_backend_run.py
import sys, json, os, time

REPO = "/home/ubuntu/zmax"
sys.path[:0] = [os.path.join(REPO, "src"), REPO]

CANVAS = os.path.join(REPO, "data/database/zmax/sources/canvas/state_space_obs.json")


def load_nodes():
    d = json.load(open(CANVAS, encoding="utf-8"))
    nodes = [n for n in d["nodes"] if n.get("type") != "row_bg"]
    by = {n["id"]: n for n in nodes}
    return [by[i] for i in d["exec"]["order"] if i in by], d


def hook_name(i, node):
    raw = str(node.get("name") or node.get("id") or "")
    # 只允许 ASCII 字母数字 / _ / CJK 汉字；⑥（、·、- 都会让标识符语法炸
    keep = "".join(c if ((c.isascii() and c.isalnum()) or c == "_"
                         or "\u4e00" <= c <= "\u9fff") else "_" for c in raw)
    return "node_%02d_%s" % (i, keep.strip("_")[:16] or "node")


def build_chain(seq, step):
    """node_01_x(i) → _step(1) → node_02_y(i) → _step(2) → … → node_NN_z(i)"""
    ns, n = {"_step": step}, len(seq)
    for i in range(n, 0, -1):                       # 逆序定义, 调用时解析名字
        body = ("    _step(i)\n    return %s(i + 1)\n" % hook_name(i + 1, seq[i])
                if i < n else "    _step(i)\n    return i\n")
        exec("def %s(i):\n%s" % (hook_name(i, seq[i - 1]), body), ns)
    return ns[hook_name(1, seq[0])]


def depth_now():
    d, f = 0, sys._getframe(0)
    while f is not None:
        d, f = d + 1, f.f_back
    return d
```

验收：末节点处 `print("🧱 调用栈深度: %d 层" % depth_now())`，86 节点应得 **91**（86 钩子 + main + 入口 + 模块帧）。

## 2. 断点写进 VSCode 面板（state.vscdb）

```python
import json, os, shutil, sqlite3, time, uuid

DB = ("/home/ubuntu/.config/Code/User/workspaceStorage/"
      "<workspace-hash>/state.vscdb")     # 目录里 workspace.json 含项目路径

# 节点 → 实现位置。必须用 engineering.registry 的那个 registry；
# middleware/nodes/impl/shared_runtime.py 里的 NODE_LOGIC 是空 dict（导错就 0 命中）
from lerobot.engineering.registry import NODE_LOGIC as NL   # {match, fn, doc, module, file, line}

def norm(s):
    return "".join(c for c in str(s) if c.isalnum() or "\u4e00" <= c <= "\u9fff")

bps = []
for i, nid in enumerate(order, 1):        # order = 画布 exec.order
    name = str(by[nid].get("name") or "")
    best, score = None, 0
    for k, v in NL.items():
        f, ln = v.get("file"), v.get("line")
        if not f or not ln:
            continue
        for lb in [k] + list(v.get("match") or []) + [str(v.get("doc") or "")]:
            L = norm(lb)
            if not L:
                continue
            s = len(L) if L in norm(name) else (len(norm(name)) if norm(name) in L else 0)
            if s > score:
                best, score = (os.path.abspath(f), int(ln)), s
    if not best:
        continue                          # 外部位置节点(tools/)映射不上属正常
    bps.append({"id": str(uuid.uuid4()),
                "enabled": i == len(order),          # 只启用最后一个节点
                "location": {"uri": {"$mid": 1, "path": best[0], "scheme": "file"},
                             "range": {"start": {"line": best[1] - 1, "character": 0},
                                       "end": {"line": best[1] - 1, "character": 0}}}})

shutil.copy2(DB, DB + ".bak_" + time.strftime("%H%M%S"))
c = sqlite3.connect(DB)
c.execute("insert or replace into ItemTable(key,value) values(?,?)",
          ("debug.breakpoint", json.dumps(bps)))
c.commit(); c.close()
```

要点：

- `line` 是 **0-based**（源码行号 −1），差一行就会绑到相邻语句
- 写完必须 `Ctrl+Shift+P → Developer: Reload Window`，VSCode 才重读库
- 想全部启用就把 `enabled` 设 `True`；想只留一条就 `i == len(order)`
- 想要“清掉所有断点”：写 `[]` 到同一个 key（不要删行，删了 VSCode 会以为没同步过）

## 3. 自主进化循环（N 推理 + 1 训练）

`tools/ss_evolve_loop.py` 的结构（复用上面的 `build_chain`）：

```python
import ss_backend_run as BE                # 复用 load_nodes / build_chain / _depth_now
seq, _ = BE.load_nodes()
step = make_step(seq)                      # 每节点：ss_hl 高亮 → 停留 → 运动护栏 → execute_node_logic
chain = BE.build_chain(seq, step)

for cyc in range(cycles):
    for k in range(infer_rounds):          # 默认 10 轮
        chain(1)                           # 每轮完整 86 层
    run_train(prod_data, train_args)       # 1 轮训练：真调训练脚本，记录 rc/耗时/日志尾
```

- 训练脚本/参数走 env：`SS_TRAIN_SCRIPT`、`SS_TRAIN_ARGS`、`SS_TRAIN_TIMEOUT_S`（默认 7200s）
- 每周期落 `reports/evolve_loop/<ts>/cycle_NNN.json`
- 短超时（如 120s）下训练必然报 FAIL，这是**超时**不是脚本坏 —— 如实报，不要改口径

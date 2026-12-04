# 画布节点↔代码: 覆盖率口径与执行顺序

用于回答「这 100 个点都有代码对应吗」「(框架代码)先跑再跑节点, 这样可以吗」。

## 0. 先拆数量, 别把画布项当节点

画布 `nodes` 含 `type=row_bg` 的**行背景条**(只画标题和底板, 没有代码)。
执行器显式过滤它们:

```python
# tools/gui/simulink_module.py::_exec_topological
order = [nid for nid in self._topo_sort()
         if self._by_id(nid).get("type") != "row_bg"]
```

⇒ 一张 100 项的图是 **85 个功能节点 + 15 条行背景**; 行背景不是「这一层的框架代码」,
层的框架是各层节点的 impl + 引擎 pipeline。要「每层有框架代码」就得给每层加一个真 impl 的
层容器节点(本层准入/门控/编排), 不要指望 row_bg。

## 1. 审计命令 (必须先在进程里 import library)

```bash
env -u PYTHONPATH <venv>/bin/python -c "
import sys, json; sys.path.insert(0,'src')
from lerobot.engineering.nodes import library   # ← 触发 _reg, 否则 NODE_LOGIC 不全
from lerobot.engineering import registry as R
print('NODE_LOGIC', len(R.NODE_LOGIC))
d = json.load(open('data/database/zmax/sources/canvas/state_space_obs.json'))
fn = [n for n in d['nodes'] if n.get('type') != 'row_bg']
miss = [n for n in fn if not R.match_node(n.get('name') or '')]
print(len(fn), '节点 · 命中', len(fn)-len(miss), '· 未命中', len(miss))
for n in miss: print('  ', n['id'], n['name'][:40])
"
```

🔴 **不 import library 就量覆盖率 = 假数**: 只 import `registry` 时 `NODE_LOGIC` 注册不全,
同一次测量会给出 24/85、82/85、83/85 三个不同答案。先看 `NODE_LOGIC` 条数(满注册 160+),
条数不对就是没加载, 不是「代码没实现」。

## 2. 两套口径不要混着报

| 口径 | 来源 | 含义 |
|---|---|---|
| 按 key | `src/lerobot/middleware/nodes/impl/impl_manifest.json` (~66 条) | 运行时拿 key 调 impl 的函数 |
| 按节点名 | `registry.match_node()` 关键字最长匹配 | 画布节点名能不能落到一个 key |

画布节点的 `id` 与 impl key **多数不同名**(实测 85 节点里 id 直接命中 key 的只有 20+),
所以「id 不在 manifest 里」不能当没实现; 反过来「命中」也要再看那个 key 的 file/func 是否真存在。

## 3. 未命中 = 断链, 不许当已实现

两种断链要分开报:
- **只有文档注册** `library._reg(key, [别名], 说明…)` 但 `impl_manifest` 里没这条, 也没 `impl/<key>.py`
  ⇒ 画布上有节点、运行时无函数可调。
- impl 文件存在但 `match_node` 匹配不上(名字带 `·`/括号/emoji 变体)
  ⇒ 同上效果: 这一拍不会真跑。补匹配别名比补实现便宜, 先修别名。

## 4. 执行顺序: 拓扑序, 不是行号序

- 执行入口 `_topo_sort()` 按连线依赖排序; 实测起点是 **L5 数据层/数据源 → L5 大模型层**,
  终点是 **L1 验证层 → L1 可视化层** ⇒ 数据自顶(L5)向下(L1)流。
- 因此「先跑 L1~L5 框架代码, 再跑 85 个节点」会把验证/可视化跑在感知决策之前, 拿到的只能是空信号 ——
  不能按视觉行号或层号强排。
- 可以说、也只能说的是: **一拍内按拓扑序串行**(550B 下可配 `ZMAX_SINGLE_THREAD=1`, 由 compute_mode 写),
  拍与拍之间由 `ss_engine_loop --hz N` 节拍。

验证拓扑序(只读, 不动画布):

```python
import json, collections
d = json.load(open('data/database/zmax/sources/canvas/state_space_obs.json'))
nodes = {n['id']: n for n in d['nodes']}
indeg = collections.Counter(); adj = collections.defaultdict(list)
for l in d['links']:
    if l['f'] in nodes and l['t'] in nodes:
        adj[l['f']].append(l['t']); indeg[l['t']] += 1
q = [i for i in nodes if indeg[i] == 0]; order = []
while q:
    q.sort(key=lambda i: (nodes[i].get('y', 0), nodes[i].get('x', 0)))
    n = q.pop(0); order.append(n)
    for m in adj[n]:
        indeg[m] -= 1
        if indeg[m] == 0: q.append(m)
print([nodes[i]['name'][:16] for i in order[:6]], '…', [nodes[i]['name'][:16] for i in order[-3:]])
```

## 5. 回答口径 (照抄即可)

三项分开报, 不要合成一句「都实现了」:
1. 数量拆分: 100 项 = 85 节点 + 15 行背景(行背景无代码, 执行器跳过)。
2. 覆盖率: 85 里 N 个能落到 impl, 未命中的逐个列 id + 名字, 并注明是「无实现」还是「匹配不上」。
3. 顺序: 拓扑序(实测起点 L5 · 终点 L1), 拍内串行; 行序/层序不能当执行序。

## 6. 一键逐节点统计 (tools/node_census.py)

被问「统计一下所有逻辑节点」别手写脚本, 跑现成的(输出汇总表 + `reports/node_census_<ts>.json` 明细):

```bash
env -u PYTHONPATH <venv>/bin/python tools/node_census.py
```

每行给: 层带 / 节点数 / registry 命中 / 有源码 / 孤岛, 每个节点再给 入度/出度 + `params.source`。
`params.source` 存在 ≠ 能跑, 所以「registry 命中」与「源码存在」分开两列, 不要合成一个百分比。

基线 (86 节点/245 连线段):
```
registry 命中 84/86 (98%) · 有源码 86/86 · 零连线孤岛 0
未命中 2 个 (长期缺口): ssdata (📦 数据源, 有 data.py 但匹配不上) · ss_moe (只有 stage_moe_backbone.py 构建脚本)
按层: L5数据 6 · L5大模型 15 · L4记忆 2 · L4专家 21 · L3记忆 1 · L3高级 3 · L2记忆 2 · L2基础 28 · L1验证 1 · L1可视化 7
枢纽: 出度 ssdata 17 / ss_mem_l2 13 / sslimit 12 / ssskill 10; 入度 sssched 15 / n_moveit 12 / ssphys 9
端口: 纯入口(入 0) 4 个 = 数据/真机/记忆源; 纯出口(出 0) 5 个 = 可视化/验证终端
```
下一次如果数字对不上, 先看是不是新增/删了节点, 再怀疑 registry —— 差异只应在 `ssdata`/`ss_moe` 这两个上复现。

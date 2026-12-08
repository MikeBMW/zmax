# 画布节点编号 (VEH.5.xx) 与单线程执行顺序

两类需求常一起出现: 「给节点重编 ID, 一眼看出顺序」+「单线程从 01 跑到 86」。
编号不是装饰 —— 它会被写成执行顺序表, 所以先决定口径再动手。

## 1. 编号口径先问清: 层内序号 还是 全局顺序

- 层内序号 `VEH.5.<层><nn>` (L5→`VEH.5.501`, L4→`VEH.5.401`): 读得出层级, 但**不知道谁先跑**,
  每层都从 01 起 ⇒ 同号不同节点。
- 全局顺序 `VEH.5.01 … VEH.5.86`: 后两位就是执行次序, 能直接当单线程调度表。
- 两种都能做, 但用户说要「从节点01 到 节点86 依次运行」时就只能用全局口径; 已经按层编过再改全局,
  不要重排位置, 只按 `(行带 y, 节点 y, 节点 x)` 重算序号即可 (位置不变, 编号变)。
- 分工: 层信息由行带名 (`L5 数据层`…) 承载, 编号只承载顺序, 不要试图在两位数里塞层+序号。

## 2. 改 id 的安全边界 (能做, 但必须留原 id)

- 运行时取实现是 **name → `registry.match_node(name)`**, 不是 id; `levels.py` 也是先把 id 映射成 name 再匹配。
  ⇒ 改 `nodes[].id` 只要**显示名一个字不改**, 执行链不受影响。
- 但 id 同时还被当键用: `params.src_engine`、`zmax_data/ss_live/*.json` 产物名、middleware 侧
  `NODE_ID`(DDS 话题 `ss.node.<id>.<port>`)、历史脚本/测试里的字面 id。所以:
  ① 原 id 写进 `params.orig_id` ② 另存 `data/database/zmax/node_id_map.json` (map + reverse 双向)
  ③ 只改 `nodes[].id` 与 `links[].f/t`, 不改 `name`、不改 `params.src_engine`。
- 改完立刻证明没断: `engineering_db.py build/check` 全绿 + `flows.load_canvas()` 无校验问题 +
  `tools/node_census.py` 的 registry 命中数**与改名前相同** (86 节点里 84 命中, 缺的仍是 ssdata / ss_moe 那两个老缺口)。
- 脚本幂等: 入口先判断「所有非 row_bg 节点 id 是否已是目标前缀」, 是就退出, 避免二次编号把 01 编成 02。

## 3. 编号算法 (顺序就是画布阅读顺序)

```python
rows  = [n for n in d['nodes'] if n.get('type') == 'row_bg']
funcs = [n for n in d['nodes'] if n.get('type') != 'row_bg']
def band_y(n):                      # 行带归属按中心点, 不是左上角
    cx, cy = n['x'] + n.get('w', 280) / 2, n['y'] + n.get('h', 110) / 2
    for r in rows:
        if r['x'] <= cx <= r['x'] + r['w'] and r['y'] <= cy <= r['y'] + r['h']:
            return r['y']
    return n['y']                   # 游离节点退化成自身 y (先归位, 见 canvas-grid-layout.md)
order = sorted(funcs, key=lambda n: (band_y(n), n['y'], n['x']))
ids   = ['VEH.5.%02d' % i for i in range(1, len(order) + 1)]
```

- 断言: 新 id 无重复、旧 id 无重复; 行带 id 不动 (row_bg 不编号)。
- 排序按 `(行带 y, 节点 y, x)` 出来的效果是「层从 L5 往下, 层内从上到下、从左到右」——
  它与数据流方向一致 (画布最上面是 L5 数据源, 最下面是 L1 可视化)。
- 副作用要如实说: 技能节点是斜着排的, 按位置排序会出现 `01→07→02→08` 这种交错;
  想要技能连续 (SK01…SK13) 就得单独成段重排位置, 属于另一件事, 别偷偷混进编号里。

## 4. 执行顺序写进画布, 执行器照着跑

画布顶层加一段 (与 `nodes` / `links` 同级):

```json
"exec": {"mode": "sequential", "seq": 1,
         "rule": "VEH.5.01→86 = 从上到下/从左到右, 单线程序号即执行顺序",
         "order": ["VEH.5.01", "…", "VEH.5.86"]}
```

- `load_flow()` 里读入 `self._exec_order` (缺字段 → 空列表, 不影响老画布)。
- `_topo_sort()` 开头优先返回 exec.order:

```python
_seq = getattr(self, "_exec_order", None)
if _seq and _os_mod.environ.get("ZMAX_EXEC_SEQ", "1") != "0":
    _ids = {n["id"] for n in self.nodes}
    _ord = [i for i in _seq if i in _ids]
    _ord += [n["id"] for n in self.nodes if n["id"] not in _ord]   # 新加节点自动补尾
    return _ord
```

- 回退开关 `ZMAX_EXEC_SEQ=0` ⇒ 回到拓扑序; 这条回退必须实测, 才能证明两条路真的不同
  (实测拓扑首 5 是 `01,05,14,31,51`, 与编号序不同)。
- 执行器取 order 后仍要过滤 `type != 'row_bg'`, 行带永不执行。

## 5. 顺序执行的物理语义: 环边读上一拍

图里有大 SCC, 顺序执行不可能全正向。开工/收尾都把这个数报出来:

```python
pos  = {nid: i for i, nid in enumerate(order)}
back = [(l['f'], l['t']) for l in d['links']
        if pos.get(l['f'], -1) >= 0 and pos.get(l['t'], -1) >= 0 and pos[l['f']] > pos[l['t']]]
# 实测 63/245 是反馈边 (源排在目标之后) ⇒ 这些边读上一拍的值, 是环的必然, 不是漏跑
```

- 用户要「严格按 01→86 依次运行」时答: 顺序就是编号, 反馈边按上一拍取值; 不要声称顺序执行等于拓扑正确。
- 「节点内部也不起线程」是另一个开关: `ZMAX_SINGLE_THREAD=1` (节点内同步执行, 日志会打 `🔓 单线程闸`)。
  这个环境变量会改产线跑法, 不要擅自写进共用启动脚本, 交付时给命令行让用户自己开。

## 6. 编号要在画布上看得见

节点卡只画 name, 不画 id ⇒ 必须补一个角标, 否则用户读不到顺序:

```python
if t != "row_bg":
    try:
        _nid = str(self.node.get("id") or "")
        if _nid:
            painter.setFont(_node_mono(NODE_SUB_PT))
            _nw = painter.fontMetrics().horizontalAdvance(_nid) + 10
            _nr = QRectF(4.0, 3.0, _nw, 15.0)
            painter.setPen(Qt.NoPen); painter.setBrush(QBrush(QColor(0, 0, 0, 175)))
            painter.drawRoundedRect(_nr, 3, 3)
            painter.setPen(QColor("#9aa4b2") if _CUR_THEME == "dark" else QColor("#4a4a4a"))
            painter.drawText(_nr, Qt.AlignCenter, _nid)
    except Exception:
        pass            # 徽标画失败绝不能连累节点本体
```

- 位置: 左上角 `(4,3)`, 右上角被「◉ 核心」金徽章占着。
- `tools/gui/simulink_module.py` 与 `tools/simulink_module.py` 是**两份拷贝**, paint 与执行器改动都要同时打,
  然后 `python3 -m py_compile` 两个文件。只改一份 = 一半界面/一半执行器按新逻辑。

## 7. 验证 (无 GUI 也能证明执行器按编号跑)

headless 环境 `import simulink_module` 会在 Qt/WebEngine 初始化处直接崩 (无 traceback), 不要因此以为代码错。
用 AST 把方法抠出来单独跑真画布:

```python
import ast, json, os
src  = open('tools/gui/simulink_module.py', encoding='utf-8').read()
fn   = [f for c in ast.parse(src).body if getattr(c, 'name', '') == 'SimulinkModule'
          for f in c.body if getattr(f, 'name', '') == '_topo_sort'][0]
g    = {'_os_mod': os}
exec(compile(ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[])), '<topo>', 'exec'), g)
d    = json.load(open('data/database/zmax/sources/canvas/state_space_obs.json', encoding='utf-8'))
class Fake:  # 只要 nodes / links / _exec_order 三个属性
    nodes, links, _exec_order = d['nodes'], d['links'], d['exec']['order']
order = [i for i in g['_topo_sort'](Fake()) if {n['id']: n for n in d['nodes']}[i].get('type') != 'row_bg']
assert order == d['exec']['order']      # 86/86 逐位一致
```

收尾四件: `engineering_db.py build` + `check` 全绿 · `load_canvas()` 无校验问题 · 两机画布 `md5sum` 同值 ·
对侧 proj 的 canvas 段整段重写 (只 cp 画布文件不够, 「打开总工程」会用存档把旧布局写回来)。
找 slot / 坐标两边差几十 px 时直接整文件 cp 过去, 别手工改单侧坐标 (见 canvas-grid-layout.md §9)。

## 8. 报数口径 (用户一定会追问「不是 85 个么」)

数字会有三段变化, 每次都要能一条链讲清: 加节点 (85→86)、合行 (画布项 101→96, 节点数不变)、
编号 (不变)。回答格式: `画布 96 项 = 86 功能节点 + 10 行背景 · 245 连线`, 再给变化链。
只说一个总数 (96 或 86) 都会被当成没对上。

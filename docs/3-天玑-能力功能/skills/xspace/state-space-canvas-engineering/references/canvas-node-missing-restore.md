# 节点在代码里、画布上没有：判定与恢复

症状：`middleware/nodes/_index.py` 注册了节点、`engineering/nodes/library.py` 有 `node_*` 逻辑、外部实现文件也在，
但画布 `state_space_obs.json` 的 nodes/links 里 grep 不到它；而文档/旧 arch_map 里还画着它的连线。
⇒ 节点曾在画布上，被后来某次画布整理（导入/合并/精简）删了。**引擎自检照样全绿**，因为画布根本不执行它 ——
这是「模型没被真实链路每帧调用」最隐蔽的一种。

## 判定三步（目标机上跑，全只读）

```bash
python3 -c "import json;d=json.load(open('data/database/zmax/sources/canvas/state_space_obs.json'));\
print(len(d['nodes']),len(d['links']),'<节点id>' in str(d))"      # ① 当前画布有没有
grep -l '<节点id>' data/database/zmax/sources/canvas/*.bak_*        # ② 哪几个快照里有（取最新那个当模板）
python3 -c "import sqlite3;c=sqlite3.connect('data/database/zmax/zmax_engineering.db');\
print([r[0] for r in c.execute(\"select name from canvas_nodes where name like '%<关键字>%'\")])"
```

- ② 的命中快照里能直接拿到节点定义与连线（当模板）；找不到任何快照 ⇒ 不是被删，是从来没上过画布。
- ③ 说明库也缺 —— 库是画布的派生，不是反证。

## 恢复：先用仓库自带的接线脚本，别手写 JSON

```bash
ls tools/wire_*.py      # 例: tools/wire_mani10_canvas.py —— 幂等、写盘前自动 .bak_wire_<ts>、同时改 LIVE 与 FLOW
cp -a data/database/zmax/sources/canvas/state_space_obs.json /tmp/canvas_pre_wire_$(date +%H%M%S).json
python3 tools/wire_mani10_canvas.py
```

- 输出「+N 节点 +M 连线」即成功。LIVE 与 FLOW 是软链同源，脚本会对同一 inode 写两次 ⇒ 多一份备份，无副作用。
- 手工插 JSON 只在没有脚本时做，且必须自己查坐标重叠（两个节点落同一点，用户打开就说「画布被我改坏了」）。

## 写完必须 rebuild + recheck（假 drift 的坑）

```bash
python3 tools/engineering_db.py build && python3 tools/engineering_db.py check
```

- 若 check 报 `❌ drift ['canvas']` 而紧接着重跑一次就全绿：那是「写盘与 build 同一秒」的竞态，**不是真漂移** —— 重跑一次为证，不要回滚。
- 功能点计数会跟着变（实测 82→84），⑦b「每个功能点有 做什么/阻塞点/状态」立刻红 —— 这是真红，去补描述。

## 功能点描述只能写进唯一依据

`data/database/zmax/function_notes.json` 的 `notes_by_name[<画布节点名>] = {name, work, pain, state}`（`fn_id` 由 build 生成，别手填）。

- 🔴 直接 `UPDATE functions SET note_work=...` 会在下次 build 被冲掉（build 是 DROP TABLE 重建）—— 库里写看着绿，rebuild 后全丢。
- 描述只能从代码 docstring + 自检实测数字提炼，禁「赋能/全面提升」这类词；没有数字就写「未测」。

## 验收：真跑节点，不是只 import

```bash
env -u PYTHONPATH <带依赖的 venv>/bin/python -c "
import sys;sys.path.insert(0,'src')
from lerobot.engineering.nodes import library as L
print(L.node_<name>({'in1':{'value':{...}}}))"     # 出数值 + zmax_data/ss_live/<node>_live.json mtime 变新
```

- 节点逻辑在 `library.py`，`_index.py` 只做注册；用系统 python 常缺 hf 等依赖 ⇒ 报 import 失败是解释器不对，不是节点坏了（换 gsxpu/训练 venv）。
- 「画布里有这个节点」不算恢复：必须有一次数值输出 + 一次落盘。

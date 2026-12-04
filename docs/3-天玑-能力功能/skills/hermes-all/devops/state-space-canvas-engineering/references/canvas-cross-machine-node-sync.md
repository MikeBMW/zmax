# 画布加节点/加连线 —— 跨机同步与三指纹验收

适用: 新节点(如 ss_mani11)要同时落到 550A(本机 550A/550B 同一份画布) 与 550C。
目标: 两台画布节点集合、几何、连线逐条一致; 工程库判据全绿; 「打开总工程」不会回填掉新节点。

## 顺序

1. **写幂等 adder 脚本**, 不手改 JSON。脚本要求:
   - `--dry` 先跑: 打印将加/已存在的节点与连线, 有位置冲突就非 0 退出。
   - 位置冲突检查**必须跳过 `type == "row_bg"`** —— 行背景横跨整行, 任何位置都会报冲突, 不跳过就永远加不进去。
   - 已存在(`id` 在 `nodes` 里)直接返回, 重复跑安全。
   - 老节点没有 `inputs/outputs` 端口表、老连线没有 `id` 字段: 连线用 `(f, f_port, t, t_port)` 四元组当 key。
2. **本机先跑** `--dry` → 真跑 → `tools/engineering_db.py build && check`。
3. **对面机不要 scp 覆盖 library.py**: 两机 `library.py`/`engine_gate.py` 的 md5 常年不同(局部改动/版本差), 整文件覆盖会吃掉对面改动。做法: 把 adder 和一个只做文本 patch 的脚本 scp 过去, 在对面自己仓库跑, 用 `grep -c ss_mani11` 校验命中数 == 1。
4. **两台各跑同一 adder**(用各自仓库的 canvas 路径), 不互相拷画布文件。

## 三指纹验收(两台必须相等)

```python
geo = sorted((n["id"], n["x"], n["y"], n.get("w"), n.get("h")) for n in d["nodes"])
lnk = sorted((l["f"], l.get("f_port"), l["t"], l.get("t_port")) for l in d["links"])
md5(str(geo)) · md5(str(lnk)) · len(nodes)/len(links) · 项数(=功能节点+行背景)
```

再跑一次 `flows.load_canvas()` 确认「校验问题: 无」。

## 四个必须一起改的落点

画布 JSON(见 SKILL.md 的四处实体文件) + `zmax_space.proj` + `reports/projects/*.zmaxproj` + `function_notes.json`。
**漏掉工程存档 ⇒ 点「打开总工程」时按快照回填, 新节点当场消失**; 漏掉 `function_notes.json` ⇒ `engineering_db check` 报 `fn_notes 85/86` 红。
`function_notes.json` 的键 = 节点 `name` 全串(含 emoji), 值结构与同层其它节点同构(`note_work` 等)。

## 收尾必须做的两件事

- **跑一次节点函数**(不经 GUI): `node_ss_xxx({...})` → 返回 `ok` 且 `src_engine` 正确; 顺带确认 `zmax_data/ss_live/xxx_live.json` 落盘。
- **比对两台 live JSON 的键集合**: 一处少写一个字段(如 `C_yuan`)不会报错, 但页面/下游会静默读空 —— 这类不一致只能靠 dump 键集合发现。

## 别做

- 不要在加节点的同一次改动里顺手重排布局: 坐标一动, 验收对象就从「新节点接对了吗」变成「整图为什么变乱」, 前面的验证全部作废。
- 不要用 `scp` 把本机画布推到对面: 对面若有本机没有的节点会被丢。

# 跨机画布合并: 只加不删, 两侧逐条相等

用于「A 机器画布有这两个节点, B 机器没有, 要同样的连线逻辑」。

## 0. 先数清楚到底是几份画布

画布是**每棵代码树一份文件**, 不是每个产品档一份。550A / 550B 是同一棵树上的两种算力用法
(档位只是 dev_profile 不同) ⇒ **同一个画布文件**; 只有另一台机器(intel 侧)那棵树是第二份。
拿档位名去凑三份, 会去找根本不存在的东西。

**代码树同步不带 data/**: 版本同步客户端(`zmax_sync_client.py --apply`) 按约定只覆盖代码/文档/配置模板,
永远不碰 `data/`、`*.db`、`models/`。所以「升到新版本」和「画布/工程库/function_notes 是新的」是两件事 ——
同步完 `update_checker` 已是新号而画布仍旧份, 不是同步失败。画布、`zmax_engineering.db`、
`data/database/zmax/function_notes.json` 都要单独对档(本文件 §2、§3)。

```bash
# 画布入口是软链, 先取真身; 两个软链指同一实体 ⇒ 改一次两处生效
readlink -f <tree>/flows/state_space_obs.json
# 常见双软链: flows/… 与 src/lerobot/engineering/flows/… → data/database/zmax/sources/canvas/state_space_obs.json
```

## 1. 差集怎么算 (不要用 md5 判相等)

两侧布局坐标、缩进、参数注释常常本来就不同 ⇒ md5 必然不等, 但拓扑可以完全相同; 反过来也一样。

只比两个集合:

```python
nodes = {n["id"] for n in d["nodes"]}
links = {(l["f"], l.get("f_port"), l["t"], l.get("t_port")) for l in d["links"]}
```

- 差集里出现的线, 先确认两端节点在目标树上都存在; 端点不存在说明那条线不属于本次合并(或节点要一起补)。
- 把两侧互有的差都列出来一并补(例: 对方还多了两根与本次无关的线), 否则「同样逻辑」下次还得再合一次。

## 2. 合并规则 (脚本 `tools/canvas_union.py`; 技能自带一份 `scripts/canvas_union.py` 可直接拷到没这工具的车)

- 节点按 `id` 合并; 已存在的保留**本地原件**(布局/参数以本地为准)。
- 连线按四元组 `(f, f_port, t, t_port)` 建键, `id` 只作参考。
- **老图里大量连线没有 `id`** —— 一张 240 线的图里有 21 根只有 f/f_port/t/t_port/label。
  以 id 为主键的合并/校验会直接 `KeyError`。
- **一个输出口扇出多根线是合法的**(例: `ssdata.out1` 同时喂 13 个节点) ⇒
  校验**不许**断言 `(f, f_port)` 唯一; 唯一性只针对「同源同口同目标」的重复边。
- 只加不删 —— 删除必须人工点名。
- 写盘前备份 `<file>.bak_merge_<ts>`; 写完回读四项: JSON 可解析 · 节点 id 唯一 · 悬空连线 0 · 重复边 0。

## 3. 合并后三件必做 (少一件就是没做完)

### 3.1 工程库 drift
改画布 ⇒ `engineering_db.py check` 必报 `drift ['canvas']`。
先 `cp -p` 备份 DB, 再 `build`, 再 `check` 到全绿; **params 只许增不许减**
(减 = 源不全, 用备份回滚, 别交差)。

### 3.2 功能点描述 (最容易漏)
`functions.note_work` 来自 `data/database/zmax/function_notes.json` 的 `notes_by_name`, **按节点名取**。
新加的节点没有描述 ⇒ 判据 ⑦b 报 `77/85`, 而 ⑥ 漂移是全绿的, 很容易误判成别的问题。
修法: 把对侧机器同名的 notes 条目**只补缺的**并进本地(不覆盖本地已有的), 再 build。

### 3.3 让界面真的换图
GUI 启动时把画布读进内存, 而**没有 `QFileSystemWatcher`** ⇒ 文件改了窗口不变。
必须让用户(或点名授权)走「画布 → 📂 加载 JSON…」(Ctrl+Shift+L) 或重开控制台。
报告里把这一步写成「需要用户动作」, 别写成已完成。

### 3.4 总工程存档必须一起改 (否则一次点击就把合并抹掉)
「打开总工程」是**集成式回填: 把存档里的 canvas 段写回画布文件**, 不是只读加载。
合并后存档若还是旧快照, 用户下一次点它就是一次静默回退(实测 100 节点 → 98)。

```python
# 对每个存档: 换 canvas 段 + 重算指纹, 否则 drift ['project'] 又红
for p in ["data/database/zmax/zmax_space.proj"] + glob("reports/projects/*.zmaxproj"):
    d = json.load(open(p))
    d["canvas"] = merged                      # 合并后的整段
    d["canvas_fingerprint"]["stats"] = {"nodes": len(merged["nodes"]), "links": len(merged["links"])}
    d["canvas_fingerprint"]["md5"] = md5(合并版)
    json.dump(d, open(p, "w"), ensure_ascii=False, indent=1)   # 先备份 .bak_merge_<ts>
```

- 存档不止一份: 默认工程 `data/database/zmax/zmax_space.proj` **和** `reports/projects/*.zmaxproj`
  (旧的在 reports 下), 两侧机器(4060 / intel)各有一份 ⇒ 逐台逐份刷。
- 存档刷新后 `engineering_db.py check` 会新报 `drift ['project','canvas']` ⇒ 再 build 一次到全绿。

### 3.5 关窗口是安全的, 但停进程要用 SIGKILL
`closeEvent` 的「退出自动更新默认工程」走 `canvas_status()` → `flows.load_canvas()`,
**读的是磁盘画布**, 不是内存 ⇒ 正常关窗不会回退画布。
反过来: 要阻止一次自动写档(例如窗口里还是旧图), 用 `kill -9` 跳过 closeEvent, 别用能触发关闭流程的方式。

### 3.6 改行名 / 层次标签 = 三处同改

画布的层次是 `type=row_bg` 的行背景条(名字就画在条上), 但它不是唯一落点:

| 落点 | 不改的后果 |
|---|---|
| 画布 `row_bg` 的 `name` + `params.desc` | 画布上还是旧标签 |
| `sources/config/platform/zmax_platform.json` 的 `subsystems[].rows` | 建库按「· 后缀」把声明行对到画布行, 对不上 ⇒ 该行功能点掉出统计(⑤b 数变小) |
| 工程存档 canvas 段 | 用户点「打开总工程」把旧行名写回来 |

改完 `build` + `check` 全绿, `functions` 条数必须不变(行只是改名, 不是删行)。

命名风格沿用已有行: `<图标> L<n> <层名> · <说明>`(底 L1 验证/可视化 → 顶 L5 大模型/数据),
图标与「·」后缀都保留 —— 换风格会一眼看出不是同一套。层号只加在缺号的层上(L2/L3/L4 本来就有)。

### 3.7 停/起控制台: SIGKILL 停, 后台起, 等 8 秒再截图

- 停: `kill -9 <pid>` —— 跳过 closeEvent 的「退出自动更新默认工程」。窗口里若是旧图, 走正常关闭会把旧图刷回存档。
- 起: `terminal(command="cd <tree>/tools/gui && exec bash launch_studio.sh", background=true)`;
  终端工具会拒 nohup/setsid/disown 包装(前台命令返回 error), 不要套壳。
- 窗口约 8 秒才出现(启动计时写在 /tmp/studio_launch.log), 过早截图会报「没有窗口」;
  起来后用 `xdotool search --onlyvisible --name XSpace` 找窗, `ffmpeg -f x11grab -window_id 0x…` 截图,
  核对左上角 `Z-MAX v5.50.xxx` 与画布内容 —— 用户认画面, 文字结论不算证据。

## 4. 验收口径 (可直接复述给用户)

- 两侧节点 id 集合相等 **且** 连线四元组集合相等, 两个方向的 diff 都为空。
- 两侧 `engineering_db.py check` 全绿; `canvas_nodes` / `canvas_links` 两侧同值。
- 对每个关键节点单独报「入 N 出 M」及出向目标, 证明是连线逻辑一致, 不是只塞了节点。
- **节点数必须给拆分口径**: 画布 `nodes` 含 `row_bg` 行背景条, 库里 `canvas_nodes` 只数功能节点。
  一张 100 项的图 = 85 个节点卡 + 15 条行背景。用户问「是 100 个节点么」只答 100,
  他一数卡片是 85 就会判成没做对 ⇒ 一次把两个数都写出来。
- 不想动用户窗口又要证明界面读得到: 用 GUI 自己的 loader 离屏读一遍
  (`gui-venv311/bin/python -c 'from lerobot.engineering import flows; d,probs=flows.load_canvas()'`,
  报 项数/卡数/连线/校验问题/关键节点在场), 这是只读证据。
- 用户真点了「打开总工程」后, 看 `zmax_data/logs/open_project.log` 的
  `界面回填 切画布tab=True · 画布场景项=N` —— 这是应用自己数的项数, 拿它跟文件核对。

## 5. 坑

| 坑 | 后果 | 处理 |
|---|---|---|
| 拿 `*.zmaxproj` 总工程存档当普通存档 | 存档里有画布快照, 「打开总工程」把旧快照写回, 合并全丢 | 合并后刷新 canvas 段 + 指纹(见 3.4) |
| 用「打开总工程」当刷新画布的手段 | 它写回存档快照, 不是重读文件 | 刷新用「画布 → 📂 加载 JSON…」 |
| 用 mtime / 文件大小判两侧谁新 | 两侧都被本地编辑过, 判不出方向 | 只比 id 集合与四元组集合 |
| 用产品档名去数画布文件 | 找不到 550A/550B/550C 三份 | 按代码树数: 4060 一份, intel 一份 |
| 只 merge 不重建 DB | 画布有节点, 库里没有, 判据红 | build + check, params 不许减 |
| merge 完不重载 GUI | 窗口仍旧图, 后续保存把新节点抹掉 | 加载 JSON 或重开控制台 |
| 只报总节点数 | 用户数卡片数(85)会以为没做对 | 报「100 项 = 85 卡 + 15 行背景」 |

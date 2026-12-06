# 后端跑节点时让画布跟着走 + 让“动的东西”跟节点同步

分两个独立问题, 各有一句根的机制。

## 一、画布标签来自工程库, 不是画布 JSON

| 东西 | 在哪 | 谁用 |
|---|---|---|
| 画布上显示的编号 `VEH.5.xxx` | 工程库 `data/database/zmax/zmax_engineering.db` → 表 `canvas_nodes` 的 `params.code` | 控制台启动时“🗄 工程库已同步”读它 |
| 节点 `id` / `exec.order` / `links` | `data/database/zmax/sources/canvas/state_space_obs.json` | 后端 runner 与命令通道的高亮按它发 |

⇒ 只改 JSON 的 `id` **不会**改画布上的号; 只改 DB 不改 JSON, 则高亮号配不上节点。两边必须一致。

症状与根因:
- “编号 21 之后直接跳到 443”: 该节点 `params.code` 是旧值、与 `id` 错位, 高亮按 code 命中了另一台节点 ⇒
  看起来跳过大半。实测一次 65/86 个节点错位。
- “改名了画布上还是老号”: 控制台读 DB, 要重启 + 重新同步才看得到。
- 运行时节点 id 形如 `n1796481809167aab`(加载时生成), 不是业务编号; 别拿它当 `VEH.5.xxx` 用。
- “层前缀 + 全局序号”的编号(如 `VEH.5.521` → `VEH.5.422`)在换层处会被当成“跳号/少了 20 个节点”,
  实际序号 21→22 是连续的、只是前缀从 5 变 4。先给一张换层位点表(`exec.order` 里前缀变化的位点, 如 22/45/49/79),
  再问要不要“每层内部从 1 重编”; 不要先怀疑执行链。

自检(改完必跑):
```bash
python3 -c "import json;d=json.load(open('data/database/zmax/sources/canvas/state_space_obs.json'));\
bad=[n['id'] for n in d['nodes'] if n.get('type')!='row_bg' and (n.get('params') or {}).get('code')!=n['id']];\
print('JSON 内不一致', len(bad), bad[:3])"
```
分层从 `row_bg` 节点名 `re.search(r'L([1-5])', name)` 取, 按 `y ∈ [y0,y0+h)` 归带, 多条命中取行高最小的
(`ssbg_l2_base` 这类跨段行会包住上面几行); 排序 `(round(y/40), x)` = 先分行再从左到右。
名字是唯一的 ⇒ 用 “名字→code” 做 DB/JSON 对齐; 递归 walk 把旧 id 所有出现处一起替换时**容易把 `params.code` 套两次**
(变成 id=443 而 code=422), 改完一定跑上面的自检。

## 二、headless 后端要让画布跟随: 写命令, 不是改后端

`tools/ss_backend_run.py` 是无 Qt 的, 它不会高亮画布。做法是在控制台命令通道 `/tmp/zmax_nav_cmd` 里加两条动词
(控制台每 300ms 轮询并**删掉**文件, 新动词必须重启控制台才生效):

```python
# studio.py 的命令循环里
elif line.startswith("ss_hl"):                 # 高亮指定编号(后端每节点发一次)
    _nid = (line.split(None, 1) + [""])[1].strip()
    _oneshot(self, 40, lambda i=_nid: self._ss_hl_cmd(i))
elif line == "ss_fit":                        # 跟随把视野缩偏后, 一键回全图
    _oneshot(self, 100, _fit_all_view)
```

`_ss_hl_cmd(nid)`: 把上一个 `status=="step_active"` 的节点改 `"success"` 并 `item.update()`, 新节点置
`"step_active"`、`_follow_to(node)`、`scene.update()`。匹配顺序按 **`params.code` → `id` → 名字子串**,
三次都不中就把前 4 个 `id` 打出来(否则只会看到“没反应”)。

后端侧每节点一行(包含被跳过的节点, 保证 1→86 均匀):
```python
with open("/tmp/zmax_nav_cmd", "w") as f: f.write("ss_hl %s\n" % node.get("id"))
if pace_ms: time.sleep(pace_ms / 1000)
```
`ZMAX_BE_PACE_MS` 默认 1000; 停留必须放在“跳过运动节点”判断**之前**, 否则被跳的节点一闪而过。

判别“到底跟没跟上”: 后端写 `/tmp/ss_hl.log`(序号+id), 控制台打 `🎯 ss_hl 命中: <运行时id> <名字>`;
两边行数一致且名字对得上才算成。控制台里打一条 `⏱ ss_hl 耗时 xxms` 可以排除“重绘太慢导致看起来跳”。

## 三、“动的东西”必须挂在执行器节点, 不能每个节点都推

用户说“左臂一直在运动, 也不一致”时, 有两层不同步, 先分清:
1. 驱动是**另一条自由循环**(`Popen --cycles 30`) —— 你停在断点时它还在动, 退出也不会自己收;
2. 驱动虽写成了 `step_once()`, 却挂在**每个节点之后** —— 画布才走到 2 号数据源, 臂已经动了,
   用户原话:“节点一个一个运行, 都还没运行到输出, 左臂怎么就动了”。

正确做法: 写成可调用的 `step_once(mm, step, alpha)`(不写 `while True`), 只在
`is_motion_node(name)` 且名字含 `执行器` 的**那两处**(`⚙️ 动作执行器` / `🤖 机器人执行器`)里循环调用:

```python
if is_motion_node(name) and not _allow_motion():
    print("[%d/%d] ⏭ 跳过运动节点(仍停留): %s" % (i, len(seq), name[:38]))
    if _larm_fn is not None and "执行器" in name:          # 只有这里动 AR 仿真臂
        for _k in range(int(os.environ.get("ZMAX_LARM_STEPS_NODE", "8"))):
            _larm_fn(mm=..., step=...)
            time.sleep(float(os.environ.get("ZMAX_LARM_TICK_S", "0.25")))
    time.sleep(pace_ms / 1000)
    continue
```

一轮 86 节点 = 两处 × 8 步 ≈ 一个往复; 前面 70 个节点一条不动日志都不许有。
验证判据: `grep '🦾 执行器节点'` 只应出现在 71/77 前后, `seq` 单调递增, 且 `[1/86]`~`[70/86]` 区间内 grep 不到。

## 四、11D 流形状态进节点总线的接法(可复用)

- 进程间总线用**原子写的小 JSON**(`tmp` + `os.replace`), 带 `ts` 与 TTL(5s), 陈旧视为空;
  550B 单线程不引线程/队列。
- 发布方: 算完 `G11/势/梯度` 后一次 `publish({z,dz,V,Vc,H,Gzz,C})`。
- 消费方: `execute_node_logic()` 入口 `setattr(module, "_mani11", bus.latest())`, 每个节点都能读到上游量。
- 真起作用要有一个**改动输出的消费点**, 只记录不算: 例 L2 约束闸读 `dV = V - V_prev`, 超软阈(5e6)速度减半、
  超硬阈(2e7)速度归零否决, 并写进节点输出 `mani11.gate` 与计数。
- 验收: 直接调一次 `run(ctx)` 看 `u_out`; 再 publish 一个突升的 V 调第二次, `u_out` 应变成 `[0,0,0]` 且日志有
  `🚫 11D 门控: 势跃升 …⇒ 本拍速度归零`。一轮 86 节点里该闸只被访问一次 ⇒ 正常情况下 `dV=0` 不触发,
  这句话要跟用户讲清, 否则会以为“门控没生效”。

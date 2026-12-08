# 模型是否真跑: 按目录数“真执行行”

节点跑完 ≠ 模型跑了。无头/批量跑经常是**节点壳执行、模型目录 0 行**。
一条命令定死: `sys.settrace` 数每个文件目录被执行到的行次，按区域聚合。

## 审计器骨架（单线程、不靠日志）

```python
AREAS = {"yolo": "runs/", "smolvla": "policies/smolvla/",
         "intact": "external/INTACT-JEPA/", "nodes": "middleware/nodes/impl/"}
hits = {k: [0, 0] for k in AREAS}   # [命中次数, 唯一行数]
seen = {k: set() for k in AREAS}
def tr(frame, event, arg):
    if event != "line":
        return tr
    f = frame.f_code.co_filename
    for k, sub in AREAS.items():
        if sub in f:
            hits[k][0] += 1; seen[k].add((f, frame.f_lineno))
    return tr
sys.settrace(tr)
try:    run_all_nodes()
finally: sys.settrace(None)
for k in AREAS: hits[k][1] = len(seen[k])
```

行次≈0 ��该模型**没进过执行链**；行次占比极不对称说明只有一两个节点真调了模型。
审计前必须确认单线程口径（`torch.get_num_threads()`、`OMP_NUM_THREADS`），多线程计数会飘。

## 0 行的真实成因（比断点问题更常见）

1. **空壳 module**: 无头入口传给节点的 module 没有 `_ss_out`、没有引擎句柄、没有真实观测，
   节点实现第一句 `if not getattr(m, "_ss_out", None): return` 就早退 ⇒ 模型 0 行，节点计数却很高（实测节点实现 1375 行 / 19269 次，模型全 0）。
   修法不是加断点，而是给节点**真实的 ctx/状态适配层**，再重跑同一个审计器。“节点计数高”会被误读成“都跑了”。
2. **维度熔断**: 权重维度与节点期望不一致（如 ckpt action_dim=4、节点要 7）⇒ 节点走异常分支直接返回。
   接口级对齐（扩维/假 ckpt）可以消除熔断，但要在结论里写清“接口对齐，能力未知”，不能算真实能力。
3. **任务口径不匹配**: 没有该任务的权重（如只有 cube 没有 optical_insert）而静默回落到其它权重，
   行数不为 0 但结论错 —— 审计要同时打印**加载的权重路径**。

## 验收口径

- 交付“模型真跑”必须同时给：**权重绝对路径 + 加载耗时 + 设备 + 一次真实推理的输出形状 + 模型目录行次**。
  缺任一项都会被追问「实际怎么执行的」。
- 分档次对比（包装层 / 模型层 / 节点层三行）比一个总数有说服力：能直接看出是壳跑了还是模型跑了。

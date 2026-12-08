# 让“算法/流形引擎”真贯穿节点与执行器 (11D 总线 + 门控 + 动作同步)

用途: 用户提“每个节点都要有逻辑、11D 流形引擎要真起作用、AR3D 左臂要跟着动”时, 给出**可验证的最小闭环**,
并把哪些部分真算、哪些只是旁路说清楚。

## 1. 总线: 一进程算、全部节点读 (单线程不用 DDS/线程)

`src/lerobot/manifold/core/mani11_bus.py` —— 原子写 + TTL 的 JSON 总线, 读取永不阻塞:

```python
PATH, TTL_S = os.environ.get("ZMAX_MANI11_PATH", "/tmp/zmax_mani11.json"), 5.0

def publish(payload: dict) -> None:          # 发布方每拍调一次
    d = dict(payload or {}); d["ts"] = time.time()
    with open(PATH + ".tmp", "w") as f: json.dump(d, f, ensure_ascii=False)
    os.replace(PATH + ".tmp", PATH)          # 原子替换, 读方永远读不到半截

def latest(allow_stale=False) -> dict:       # 消费方
    d = json.load(open(PATH))
    if not allow_stale and time.time() - d.get("ts", 0) > TTL_S: return {}   # 陈旧=空, 不拿旧值冒充
    return d
```

- 发布内容至少带 `z / dz / V / Vc / H / Gzz / C` —— 下游能用“势、梯度、度规分量、代价”四类证据。
- TTL 是必须的: 发布方停了以后消费方必须读到 `{}` 并如实打“11D 空(发布方未运行)”, 否则用户看到的是假闭环。
- 校验一条命令: `cat /tmp/zmax_mani11.json` 有值 + 节点日志有 `♾ 节点 <名> 读到 11D z=… V=…`。

## 2. 注入: 每个节点都能读到, 但不写进每个实现

在 `engineering/runtime.py::execute_node_logic()` 入口统一注入一次, 而不是改 86 个 impl:

```python
from lerobot.manifold.core import mani11_bus as _mb
_m11 = _mb.latest()
setattr(module, "_mani11", _m11)             # 节点实现里 getattr(ctx["module"], "_mani11")
if _m11 and not getattr(module, "_mani11_logged", False):
    module._mani11_logged = True; module._log("♾ 节点 %s 读到 %s" % (name, _mb.describe(_m11)))
```

## 3. 门控: 让势场真的否决动作 (L2 约束闸)

在 `constraint_gates_impl.run(ctx)` 里, 算出限幅后的速度 `v` 之后、组 `out1` 之前插入:

```python
_V, _Vp = float(m11["V"]), float(_G.get("m11_V_prev", m11["V"]))
_dV = _V - _Vp; _G["m11_V_prev"] = _V
if _dV > hard:  v = np.zeros_like(v);  why.append("11D势跃升→否决")
elif _dV > soft: v = v * 0.5;          why.append("11D势升→减半")
```

- 阈值用 env (`ZMAX_MANI11_DV_SOFT=5e6` / `ZMAX_MANI11_DV_HARD=2e7`), 便于演示与调参;
- 把 `mani11` 与 `mani11_gate_n` 一起写进节点输出, 交付时能用它证明“这条闸真的裁了”;
- 实测证据形态: `dV=0 → u_out 正常; dV=5.9e7 → u_out=[0,0,0]` + 日志 `🚫 11D 门控: 势跃升 … 速度归零`。
- 如实说明边界: 一整轮 86 节点里约束闸通常只被访问一次, 首拍 `dV=0` ⇒ 常态不触发; 要演示触发就人为把 V 推高再调一次, 并标注这是构造验证。

## 4. 动作: 左臂只在执行器节点前进 (与画布/代码同拍)

驱动写成可被后端**逐次调用**的函数 (`step_once(mm, step, alpha) -> dict`), 不要写成 `while True` 的独立进程:

1. `build_metric11(util=[|z|/mm])` 真算 G11 (util 让度规随状态变, 否则 G⁻¹∇V 退化成 −ΔX);
2. 组 `X11 = [4D 宏观(x,y,z,grip) ⊕ 6D 隐藏 ⊕ 代价 C]`, 参考位姿 `X_ref[2] = ±mm` 决定上升/下降段;
3. 势 `V = ½ΔXᵀGΔX + V_cost(C/budget)`, 数值梯度 `∂V/∂z`, 步长 `dz = -α·(∂V/∂z)/G_zz` 再 clip 到单步上限;
   (已接入 CPM 引擎时这步换为 `CPM11Engine.step(obs, target)` 的返回轨迹首点, 见第 6 节; 裸梯度版留作 fallback)
4. `publish({...})` 写总线; 5. `POST 8797 /api/larm/cmd {"tipz": int(z)}` 驱动 AR 仿真左臂;
6. 返回 `{z, dz, V, H, Gzz, seq}` 给调用方打一行日志。

后端调用点: **只在 `is_motion_node()` 的 `执行器` 分支里**循环 `ZMAX_LARM_STEPS_NODE` 次 (默认 8),
其余节点一次都不调 —— 用户对“前面的节点还没到输出, 左臂就动了”零容忍。

## 5. 汇报口径 (缺一条就会被追问)

四段分开讲: ①哪几处是**真算** (G11/势/梯度/门控/模型 forward, 给数值); ②哪几处是**接入但未消费**
(节点读到了 `_mani11` 但输出未改); ③哪几处是**构造验证** (人为推高 V 触发否决、假 ckpt 只验接口);
④物理副作用 (动的是 8797 仿真臂, 真机执行器节点仍跳过, 给位姿/关节速度为 0 的证据)。

## 6. 11D-CPM 预测处理闭环 (海马体 → 皮层预测 → 同频判定 → 固化)

用户拿一套脑科学/物理跨界规格 (记忆唤醒 / 皮层预测 / 预测误差 / 体验固化) 说"设计进流形引擎,
单步执行时要真跑这个算法"时, 落点是 `src/lerobot/manifold/core/cpm11.py`, 四步对应四个真函数:

1. **海马体** `MemoryBank.retrieve(obs, k=3)`: 高斯核 `k=exp(-d²/2σ²)` 算共振度, top-k 加权成先验;
   `save(obs, traj)` 追加 JSONL (`zmax_data/ss_live/cpm11_memory.jsonl`), 只存**成功**轨迹。
2. **11D 状态** `build_11d_state`: `X11=[x,y,z,grip | fx,fy,fz,σt,σn,c | C]`。
   **不要复用旧的 `[4D 宏观 ⊕ 6D 隐藏 ⊕ C]` 布局** —— 新的 6D 是力/接触/置信/代价率, 语义不同,
   混用会让势和门控阈值全错。
3. **皮层预测** `predict_hamiltonian_flow(X11, n=5)`: `G11=build_metric11`, `dX=-α·G⁻¹∇V` 逐步积分,
   每步记 `H`; 判据是 **H 单调下降**(辛流收敛), 只报 V 不报 H 等于没验证。
4. **同频判定/固化** `compute_prediction_error` (`E=||Ŷ-Y_real||²`) → `E>ε` 走 `correct_with_gradient`
   返回 `RE_PLAN`, 否则 `NORMAL`; 成功后 `learn_experience(start_obs, traj)`。

**接线两处缺一不可**: ①驱动侧 —— `step_once` 里把裸梯度换成 `Engine.step(obs, target)`, 用返回轨迹首点驱动执行器,
否则算法只在旁路跑、动作还是旧公式出的, 用户会判"没起作用"; ②观测侧 —— 每拍把
`pe / verdict / top_score / n_mem / H` 写进第 1 节的总线, 下游节点/画布读得到才算接进链路。

实测坑:
- **PE 阈值必须与执行限幅同口径**: 预测一步 24mm、执行被 `ZMAX_LARM_STEP` 限到 5mm ⇒ E 恒定超阈 ⇒ 每拍
  `RE_PLAN`。要么 ε 按限幅量级给, 要么预测步长=执行步长; 汇报里写明"这是阈值口径, 不是算法失败"。
- **共振度长期 0.000 是特征尺度问题**: σ 偏小而观测各维跨度大 ⇒ 距离一压权重全 0; 先把先验与观测归一到
  同一量级。正常表现是冷启动几拍后出现 1.000 命中。
- **`RE_PLAN` 不等于异常**: 看 `pe` 是否阶跃突增, 不看单拍绝对值。

验收: `PYTHONPATH=src python tools/cpm11_run.py --steps 8` 每拍打印 `z / dz / PE / verdict / 记忆分 / H`
且 H 逐拍下降; 单步路径下 `step_once` 的返回里带 `pe/verdict/top_score/n_mem`。

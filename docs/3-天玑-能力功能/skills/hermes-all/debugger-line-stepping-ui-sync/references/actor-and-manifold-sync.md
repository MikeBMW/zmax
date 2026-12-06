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
4. `publish({...})` 写总线; 5. `POST 8797 /api/larm/cmd {"tipz": int(z)}` 驱动 AR 仿真左臂;
6. 返回 `{z, dz, V, H, Gzz, seq}` 给调用方打一行日志。

后端调用点: **只在 `is_motion_node()` 的 `执行器` 分支里**循环 `ZMAX_LARM_STEPS_NODE` 次 (默认 8),
其余节点一次都不调 —— 用户对“前面的节点还没到输出, 左臂就动了”零容忍。

## 5. 汇报口径 (缺一条就会被追问)

四段分开讲: ①哪几处是**真算** (G11/势/梯度/门控/模型 forward, 给数值); ②哪几处是**接入但未消费**
(节点读到了 `_mani11` 但输出未改); ③哪几处是**构造验证** (人为推高 V 触发否决、假 ckpt 只验接口);
④物理副作用 (动的是 8797 仿真臂, 真机执行器节点仍跳过, 给位姿/关节速度为 0 的证据)。

# 11D 流形 → mani11_bus → L2 收口闸 (实测)

## 部件

| 段 | 位置 | 要点 |
|---|---|---|
| 算 | `src/lerobot/manifold/core/manifold11d.py` | `build_metric11(util=…)` → 11×11 G; `hamiltonian(X11, X_ref, G)` → H; `v_cost(C/budget)`; 常量 `DIM_MACRO=4` `DIM_HIDDEN=6` `IX_C=10`, `X[2]`=末端 z |
| 发 | `src/lerobot/manifold/core/mani11_bus.py` | `publish/latest/describe`; 原子写 + TTL 5s (`ZMAX_MANI11_PATH`/`ZMAX_MANI11_TTL`); 载荷 `{z,dz,V,Vc,H,Gzz,C}` |
| 收 | `engineering/runtime.py::execute_node_logic` | 入口 `module._mani11 = latest()` + 一行 `♾ 节点 … 读到 11D …` |
| 消费 | `middleware/nodes/impl/constraint_gates_impl.py::run(ctx)` (L2 收口闸) | 势差改速度, 输出带 `mani11:{V,dV,Gzz,dz,gate}` + `mani11_gate_n` |

## 消费代码骨架

```python
_V = float(_m11["V"]); _dV = _V - _G.get("m11_V_prev", _V); _G["m11_V_prev"] = _V
if _dV > float(os.environ.get("ZMAX_MANI11_DV_HARD", "2e7")):
    v = np.zeros_like(v); why.append("11D势跃升→否决")
elif _dV > float(os.environ.get("ZMAX_MANI11_DV_SOFT", "5e6")):
    v = v * 0.5; why.append("11D势升→减半")
```

## 实测证据 (照这个口径验)

```
低势   | dV=0        | gate=None | u_out=[-0.0255, 0.0254, 0.0055, 0.0635]
势跃升 | dV=5.9e+07  | gate=veto | u_out=[0.0, 0.0, 0.0, 0.0635]
   🚫 11D 门控: 势跃升 5.9e+07 (硬阈 2e+07) ⇒ 本拍速度归零
   ⚖ 约束闸(真实): u=[-0.245,0.244,0.053] → 运动学[速度+11D势跃升→否决] → 动力学 → u_kin=[0,0,0]
```

验证脚本形态: 同一进程内 `for V in (1e6, 6e7): publish({...,"V":V}); time.sleep(0.05);
print(G.run({"log": logs.append, "name": "约束闸"})["out1"])` —— 断言第二拍 `u_out[:3]==0`。

## 一条完整往复 (AR 仿真左臂)

`tools/ss_mani11_larm.py`: 每拍 组 11D → `build_metric11(util=f(|z|))` → 数值梯度 (∂V/∂z, 双向 ±0.5mm) →
`dz = -α·(∂V/∂z)/G[2,2]` → `clip(±step)` → POST `http://127.0.0.1:8797/api/larm/cmd {"tipz": int}`。
打印 `z / dz / V / Vc / H / Gzz / seq`, `seq` 递增才证明服务真收到。

```
[23:31:31] ↓ z=  +4mm dz=-10.00 V=1.43e7 H=2.86e7 Gzz=10000.0 seq=43
```

## 两个如实口径

- `build_metric11(util=…)` 的 util 只放大**代价维** `g_c`, `G[2,2]` 恒定 (实测 1e4) ⇒ z 方向步长被
  `clip` 夹成等速。想让度规调制动作, 要动 cost/hidden 维; 否则明说「等速往复」。
- 一轮 86 节点里收口闸通常只进一次 ⇒ 常态 `dV=0` 不触发; 只有流形状态在两拍间真变时才门控。
  交付时把「这是构造触发 / 这是常态」分开说, 别把构造触发包装成日常行为。

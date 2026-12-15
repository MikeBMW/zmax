# -*- coding: utf-8 -*-
"""🌀 相空间安全通道 (SE(3)×S1 记忆 + 速度纤维 · V_phase/τ_safe · S¹ 相位门控 · 李雅普诺夫单调)  ·  节点 VEH.5.440

工程连线 (唯一依据 flows/state_space_obs.json —— 端口就是从这些线推出来的):
    in  in1   ← VEH.5.435, VEH.5.431
    in  in2   ← VEH.5.442
    out out1  → VEH.5.432

输出 / 输入代码:
    ctx[port] = {"value": …, "age_s": …, "fresh": bool}     ← 从总线取 (bus.latest)
    返回 {输出端口: 值}                                      → 发回总线 (bus.publish)
话题 =  ss.node.VEH.5.440.<port>

实现绑定: registry key=`ss_phase_corr` · src/lerobot/manifold/phase_corridor.py:class PhaseSpaceCorridor
执行口径: EXEC_MODE=pure · PURE=False (数据面直通; 逐个验证口径后再置 True)

⚠️ 本文件只是**端口契约** (端口/话题/执行口径), 不含业务逻辑。一个节点在看三处:
   契约  src/lerobot/middleware/nodes/n_phase.py              ← 就是本文件
   实现  src/lerobot/middleware/nodes/impl/ss_phase_corr.py         ← 取数 → 调算法 → 打标 (改逻辑改这里)
   算法  src/lerobot/manifold/phase_corridor.py                                             ← 纯计算 (模型/几何/控制律)
   三处位置可一次问全: lerobot.engineering.sourceview.get_node_triple("VEH.5.440")
"""

NODE_ID = 'VEH.5.440'
NAME = '🌀 相空间安全通道 (SE(3)×S1 记忆 + 速度纤维 · V_phase/τ_safe · S¹ 相位门控 · 李雅普诺夫单调)'
LAYER = ''
TYPE = 'model'
EXEC_MODE = 'pure'

# 输入端口 (从总线取) / 输出端口 (发到总线) —— 与工程 JSON 的连线一一对应
PORTS_IN = ['in1', 'in2']
PORTS_OUT = ['out1']
PORT_LABELS = {}

IMPL_KEY = 'ss_phase_corr'
SOURCE = 'src/lerobot/manifold/phase_corridor.py'
SOURCE_SYMBOL = 'class PhaseSpaceCorridor'
PARAMS = {'state_space': True, 'kind': 'real', 'role': '流形引擎的相空间安全通道 — 人为轨迹强跨相位线时, 用各向异性度规把状态拉回管道', 'source': 'src/lerobot/manifold/phase_corridor.py', 'source_symbol': 'class PhaseSpaceCorridor', 'api': 'compute(cur, des, axis) → V_phase · τ_safe · gate · V̇', 'formula': 'z=[e_pose/tol; e_vel/vlim]; V=½‖z‖²; τ=−α·τ_lim⊙(z_pos+z_vel); α_eff=min(α,λ/2) ⇒ V̇≤−λV', 'metric': '径向 0.3mm / 轴向 6mm · 横向 50mm/s / 轴向 300mm/s · 载荷自适应 √(m/m_ref)', 'gate': 'S¹ 相位不一致(>15°) ⇒ 记忆匹配断裂, 注入置 0', 'measured': '自检 24 点单调性全过; 越界 3mm 时 τ 饱和到 τ_lim 且方向不变', 'desc': '只读: 产出 V/τ/门控给下游判据与显示, 不直接下发运动 (真动仍要 8793 授权)', 'orig_id': 'ss_phase_corr', 'code': 'VEH.5.440'}

# 计算面开关: False = 只走数据面(直通 outN←inN), 不自动执行实现
PURE = False
LAST_STATUS = ""


def manifest():
    """给画布/面板: 这个节点的输入输出与实现位置。"""
    return {
        "id": NODE_ID, "name": NAME, "layer": LAYER, "exec_mode": EXEC_MODE,
        "ports_in": list(PORTS_IN), "ports_out": list(PORTS_OUT),
        "impl_key": IMPL_KEY, "source": SOURCE, "source_symbol": SOURCE_SYMBOL,
        "pure": PURE,
    }


def _passthrough(ctx):
    """默认数据面: out1←in1, out2←in2 … (端口序号对齐); 缺输入 → None。"""
    outs = {}
    for i, op in enumerate(PORTS_OUT):
        ip = PORTS_IN[i] if i < len(PORTS_IN) else None
        outs[op] = (ctx.get(ip) or {}).get("value") if ip else None
    return outs


def compute(ctx):
    """一个周期: ctx 来自总线 → 返回要发回总线的输出。

    PURE=False 时只做直通 (数据面), 不调用真实现 —— 避免未验证/未授权的节点被自动执行。
    """
    global LAST_STATUS
    if not PURE:
        LAST_STATUS = "直通 (PURE=False: 只走数据面)"
        return _passthrough(ctx)
    try:
        from lerobot.engineering import registry as _reg
        if not _reg.get(IMPL_KEY) and IMPL_KEY:
            try:  # 画布循环/headless 进程未必 import 过 nodes/library.py → 节点自注册 (实现模块同名时)
                import importlib as _il
                _m = _il.import_module("lerobot.middleware.nodes.impl." + IMPL_KEY)
                _fn = getattr(_m, "node_" + IMPL_KEY, None) or getattr(_m, "run", None)
                if callable(_fn):
                    _reg.register(IMPL_KEY, [NAME], "自注册 (节点契约内)", _fn)
            except Exception:
                pass
        info = _reg.get(IMPL_KEY) or {}
        fn = info.get("fn")
        if not callable(fn):
            LAST_STATUS = "直通 (实现未注册: %s)" % IMPL_KEY
            return _passthrough(ctx)
        # 🔴 2026-10-29: 实现层需要知道"自己是哪个节点" —— 同一实现服务多个节点时靠这个分派
        #   (如 node_ss_mani 同时服务 ssmani_c 接触流形 / ssmani_p 性能流形, 只看 ctx["name"])。
        #   原来 ctx 里只有端口 (in1→{"value":…}), 常驻循环里实现拿到 name="" ⇒ 直接 return False。
        #   这里补元信息: 键名不与端口冲突 (端口是 inN/outN), 且不参与 _passthrough 取数。
        _mctx = dict(ctx)
        _mctx.setdefault("name", NAME)
        _mctx.setdefault("params", dict(PARAMS))
        _mctx.setdefault("id", NODE_ID)
        _mctx.setdefault("_node", {"id": NODE_ID, "name": NAME, "params": dict(PARAMS),
                                   "ports_in": list(PORTS_IN), "ports_out": list(PORTS_OUT)})
        try:
            res = fn(_mctx)                     # 约定: 接 ctx 的实现
        except TypeError:
            res = fn()                          # 老实现: 无参
        if isinstance(res, dict):
            LAST_STATUS = "实现执行"
            _out = {k: v for k, v in res.items() if k in PORTS_OUT}
            if not _out and PORTS_OUT:
                # 实现返回的是**业务结果字典**(键是 M/ok/progress 这类, 不是端口名)
                # ⇒ 整块当首端口的值发出去, 不能过滤成空 dict 把数据丢掉
                # (2026-10-29: 流形引擎族就是这样, 原来 out 恒为空, 下游永远拿不到)
                _out = {PORTS_OUT[0]: res}
            return _out
        LAST_STATUS = "实现返回非 dict → 直通"
        return _passthrough(ctx)
    except Exception as e:                                          # noqa: BLE001
        LAST_STATUS = "实现异常(%s: %s) → 直通" % (type(e).__name__, e)
        return _passthrough(ctx)

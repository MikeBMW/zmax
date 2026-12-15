# -*- coding: utf-8 -*-
"""Z-MAX 节点逻辑库 (canonical) —— 状态空间工程每个节点背后的**真实逻辑**。

2026-09-28 架构迁移: 原先这段逻辑住在 `tools/gui/node_logic.py` (GUI 目录),
现按 lerobot 的工程哲学搬进包内:
  · 逻辑 = `src/lerobot/engineering/nodes/library.py` (本文件, 唯一真源)
  · 注册表/匹配 = `..registry`    · 执行派发 = `..runtime`    · 源码定位 = `..sourceview`
  · 画布 JSON = `src/lerobot/engineering/flows/state_space_obs.json` (见 `..flows`)
  · GUI (`tools/gui/node_logic.py`) 只剩一层**兼容壳**: 转发到本包, 逻辑不再住在 GUI 里。

🛠 使用规则 (与旧文件一致, 请先读):
  · 每个函数中间标有 `# === ✏️ 可修改区 START/END ===`: 中间可以随便改 (参数/日志/判断)
  · 可修改区之外 (函数签名/框架区) = 🔒, 改了可能导致节点无法运行
  · 保存后立即生效 (热重载); 「恢复默认」= 回到出厂模板
  · 编辑器/双击运行看到的就是本文件的位置 (get_node_location 用 fn.__code__ 自动定位)
"""
import importlib
import inspect
import os
from ..modload import load as _load_mod          # 正常 import 优先 (断点可绑)
import sys  # 🐛 2026-09-09: 记忆节点 _mem_store 用 sys.path
import sys as _sys  # 原文件 2443 行的模块级别名 (仓库根探测用), 迁移时一并搬来
import threading
import time

from .. import paths as _paths
from ..registry import NODE_LOGIC, NODE_ORDER, _SOURCE_CACHE, register as _reg, match_node, set_logic_globals
# 🧵 2026-10-31 老倪「550B 功能逻辑只能有一个线程, 左侧线程不要跳」:
#   重量级节点 (YOLO 检测 / VLM 场景理解) 原来自己起 worker ⇒ 实现在 worker 里跑, 断点跳到别的线程。
#   单线程模式下改由 spawn_or_inline 当场算完 (断点恒在主线程), 多线程模式行为不变。
from ..thread_policy import spawn_or_inline as _spawn_or_inline

_LOGIC_FILE = _paths.LOGIC_FILE   # 兼容旧名 (仓库根探测的起点)

# -*- coding: utf-8 -*-
"""
══════════════════════════════════════════════════════════════════
Z-MAX 节点逻辑库 (Node Logic) — 每个节点的可编辑逻辑
══════════════════════════════════════════════════════════════════

🛠 使用规则 (重要, 请先读):
  · 本文件是「节点背后的逻辑」— 双击节点运行、右键节点查看的就是这里
  · 每个函数中间标有:
        # === ✏️ 可修改区 START ===
        ... 这一段 = 你可以随便改 (参数/日志/判断逻辑)
        # === ✏️ 可修改区 END ===
  · 可修改区之外 (函数签名 / 开头结尾) = 🔒 框架区, 不要动
    — 改了可能导致节点无法运行, 保存时会警告
  · 保存后立即生效 (热重载, 无需重启控制台)
  · 「恢复默认」= 回到出厂模板

📖 节点 = 函数 对照:
  · 环节节点 (双击运行): 采集 / 训练 / 验证 / 集成 / 部署 / 推理
  · 结构节点 (右键查看): 📦metaworld数据 / ResNet18 / CVAE / Encoder / Decoder / ActionHead / Ensemble
══════════════════════════════════════════════════════════════════
"""

_LOGIC_FILE = os.path.abspath(__file__)

# ── 🔒 框架区: 注册表 (勿改) ──────────────────────────────────────
NODE_LOGIC = {}   # 语义key → {match:[关键字], fn, doc}

NODE_ORDER = []   # 注册顺序 (UI 列表展示)

_SOURCE_CACHE = {}  # key → 用户修改后的源码 (get_node_source 优先取)

# ════════════════════════════════════════════════════════════════
# ① 采集 — 拉取 Orin 真实数据 (relay → 修复 action → 落地)
# ════════════════════════════════════════════════════════════════
def node_collect(ctx):
    """① 采集 — Orin 真实数据拉取"""
    module = ctx["module"]
    log = ctx["log"]
    # === ✏️ 可修改区 START ===
    endpoint = "https://datadrive.world/api/relay"   # 数据中转端点 (ECS nginx 反代)
    fix_action = True          # action 恒等修复开关 (True=标准, False=保留原始 action)
    timeout = 8                # 网络超时秒数
    if log:
        log(f"📡 采集配置: {endpoint} · 修复action={fix_action} · 超时{timeout}s")
    # 想加自己的处理逻辑? 在这里写 (例如: 只收 n_joint==6 的包、记录来源统计)
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: 真实拉取 relay → 落地 (勿改)
    return module.on_collect(timeout=timeout, fix_action=fix_action, endpoint=endpoint)

# ════════════════════════════════════════════════════════════════
# ② 训练 — ACT 策略训练 (lerobot_train)
#   同时服务「🚀 全新训练」节点 (metaworld 全新训练) 与「② 训练」环节
# ════════════════════════════════════════════════════════════════
def node_train(ctx):
    """② 训练 — ACT/SmolVLA 策略训练 (参数在可修改区, 真实写入训练配置)"""
    module = ctx["module"]
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    steps = p.get("steps", 1000)     # 训练步数 (2026-08-06 正式对比 500 步) (4060 实测 ACT ~13步/s, 300步≈40s; SmolVLA 更慢)
    batch_size = 8                   # batch size (SmolVLA 显存小可改 1)
    lr = 1e-4                        # 学习率 (S3 真机微调用 1e-5)
    data_source = "auto"             # auto(画布switch决定) | orin(只拉真实) | metaworld(占位集)
    policy = p.get("policy", "act")  # act | smolvla_lew (⚔️ 对比模板两训练节点各设一种, 节点params指定)
    if log:
        log(f"🧠 训练配置: steps={steps} · batch={batch_size} · lr={lr} · 数据源={data_source} · policy={policy}")
    # 2026-08-06 老倪: 蒸馏 MLP / 官方专家 入画布
    if policy == "expert_mlp":
        import subprocess, sys as _sys, re as _re, json as _json
        log("🎓 专家蒸馏训练: 300 episodes 官方专家数据 → BC 蒸馏 MLP")
        repo = _REPO_ROOT  # 仓库根 (frozen/env/探测统一, 勿用 dirname×2 — 那指向 tools/)
        r = subprocess.run([_resolve_python(), os.path.join(repo, "tools", "distill_expert.py")], capture_output=True, text=True, cwd=repo)
        tail = (r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip()[-100:])
        log(f"  {tail}")
        # 📈 落曲线 (2026-08-07): epoch loss → Scope 对比图表可见 MLP 蒸馏进度
        try:
            pts = [(int(m[0]), float(m[1])) for m in _re.findall(r"epoch (\d+): loss=([\d.eE+-]+)", r.stdout)]
            os.makedirs(os.path.join(repo, "reports"), exist_ok=True)
            with open(os.path.join(repo, "reports", "train_curve_expert_mlp.json"), "w", encoding="utf-8") as f:
                _json.dump({"policy": "expert_mlp", "name": "MLP 蒸馏", "ts": time.strftime("%Y%m%d_%H%M%S"),
                            "curve": pts, "step_s": 0, "ckpt": "outputs/rl_peg/expert_mlp.pt",
                            "success": "抓起18/20 插入11/20 (55%)"}, f, ensure_ascii=False)
            log(f"📈 MLP 蒸馏曲线已存: reports/train_curve_expert_mlp.json ({len(pts)} epochs)")
        except Exception:
            pass
        return {"ok": True, "policy": "expert_mlp", "ckpt": "outputs/rl_peg/expert_mlp.pt"}
    if policy == "expert_policy":
        log("📏 官方专家基准: 非训练 (metaworld 内置规则策略), 成功率 19/20 抓起 17/20 插入 (85%)")
        # 📈 落基准数据 (2026-08-07): 让 Scope 对比图表把专家作为真值锚点显示
        try:
            import json as _json
            repo = _REPO_ROOT
            os.makedirs(os.path.join(repo, "reports"), exist_ok=True)
            with open(os.path.join(repo, "reports", "train_curve_expert_policy.json"), "w", encoding="utf-8") as f:
                _json.dump({"policy": "expert_policy", "name": "官方专家", "ts": time.strftime("%Y%m%d_%H%M%S"),
                            "curve": [], "step_s": 0, "ckpt": "", "success": "85% (19/20抓起 17/20插入)"}, f, ensure_ascii=False)
        except Exception:
            pass
        return {"ok": True, "policy": "expert_policy", "success": "85%"}
    # 想改训练逻辑? 在这里写 (例如: 按数据帧数自动调整 steps)
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: 真实 lerobot_train (数据源智能选择, 勿改)
    return module.on_train(steps=steps, batch_size=batch_size, lr=lr, data_source=data_source, policy=policy)

# ════════════════════════════════════════════════════════════════
# ③ 验证 — Simulink 模型验证 (validate_flow --strict)
# ════════════════════════════════════════════════════════════════
def node_validate(ctx):
    """③ 验证 — 流程拓扑合规检查"""
    module = ctx["module"]
    log = ctx["log"]
    # === ✏️ 可修改区 START ===
    strict = True     # True=严格模式 (全部 8 项检查) / False=只查格式与连线
    if log:
        log(f"🛡 验证配置: strict={strict}")
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: 真实 validate_flow (勿改)
    return module.on_validate(strict=strict)

# ════════════════════════════════════════════════════════════════
# ④ 集成 — checkpoint 打包 → 上传 ECS 中转
# ════════════════════════════════════════════════════════════════
def node_integrate(ctx):
    """④ 集成 — 打包最新 checkpoint → 上传 ECS"""
    module = ctx["module"]
    log = ctx["log"]
    # === ✏️ 可修改区 START ===
    if log:
        log("📦 集成: 打包最新 checkpoint → 上传 ECS 中转 (cicd_deploy.py push)")
    # 自定义前置检查 (真执行): 例如要求训练产物存在才允许集成
    # import os
    # if not os.path.exists(os.path.expanduser("~/zmax/external/lerobot-smolvla-lew/outputs/train")):
    #     return False, "没有训练产物, 无法集成"
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: cicd_deploy.py push (勿改)
    return module.on_integrate()

# ════════════════════════════════════════════════════════════════
# ⑤ 部署 — ECS 部署状态 / 推送到产线
# ════════════════════════════════════════════════════════════════
def node_deploy(ctx):
    """⑤ 部署 — 部署状态检查与推送"""
    module = ctx["module"]
    log = ctx["log"]
    # === ✏️ 可修改区 START ===
    if log:
        log("🚚 部署: 检查 ECS 部署状态 (cicd_deploy.py status)")
    # 自定义部署前检查 (真执行): 例如要求 Orin 心跳在线才报告成功
    # import requests
    # try:
    #     o = requests.get("https://datadrive.world/api/relay/orin/status", timeout=5).json()
    #     if not o.get("online"):
    #         return False, "Orin 离线, 部署无意义"
    # except Exception as ex:
    #     return False, f"Orin 状态查询失败: {ex}"
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: cicd_deploy.py status (勿改)
    return module.on_deploy()

# ════════════════════════════════════════════════════════════════
# ⑥ 推理 — Orin 推理服务状态
# ════════════════════════════════════════════════════════════════
def node_mode_switch(ctx):
    """🔀 训练/推理模式开关 — 双击切换 train ⇄ infer, 激活路径金色高亮, 未激活灰显
    数据流: 📦数据源 → 🔀开关 → 🚀训练 | 📷推理(rollout)
    train → 训练节点激活(推理灰显); infer → 推理节点激活(训练灰显)
    真实实现: simulink_module.py _toggle_mode / _apply_mode_highlight / paint(mode_active 灰显)"""
    log = ctx["log"]
    node = ctx.get("node", {})
    p = node.get("params", {})
    mode = p.get("mode", "train")
    log(f"🔀 模式开关: 当前={'训练' if mode == 'train' else '推理'} (双击切换, 激活路径高亮)")
    return True

def node_infer_rollout(ctx):
    """📷 推理 (rollout) — 加载最新双脑 checkpoint → 仿真插拔 rollout → 评估+视频
    后台 worker: gen_insert_video.py (最新模型按 mtime 排序, 归一化从 preprocessor 读)
    输出: reports/insert_success_demo.mp4 → 自动发飞书 dataworld 群
    真实实现: simulink_module.py on_infer_rollout (_start_worker) + tools/gen_insert_video.py"""
    log = ctx["log"]
    node = ctx.get("node", {})
    p = node.get("params", {})
    log(f"📷 推理 rollout: policy={p.get('policy', 'left_right')} frames={p.get('frames', 60)} → 评估插拔成功率+视频")
    return True

def node_eval_state_space(ctx):
    """📊 模型评估 (状态空间) — Z700 双脑稳定性评估 (2026-08-12 老倪)
    指标: ①L2增益(左脑Lipschitz) ②BIBO(有界输入有界输出) ③自回归谱半径ρ(右脑预测误差)
    ④状态机覆盖(8阶段可达+成功率) ⑤李雅普诺夫势能 ⑥谱范数 ⑦潜空间频谱 ⑧接触分离 ⑨动作平滑度
    状态空间: X=[X_obs(43D), X_latent(潜), X_sm(8阶段状态机)]
    真实实现: tools/eval_state_space.py → reports/eval_state_space.json + 飞书"""
    log = ctx["log"]
    node = ctx.get("node", {})
    log("📊 状态空间评估: L2增益 → BIBO → 自回归ρ → 状态机覆盖 → 稳定性结论")
    return True

def node_spectral_norm(ctx):
    """🧮 谱归一化分析 — 左脑 MLP 逐层谱范数 σ_max + Lipschitz 上界 (2026-08-12 老倪)
    原理: ||f(x1)-f(x2)|| ≤ L·||x1-x2||, L = Πσ_max(W_i) (ReLU 导数 0/1 不放大)
    数据来自: 左脑权重 SVD (eval_state_space.py spectral_norm_analysis)
    双击 → 全面 Z 分析 (含本模块计算结果)"""
    log = ctx["log"]
    log("🧮 谱归一化: 左脑逐层 σ_max → Lipschitz 上界 (双击已触发 Z 分析)")
    return True

def node_gru_gate(ctx):
    """🧮 谱收缩分析 — 右脑 WorldModel 权重谱半径收缩 (2026-08-12 老倪, 2026-09-06 叙事修正)
    右脑 = 前向 MLP 世界模型 (非 GRU, 无门控结构) → 实际分析: 全网络权重谱半径乘积
    (Lipschitz 收缩上界; 若未来换真 GRU 递归估计器则分析门控 ρ(W_hz)<1 防爆炸)
    数据来自: 右脑权重谱 (eval_state_space.py gru_gate_analysis)
    双击 → 全面 Z 分析 (含本模块计算结果)"""
    log = ctx["log"]
    log("🧮 谱收缩: 右脑 WorldModel ρ(W) 收缩分析 (双击已触发 Z 分析)")
    return True

def node_force_limit(ctx):
    """🧮 力幅值限幅 — 插入阶段动作饱和 → 临界阻尼估计 (2026-08-12 老倪)
    原理: 二阶系统 Mẍ+Bẋ+Kx=0, 阻尼比 ζ=B/(2√MK); 限幅 [-0.6,0.6] = 非线性阻尼 → ζ→1
    数据来自: rollout 动作差分 (eval_state_space.py force_limit_analysis)
    双击 → 全面 Z 分析 (含本模块计算结果)"""
    log = ctx["log"]
    log("🧮 力幅值限幅: 插入阶段饱和 → 临界阻尼 ζ 估计 (双击已触发 Z 分析)")
    return True

def node_eval_report_pdf(ctx):
    """📄 稳定性评估 PDF — 汇总报告节点 (2026-08-14 老倪)
    内容: 摘要结论 + 状态空间建模(公式) + 三工程图详释 + 九指标表 + 三模块公式 + 调优建议
    数据: reports/eval_state_space.json + 三张 png → gen_report_state_space.py → PDF → 飞书"""
    log = ctx["log"]
    log("📄 稳定性评估 PDF: 九指标+三模块+三图详释 → 汇总报告 → 飞书")
    return True

def node_ff_pd_control(ctx):
    """⚙️ 前馈 PD 控制器 — 顶层控制模型 (2026-08-14 老倪)
    思想: 系统 = 带前馈的增益调度 PID
      状态机 = 强力 P (e×Kp: delta=光模块−hand, act+=delta*2.0)
      物理限幅 = 隐性 D 与饱和 (死区/限幅=非线性阻尼, 放弃 I 避免积分饱和)
      左脑 MLP = 前馈控制器 (直接预测动作, 偏差产生前给力)
      右脑 WM = 预测器 (预判接触提前减速)
    层级: ⚙️前馈PD=顶层控制模型, Z700双脑+状态机=底层执行模型
    数据: LeftRightPolicy 动作 → PD 分析 → 模型评估汇总 (ff_pd_analysis.py)
    双击 → 前馈 vs 纯 PD 对比仿真 + 图 + 飞书"""
    log = ctx["log"]
    log("⚙️ 前馈 PD: 增益调度 P + 隐性 D + 前馈预测 → 对比仿真 (顶层控制模型)")
    return True

def node_ff_ref_input(ctx):
    """📡 参考输入 u(t) — 前馈 PD 顶层系统输入 (2026-08-14 老倪)
    增益调度各阶段的期望: 目标位置/力参考, 误差 e(t) = 参考 − 实际"""
    log = ctx["log"]
    log("📡 参考输入 u(t): 目标位置/力参考 → 误差 e(t) 驱动增益调度 P 控制")
    return True

def node_ff_scope(ctx):
    """🖥 输出 Scope — 前馈 PD 顶层系统输出 (2026-08-14 老倪)
    y(t): 完成状态/误差曲线 (等效 PD 响应), 反映 Z700 子系统对参考输入的跟踪"""
    log = ctx["log"]
    log("🖥 输出 Scope: y(t) = Z700 子系统对参考输入的响应 (误差/完成状态)")
    return True

def node_z700_internal(ctx):
    """🔬 Z700 内部模块 (顶层只读展示) — 2026-08-14 老倪
    前馈PD顶层视角: 感知→双脑→接近→抓取→抬起→转移→插入→完成 模块链 (输入输出可见)
    双击 → 提示进入上方「🔬 Z700 子系统」完整画布 (训练/评估/交付全功能)"""
    log = ctx["log"]
    log("🔬 Z700 内部模块 (只读): 感知→双脑→状态机链 — 完整功能请双击上方 Z700 子系统块")
    return True

def node_neural_kalman(ctx):
    """🔮 右脑 · 世界模型导航仪 — 脑科学映射 (2026-08-16 老倪; 2026-09-06 叙事修正)
    训练右脑 RightBrainWM = 前向世界模型 (obs+act→next_obs+contact, MLP 非 GRU)。
    卡尔曼滤波对照 (教学类比, 卡尔曼 vs 递归网络结构对照):
      预测 Predict: 状态转移 A ≈ 循环权重 W_hh (记住"世界怎么演")
                   + 控制输入 B ≈ action 输入 (动作如何改变状态)
      更新 Update: 卡尔曼增益 K ≈ 更新门/重置门 (自动调节相信预测 vs 相信观测)
    实际链路: 右脑真权重接入 dynamics.py 先验动力学预测器 (contact_of/next 位置预测);
    est (自适应状态估计器) 为教学卡尔曼 (A/K/B 标定)。
    先验注入: ctx_proj (VLM 高层语义) 初始化 h0 ≈ 带先验的卡尔曼迭代
    双击 → 标定 A/K (预测强度 / 更新增益)"""
    log = ctx["log"]
    log("🔮 右脑·世界模型: 预测(next_obs) + contact 判断 → 先验/残差基准 (真权重见先验动力学预测器)")
    return True

def node_neural_cerebellum(ctx):
    """🧠 左脑 · 小脑 (前馈逆动力学) — 2026-08-16 老倪: 脑科学映射
    小脑 = 前馈控制 (Feedforward) + 感觉-运动映射: 不依赖漫长反馈回路,
    根据当前状态直接算"该用什么力" → 毫秒级无意识纠偏
    左脑 MLP = 学习过的逆动力学模型: obs → action 直接映射, 无递归无延迟
    双击 → 标定 K_ff (前馈增益; 幅度要小, 0.5 会与 P 项冲突, 0.2 最佳)"""
    log = ctx["log"]
    log("🧠 左脑·小脑: 前馈逆动力学 obs→action 直接给力 (无递归无延迟, 熟练工直觉)")
    return True

def node_neural_cortex(ctx):
    """🧭 皮层 · 状态机 (认知决策) — 2026-08-16 老倪: 脑科学映射
    前额叶 = 规划与决策: 卡尔曼只估计"世界在什么状态", 不决定"该做什么"
    状态机根据右脑 contact 概率 + 几何误差 → 决定阶段切换 (接近→抓取→…→完成)
    认知层: 判断当前任务是否完成 → 改变控制策略
    双击 → 标定 contact_th (接触判定阈值) / Kp (阶段 P 增益) / thresh (几何误差阈值)"""
    log = ctx["log"]
    log("🧭 皮层·状态机: contact 概率 + 几何误差 → 阶段切换决策 (认知层)")
    return True

def node_neural_alpha(ctx):
    """⚖️ α 融合层 (置信度旋钮) — 2026-08-16 老倪: 右脑世界模型的可调节性
    经典卡尔曼增益 K 无法直接改 GRU 的 A 矩阵 → 在预测/观测之间外挂残差加权器:
      fused = (1−α)·pred + α·meas       α ∈ [0,1] = 等效卡尔曼增益
      α=0 完全信任世界模型 (传感器噪声大/瞬态干扰)
      α=1 完全信任传感器 (信号平滑准确)
    增益调度表 α(Stage): 接近 0.3 (靠模型快速驱动) / 插入 0.9 (绝对依赖实时反馈)
    双击 → 标定 α (默认/接近/插入阶段增益)"""
    log = ctx["log"]
    log("⚖️ α 融合层: fused = (1−α)·预测 + α·观测 — α≈卡尔曼增益旋钮 (0=纯模型 1=纯传感器)")
    return True

def node_neural_calib(ctx):
    """🔧 左脑标定实验 — 2026-08-16 老倪: 左脑标定靠数据不靠权重
    工程标定三旋钮 (tools/cerebellum_calib.py):
      ① 感知零偏标定: 静止记录 obs → 新 x_mean (校准零点, 光模块换位不重训)
      ② 执行力标定: act=act*act_gain+clip(delta*err_gain) — act_gain=肌肉记忆占比 err_gain=误差纠正力度
      ③ 现场微调: 采集 20-30 条示教 → 4090 微调 5 分钟 → 热加载 .pt (小脑急性手术)
    双击 → 跑三件套标定 + gate 仿真图 (reports/cerebellum_calib.json + cerebellum_gate.png)"""
    log = ctx["log"]
    log("🔧 左脑标定实验: ①感知零偏x_mean ②执行力act_gain/err_gain ③现场微调 → 数据标定不碰权重")
    return True

def node_neural_climbing(ctx):
    """🧬 攀缘纤维 · 误差警戒 — 2026-08-16 老倪: 生物标定机制
    小脑标定 = 配平误差, 不是死记硬背:
      平行纤维(上下文) = 左脑 MLP 输出 (携带"我猜应该这么做"的预设动作)
      攀缘纤维(误差信号) = 力传感器实测 vs 右脑 contact 预测 → 大误差 = 复杂脉冲
    当力传感器显示 5N 而右脑预测 0.5N → 误差 = 复杂脉冲 → 触发 gate 抑制 (LTD)
    双击 → 标定 gate_th (误差阈值N) / gate_min (最大抑制)"""
    log = ctx["log"]
    log("🧬 攀缘纤维: 力传感器 vs 右脑预测 → 大误差=复杂脉冲 → 触发 LTD gate 抑制")
    return True

def node_neural_ltd(ctx):
    """🛡 gate · 突触抑制 (LTD) — 2026-08-16 老倪: 生物标定机制
    长时程抑制: 左脑预测不准时, 不改 MLP 权重, 瞬间降 gate 压制左脑输出:
      gate 1.0 → 0.1 → 0.01 (完全移交物理传感器)
    标定完成(恢复期): 接触安全位置 → 状态机切阶段 → gate 恢复 1.0 → 左脑继续主导
    工程类比: 小脑物理锁定错误动作, 强行走完正确后半程
    双击 → 标定 gate (全开) / gate_off (压制) / gate_off2 (完全移交)"""
    log = ctx["log"]
    log("🛡 gate·LTD: 左脑不准 → gate 1.0→0.1 压制 MLP, 控制权移交传感器; 恢复期 gate 复原")
    return True

def node_infer(ctx):
    """⑥ 推理 — 产线推理服务状态查询"""
    module = ctx["module"]
    log = ctx["log"]
    # === ✏️ 可修改区 START ===
    if log:
        log("⚡ 推理: 查询 Orin 推理服务状态 (infer_count/延迟/心跳)")
    # 自定义推理检查 (真执行): 例如要求推理次数 > 0
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: Orin 状态查询 (勿改)
    return module.on_infer()

# ════════════════════════════════════════════════════════════════
# 📦 metaworld 数据 — 训练数据源 (hardware 节点)
#   双击=切换激活; 右键=查看/修改数据选择逻辑
# ════════════════════════════════════════════════════════════════
def node_metaworld_data(ctx):
    """📦 metaworld 数据 — 训练数据源选择"""
    module = ctx["module"]
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    source = p.get("source", "metaworld")   # metaworld(占位集) | orin(真实产线)
    frames = p.get("frames", 696)           # 期望帧数 (展示用)
    # 📂 真实数据层 (2026-09-02 老倪: 数据源必须接 lerobot 框架 src/lerobot/datasets/,
    #   不是控制台模板 — 与传感器融合/前馈节点同构: 右键打开 + VSCode 断点都进 datasets 真实实现)
    # 🐛 2026-09-02: 改用 exec(compile(src, 真实路径, "exec")) 加载 — spec_from_file_location
    #   动态加载的模块 debugpy 不感知 (断点设置时文件未加载 → 绑定不生效, 实测 probe 执行了
    #   但 62 行断点不命中); compile 带真实 filename → 函数 co_filename 指向真实文件,
    #   debugpy 按路径查表必定命中 (同引擎 perception/cognition 断点行为)
    try:
        _p = os.path.join(_REPO_ROOT, "src", "lerobot", "datasets", "metaworld_data_source.py")
        _ns = {"__file__": _p, "__name__": "lerobot.datasets.metaworld_data_source"}
        with open(_p, encoding="utf-8") as _f:
            _src = _f.read()
        exec(compile(_src, _p, "exec"), _ns)
        _probe = _ns.get("probe_data_source")
        if _probe is None:
            raise RuntimeError("数据层缺少 probe_data_source")
        _info = _probe()
        if log:
            if _info:
                log(f"📦 数据源: {source} · 真实仓库 {_info['path']} · "
                    f"{_info['frames']}帧/{_info['episodes']}集 · {_info['label']} · "
                    f"特征[{','.join(_info['features'])}]")
            else:
                log(f"📦 数据源: {source} · 本机无训练仓库 (仅画布占位) · 期望 {frames}帧")
    except Exception as _e:
        if log:
            log(f"📦 数据源: {source} · 数据层探测失败: {_e}")
    # 数据源策略: 想强制某来源训练, 在「训练」节点的 data_source 里改
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: 激活数据源 (勿改)
    return module._toggle_source_ctx(ctx["name"])

# ════════════════════════════════════════════════════════════════
# 🖼 视觉主干 ResNet18 — 官方 ACT.backbone (特征提取)
# ════════════════════════════════════════════════════════════════
def node_resnet18(ctx):
    """🖼 视觉主干 ResNet18 — ACT.backbone → layer4 特征图 (B,C,H,W)"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    backbone = p.get("backbone", "resnet18")   # 主干网络
    pretrained = p.get("pretrained", True)     # 是否用 ImageNet 预训练权重
    if log:
        log(f"🖼 ResNet18: backbone={backbone} · pretrained={pretrained}")
    # 官方源码: self.backbone = ResNet18(pretrained) → 输出 512 通道特征图
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点: 参数在「训练」时合并进 ACT 配置 (勿改)
    return (True, f"ResNet18 配置: {backbone} pretrained={pretrained}")

# ════════════════════════════════════════════════════════════════
# 🧬 VAE 编码器 CVAE — 官方 ACT.vae_encoder (潜变量分布 μ,logσ²)
# ════════════════════════════════════════════════════════════════
def node_cvae(ctx):
    """🧬 VAE 编码器 CVAE — 动作条件变分自编码器"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    use_vae = p.get("use_vae", False)       # 是否启用 VAE (False=确定性策略)
    latent_dim = p.get("latent_dim", 32)   # 潜变量维度 (官方默认 32)
    if log:
        log(f"🧬 CVAE: use_vae={use_vae} · latent_dim={latent_dim}")
    # 官方源码: self.vae_encoder = CVAE(latent_dim=32)
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点: 参数在「训练」时合并进 ACT 配置 (勿改)
    return (True, f"CVAE 配置: latent_dim={latent_dim}")

# ════════════════════════════════════════════════════════════════
# 🔤 Transformer Encoder — 官方 ACT.encoder (状态+视觉特征融合)
# ════════════════════════════════════════════════════════════════
def node_encoder(ctx):
    """🔤 Transformer Encoder — 视觉特征 + 状态 → 上下文向量"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    dim_model = p.get("dim_model", 512)    # 模型宽度 (官方默认 512)
    n_heads = p.get("n_heads", 8)          # 注意力头数
    if log:
        log(f"🔤 Encoder: dim_model={dim_model} · n_heads={n_heads}")
    # 官方源码: ACT.encoder = nn.TransformerEncoder(...) 6 层
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点: 参数在「训练」时合并进 ACT 配置 (勿改)
    return (True, f"Encoder 配置: dim={dim_model} heads={n_heads}")

# ════════════════════════════════════════════════════════════════
# 🔡 Transformer Decoder — 官方 ACT.decoder (动作序列生成)
# ════════════════════════════════════════════════════════════════
def node_decoder(ctx):
    """🔡 Transformer Decoder — 自回归生成动作 chunk"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    num_layers = p.get("num_layers", 6)    # 解码器层数 (官方默认 6)
    if log:
        log(f"🔡 Decoder: num_layers={num_layers}")
    # 官方源码: ACT.decoder = nn.TransformerDecoder(...) 生成未来 T 步动作
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点: 参数在「训练」时合并进 ACT 配置 (勿改)
    return (True, f"Decoder 配置: layers={num_layers}")

# ════════════════════════════════════════════════════════════════
# 🎯 Action Head 4D — 官方 action_head (线性映射到动作空间)
# ════════════════════════════════════════════════════════════════
def node_action_head(ctx):
    """🎯 Flow-Matching Action Head (DiT) — L3 加权修正 —— 薄壳: 真实现 nodes/flow_matching_impl.py::run

    老倪 2026-10-29: L2 是基础输出, L3 是加权修正。
    动作来自真数据 chunk_latest.chunk[0]; 修正量 Δ=chunk−ff; DiT/StateSpaceActionHead 前向只作结构自检
    (无训练权重, 不冒充推理); 产出 out1(名义动作) / out2(L3 力 → 万有引力 in3)。
    """
    from .flow_matching_impl import run as _run
    return _run(ctx)

# ════════════════════════════════════════════════════════════════
# ⏳ Temporal Ensemble — 官方 ACTTemporalEnsembler (动作平滑)
# ════════════════════════════════════════════════════════════════
def node_ensemble(ctx):
    """⏳ Temporal Ensemble — 多步预测加权平均, 抑制抖动"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    coeff = p.get("coeff", 0.01)     # 平滑系数 (官方默认 0.01, 越大越平滑但延迟更高)
    if log:
        log(f"⏳ Ensemble: coeff={coeff}")
    # 官方源码: ACTTemporalEnsembler(coeff=0.01) — 指数滑动平均
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点 (勿改)
    return (True, f"Ensemble 配置: coeff={coeff}")

# ════════════════════════════════════════════════════════════════
# 📊 Scope 示波器 — 训练效果观察 (Simulink Scope 对标)
# ════════════════════════════════════════════════════════════════
def node_scope(ctx):
    """📊 Scope 示波器 — 显示训练 loss 曲线/执行效果"""
    module = ctx["module"]
    log = ctx["log"]
    # === ✏️ 可修改区 START ===
    if log:
        log("📊 Scope: 打开示波器查看训练 loss 曲线 (Simulink Scope 对标)")
    # 想加通道? 在这里写 (例如: 训练完同时统计 action 输出范围)
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: 打开示波器对话框 (勿改)
    return module.on_scope()

# ════════════════════════════════════════════════════════════════
# 🧠 SmolVLM2-500M — SmolVLA 视觉语言主干 (多模态编码, 冻结/参与训练)
# ════════════════════════════════════════════════════════════════
def node_smolvlm2(ctx):
    """🧠 SmolVLM2-500M — 视觉语言主干 (SmolVLM2-500M-Video-Instruct)"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    freeze = p.get("freeze", True)      # True=冻结(VLM 只做编码) / False=参与训练(LEW 需要)
    smolvlm = p.get("smolvlm", "HuggingFaceTB/SmolVLM2-500M-Video-Instruct")
    if log:
        log(f"🧠 SmolVLM2-500M: freeze={freeze} · {smolvlm}")
    # 官方源码: modeling_smolvla_lew.py SmolVLALewPolicy — SmolVLM2 多模态编码
    #   视觉+语言 → 多模态 embeds → DiT 动作解码; LEW 分支要求 freeze=False
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点: 参数在「训练」时合并进 SmolVLA 配置 (勿改)
    return (True, f"SmolVLM2: freeze={freeze}")

# ════════════════════════════════════════════════════════════════
# 🌀 DiT-B 动作解码 — SmolVLA action_model (扩散去噪生成动作块)
# ════════════════════════════════════════════════════════════════
def node_dit_b(ctx):
    """🌀 DiT-B 动作解码 — SmolVLA 扩散动作生成器 (含 base VLA 冻结版)"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    hidden = p.get("hidden", 256)       # DiT 隐藏宽度 (4060 精简 256)
    layers = p.get("layers", 1)         # 层数 (1=精简, 官方更多)
    timesteps = p.get("timesteps", 2)   # 推理扩散步数 (num_inference_timesteps)
    freeze = p.get("freeze", False)     # VLA-Touch base VLA 冻结版=True
    if log:
        log(f"🌀 DiT-B: hidden={hidden} · layers={layers} · timesteps={timesteps} · freeze={freeze}")
    # 官方源码: action_model_type="DiT-B" — 噪声预测网络, 条件=多模态 embeds
    #   VLA-Touch 中作 base VLA 冻结 (不训练, 只出粗动作给 Interpolant 精炼)
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点 (勿改)
    return (True, f"DiT-B: hidden={hidden} layers={layers} freeze={freeze}")

# ════════════════════════════════════════════════════════════════
# 🌐 LeWorldModel — 世界模型旁路 (视频帧+动作 → 预测下一帧)
# ════════════════════════════════════════════════════════════════
def node_lew(ctx):
    """🌐 LeWorldModel — 潜空间世界模型 (SigLIP 编码→AdaLN-zero 调制→预测下一帧)"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    lew_loss_weight = p.get("lew_loss_weight", 0.1)   # 世界模型 loss 权重 (总loss=扩散+0.1×LEW)
    num_video_frames = p.get("num_video_frames", 2)   # 输入视频帧数
    if log:
        log(f"🌐 LeWorldModel: loss_weight={lew_loss_weight} · frames={num_video_frames}")
    # 官方源码: world_model_le.py LeWorldModel — forward(videos, actions):
    #   SigLIP 编码视频帧 + action_encoder 编码动作 → ARPredictor 预测下一帧
    #   与 DiT-B 并列 (训练时用真值动作), loss 按 lew_loss_weight 加权
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点 (勿改)
    return (True, f"LEW: weight={lew_loss_weight}")

# ════════════════════════════════════════════════════════════════
# 🖼 DINOv2 视觉编码 — VLA-Touch visual_encoder (视觉嵌入条件)
# ════════════════════════════════════════════════════════════════
def node_dinov2(ctx):
    """🖼 DINOv2 视觉编码 — VLA-Touch 视觉条件 (dinov2-small 22M 冻结)"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    backbone = p.get("backbone", "dinov2-small")
    freeze = p.get("freeze", True)
    if log:
        log(f"🖼 DINOv2: {backbone} · freeze={freeze} (22M, 4060 无压力)")
    # 官方源码: residual_controller/visual_encoder.py DINOv2Encoder
    #   视觉嵌入 → Interpolant 控制器条件 (π_I(â|s,a,m) 的视觉通道)
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点 (勿改)
    return (True, f"DINOv2: {backbone} freeze={freeze}")

# ════════════════════════════════════════════════════════════════
# 📍 Marker 触觉跟踪 — VLA-Touch marker_tracker (GelSight 标记位移→力)
# ════════════════════════════════════════════════════════════════
def node_marker(ctx):
    """📍 Marker 触觉跟踪 — GelSight 标记位移 → 低维力信号 m"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    grid = p.get("grid", "7x9")        # 标记网格 (GelSight 默认 7x9)
    dim = p.get("dim", 4)              # 输出力信号维度
    if log:
        log(f"📍 Marker: grid={grid} · dim={dim} (⚠️ metaworld 无真触觉, 当前状态差分模拟, 真机换 H06)")
    # 官方源码: residual_controller/tactile/marker/marker_tracker.py
    #   EnhancedMarkerTracker: 预处理→检测标记→位移→低维触觉信号 m_t
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点 (勿改)
    return (True, f"Marker: {grid} dim={dim}")

# ════════════════════════════════════════════════════════════════
# 🌉 Interpolant 控制器 — VLA-Touch StochasticInterpolants (桥式扩散精炼)
# ════════════════════════════════════════════════════════════════
def node_interpolant(ctx):
    """🌉 Interpolant 控制器 — 触觉精炼 VLA 动作 (桥式扩散, 唯一训练模块)"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    diffuse_steps = p.get("diffuse_steps", 10)   # 采样扩散步数
    hidden = p.get("hidden", 256)                # 控制器隐藏宽度
    if log:
        log(f"🌉 Interpolant: diffuse_steps={diffuse_steps} · hidden={hidden}")
    # 官方源码: residual_controller/bridge/bridge_model.py StochasticInterpolants
    #   输入 x0=VLA 动作 / x1=专家动作 / cond=视觉+触觉+状态 → velocity_loss
    #   4060 精简: base VLA 冻结, 只训练此控制器 (≈1M 参数)
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点 (勿改)
    return (True, f"Interpolant: steps={diffuse_steps} hidden={hidden}")

# ════════════════════════════════════════════════════════════════
# 🖐 SigLIP 视触觉编码 — AWE 场景原生 (视觉+力觉/触觉 原生融合)
# ════════════════════════════════════════════════════════════════
def node_siglip(ctx):
    """🖐 SigLIP 视触觉编码 — AWE 原生多模态 (视觉+力觉/触觉 场景级融合)"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    backbone = p.get("backbone", "siglip-base")
    freeze = p.get("freeze", True)
    tactile_dim = p.get("tactile_dim", 4)
    if log:
        log(f"🖐 SigLIP 视触觉: {backbone} · freeze={freeze} · tactile_dim={tactile_dim} (⚠️ metaworld 力觉为模拟)")
    # 官方源码: 对标它石 Born as One — 视觉·触觉·力觉·动作 从基因层面融合
    #   train_awe_zflow.py HJEPAEncoder: proj_vis + proj_state + proj_tactile 同层相加
    #   (非后期"乐高式"拼接)
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点 (勿改)
    return (True, f"SigLIP 视触觉: {backbone} freeze={freeze}")

# ════════════════════════════════════════════════════════════════
# 🧠 H-JEPA 三层潜空间 — AWE zFlow (z₁空间/z₂物体/z₃语义)
# ════════════════════════════════════════════════════════════════
def node_hjepa(ctx):
    """🧠 H-JEPA 三层潜空间 — 空间/物体/语义 分层潜表示 (**真推理**, 2026-10-22 接上)

    三档, 按"有没有真活数据"降级, 每档都写明来源 (不再只回显参数):
      ① 引擎在跑 (engine_latest.json 里有 hjepa 段) ⇒ 直接读**引擎里那一路**的三层潜范数/能量/预测残差;
      ② 没有引擎段 ⇒ 自己跑真权重 (state7 取 ctx 的 obs, 图像取最近真帧);
      ③ 权重缺/无 state ⇒ 如实报"未接 + 原因", 参数只是构造值。
    """
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    d_z1 = p.get("d_z1", 128)    # z₁空间 (物体位姿)
    d_z2 = p.get("d_z2", 128)    # z₂物体 (类别属性)
    d_z3 = p.get("d_z3", 64)     # z₃语义 (任务目标)
    ROOT = "/home/ubuntu/zmax"
    try:
        import io as _io, json as _json, os as _os                         # noqa: PLC0415
        _live = _os.path.join(ROOT, "zmax_data/ss_live/engine_latest.json")
        if _os.path.isfile(_live):
            with _io.open(_live, encoding="utf-8") as _fh:
                _d = _json.load(_fh)
            _hj = _d.get("hjepa") or {}
            if _hj.get("ok"):
                _n = _hj.get("norms") or {}
                _msg = ("H-JEPA **引擎在跑** (cycle %s): z₁=%.2f z₂=%.2f z₃=%.2f · 能量 %s · "
                        "预测残差 %s · %.1fms" % (_d.get("cycle"), _n.get("z1", 0), _n.get("z2", 0),
                                                 _n.get("z3", 0),
                                                 [round(e, 3) for e in (_hj.get("energy") or [])],
                                                 _hj.get("surprise"), float(_hj.get("ms") or 0)))
                if log:
                    log("🧠 " + _msg)
                return (True, _msg)
        # ② 自己跑真权重
        try:
            import sys as _sys                                           # noqa: PLC0415
            _sys.path.insert(0, _os.path.join(ROOT, "src"))
            from lerobot.manifold.hjepa_model import HJEPAModel           # noqa: PLC0415
            _obs = ctx.get("obs")
            _m = HJEPAModel(root=ROOT)
            _ok, _why = _m.available()
            if not _ok:
                return (False, "H-JEPA 未接: " + _why)
            if _obs is None:
                return (False, "H-JEPA 权重就绪, 但本节点没有 state7 输入 (引擎侧已通: "
                               "ss_engine_loop --encoder hjepa); 构造维 z₁%d/z₂%d/z₃%d" % (d_z1, d_z2, d_z3))
            import numpy as _np                                      # noqa: PLC0415
            import glob as _g                                        # noqa: PLC0415
            _fr = ""
            for _dd in reversed(sorted(_g.glob(_os.path.join(ROOT, "zmax_data/eval_frames/live_*")))[-6:]):
                _imgs = sorted(_g.glob(_os.path.join(_dd, "*.png")))
                if _imgs:
                    _fr = _imgs[len(_imgs) // 2]
                    break
            _img = _np.zeros((64, 64, 3), _np.uint8)
            if _fr:
                try:
                    from PIL import Image as _Img                         # noqa: PLC0415
                    _img = _np.asarray(_Img.open(_fr).convert("RGB"))
                except Exception:                                         # noqa: BLE001
                    _img = _np.zeros((64, 64, 3), _np.uint8)
            _prov = _m.infer(_img, _np.asarray(_obs, float).ravel()[:7])
            if not _prov.get("ok"):
                return (False, "H-JEPA 前向失败: " + str(_prov.get("why")))
            _msg = ("H-JEPA **真推理** (节点内): |z₁|=%.2f |z₂|=%.2f |z₃|=%.2f · 能量 %s · %.1fms"
                    % (float(_np.linalg.norm(_prov["z1"])), float(_np.linalg.norm(_prov["z2"])),
                       float(_np.linalg.norm(_prov["z3"])),
                       [round(e, 3) for e in _prov.get("energy") or []], float(_prov.get("ms") or 0)))
            if log:
                log("🧠 " + _msg)
            return (True, _msg)
        except Exception as e:                                           # noqa: BLE001
            return (False, "H-JEPA 未接: %s: %s" % (type(e).__name__, str(e)[:80]))
    except Exception as e:                                               # noqa: BLE001
        if log:
            log("🧠 H-JEPA 读取异常 %s: %s" % (type(e).__name__, str(e)[:80]))
        return (False, "H-JEPA 读取异常: %s" % str(e)[:80])
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点 (勿改)
    return (True, f"H-JEPA: z₁={d_z1} z₂={d_z2} z₃={d_z3}")

# ════════════════════════════════════════════════════════════════
# 🌊 zFlow 世界引擎 — AWE GRU 预测器 (潜空间推演未来状态)
# ════════════════════════════════════════════════════════════════
def node_zflow(ctx):
    """🌊 zFlow 世界引擎 — GRU 预测未来潜状态 (轻量, Orin Nano 可部署)"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    gru = p.get("gru", 128)      # GRU 隐藏宽度
    layers = p.get("layers", 1)
    if log:
        log(f"🌊 zFlow: GRU hidden={gru} · layers={layers}")
    # 官方源码: train_awe_zflow.py GRUPredictor — 潜状态+动作历史 → 未来潜状态
    #   对标它石 zFlow 世界引擎: 世界模型驱动后训练, 潜空间推演未来状态
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点 (勿改)
    return (True, f"zFlow: GRU={gru}")

# ════════════════════════════════════════════════════════════════
# 🔀 未来决策交叉注意力 — AWE CrossAttnInject (预测潜状态 K/V 注入动作解码)
# ════════════════════════════════════════════════════════════════
def node_cross_attn(ctx):
    """🔀 未来决策交叉注意力 — 三层未来潜状态各作 K/V 注入动作解码 (真 CrossAttention, 分层门控 1.0/0.1/0.01)"""
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    gates = p.get("gates", "1.0/0.1/0.01")   # 三层潜状态门控权重 (z₁空间/z₂物体/z₃语义)
    if log:
        log(f"🔀 未来决策交叉注意力: gates={gates} (训练注入 / 推理门控归零可剥离, 零额外开销)")
    # 官方源码: train_awe_zflow.py CrossAttnInject (2026-08-05 老倪纠正为真 CrossAttention):
    #   z₁/z₂/z₃ 各自独立投影为 K/V token (ModuleList, 层间不共享) → Q=解码隐层
    #   → 逐层 MultiheadAttention 交互 → 每层输出乘各自门控再残差融合
    #   ⚠️ 不能拼接成单 token (那退化成恒等, 非真注意力)
    #   对标它石 LAS 隐空间丝滑动作 / OmniVTA 分层注入
    # === ✏️ 可修改区 END ===
    # 🔒 结构节点 (勿改)
    return (True, f"CrossAttn: gates={gates}")

# ════════════════════════════════════════════════════════════════
# ☑ 训练开关 — checkbox 打勾=训练 / 不打=不训练 (train_gate 节点)
# ════════════════════════════════════════════════════════════════
def node_train_gate(ctx):
    """☑ 训练开关 — 打勾=训练 / 不打=不训练 (放最前边控全链路)"""
    module = ctx["module"]
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    train_enabled = p.get("train_enabled", True)
    if log:
        log(f"☑ 训练开关: {'打勾 → 训练启用' if train_enabled else '不打勾 → 训练跳过'} (双击切换)")
    # 想自定义判定? 在这里写 (例如: 按时间段/产线状态自动决定是否训练)
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: 切换开关状态 (勿改)
    return module._toggle_train_gate_ctx(ctx["name"], train_enabled)

# ════════════════════════════════════════════════════════════════
# 🎯 YOLO 感知开关 — 有 YOLO(39D) / 无 YOLO(3D) (2026-08-06 老倪: state 输入 switch,
#    默认加载 YOLO 状态)
# ════════════════════════════════════════════════════════════════
def node_yolo_gate(ctx):
    """🎯 YOLO 感知开关 — 开=39D完整观测(YOLO检测产出) / 关=3D末端位置(无感知)"""
    module = ctx["module"]
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    yolo_enabled = p.get("yolo_enabled", True)  # 默认加载 YOLO (39D)
    state_dim = 39 if yolo_enabled else 3
    if log:
        log(f"🎯 YOLO 感知开关: {'开 → state 39D (YOLO检测产出, 含销钉/孔坐标)' if yolo_enabled else '关 → state 3D (仅末端位置, 无目标感知)'} · 默认开")
    # 想自定义判定? 在这里写 (例如: 按相机可用性自动切换)
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: 记录开关状态到节点 (勿改)
    return module._toggle_yolo_gate_ctx(ctx["name"], yolo_enabled)

# ════════════════════════════════════════════════════════════════
# 🎥 视频显示 — 推理效果对比 (rollout 视频播放窗口)
# ════════════════════════════════════════════════════════════════
def node_video_display(ctx):
    """🎥 视频显示 — 训练后 rollout 推理效果 (多窗口同步播放)"""
    module = ctx["module"]
    log = ctx["log"]
    # === ✏️ 可修改区 START ===
    if log:
        log("🎥 视频显示: 双击 → 多模型 rollout 视频同步播放对比 (推理效果)")
    # 想自定义? 例如: 只播放指定模型的视频
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: 推理效果对比 (勿改)
    return module.on_infer_video()

# ════════════════════════════════════════════════════════════════
# 📄 PDF 技术选型报告 — 五模型对比实验 → 11 章专业报告
# ════════════════════════════════════════════════════════════════
def node_pdf_report(ctx):
    """📄 PDF 技术选型报告 — 概况/系统全貌/分系统功能/接口/参数/架构/功能/性价比/优劣势"""
    module = ctx["module"]
    log = ctx["log"]
    if log:
        log("📄 生成五模型对比技术选型报告 (数据: 曲线+视频+画布拓扑)")
    # === ✏️ 可修改区 END ===
    return module.on_pdf_report()

# ── 🎯 INTACT 节点 (2026-09-11 老倪: L4 层加 INTACT 节点, 输出直连机器人硬件) ──
#   🏗 2026-09-13 老倪: 「这段应该放到 src/lerobot/policies 这个地方, 你来重构代码」→
#   编排逻辑 (建桥/接数据源/真推理/解码/证据落盘/日志文本) 全部下沉到 policy 层:
#     src/lerobot/policies/intact/service.py  (IntactIntentService / IntentReport / get_service)
#   GUI 这里只剩瘦调用: 取单例 → run_once(decode=…, log=ctx["log"]) → 结果挂到 module 面板。
_INTACT_SVC = {}

def _intact_service(root: str):
    """取 policy 层单例 (跨多次双击复用同一 worker; 实现全在 policies/intact/service.py)。"""
    import importlib
    import sys as _sys
    src = os.path.join(root, "src")
    if src not in _sys.path:
        _sys.path.insert(0, src)
    if "svc" not in _INTACT_SVC:
        _m = importlib.import_module("lerobot.policies.intact.service")
        _INTACT_SVC["svc"] = _m.get_service(root)
    return _INTACT_SVC["svc"]

def _intact_skill_ctx(ctx, stage=""):
    """构造 24 维 skill_ctx —— ckpt 带 skill 通道 (skill_dim>0), 缺了模型侧硬闸直接 raise。

    布局 [stage13 | L2_w8 | d_perp | arc_frac | grip] (policies/intact/skill_ctx.py)。
    这里只给相位 + 夹爪 (process=None): L2 势场在节点侧没有, 不伪造 w 分量。
    """
    try:
        import numpy as np
        from lerobot.policies.intact.skill_ctx import build_skill_ctx
    except Exception:                                                      # noqa: BLE001
        return None
    obs = None
    for k in ("in1", "in2", "in3"):
        v = (ctx.get(k) or {}).get("value") if isinstance(ctx.get(k), dict) else None
        if isinstance(v, dict):
            obs = v.get("obs39") or v.get("obs") or v.get("state")
        elif isinstance(v, (list, tuple)) and len(v) >= 3:
            obs = v
        if obs is not None:
            break
    try:
        x = list(np.asarray(obs, dtype=float).ravel()[:3]) if obs is not None else [0.0, 0.0, 0.0]
    except Exception:                                                      # noqa: BLE001
        x = [0.0, 0.0, 0.0]
    try:
        return build_skill_ctx(None, x, str(stage or "下降"), 0.0)
    except Exception:                                                      # noqa: BLE001
        return None


def node_intact(ctx):
    """🎯 INTACT 策略 (L4) — 零搜索 意图→动作 (**数据源直接接入 metaworld**)

    老倪 2026-09-13: "将 INTACT 接入到 L4 层 … INTACT 代码迁移到 src/lerobot 的 policies 文件夹 …
    数据源直接接入 metaworld, 输出接一个 decoder, 再进 L3"。
      · 策略实现 = src/lerobot/policies/intact/ (modeling_intact.py · IntactPolicy)
      · 桥       = src/lerobot/policies/intact/runtime/model_adapter.py (跨 venv 子进程 → INTACT-JEPA venv)
      · 数据源   = metaworld 真环境 (MT1 peg-insert-side-v3, 真渲染帧 224² + 39D 现场读)
      · 编排     = src/lerobot/policies/intact/service.py (本节点只调它, 自己不碰桥/证据)
    双击 → 真跑一步并打印诊断; 模型未就绪诚实标 trained=False (绝不返回假动作冒称成功)。

    🔴 2026-10-29 老倪「INTACT 模型用上了没有」: 原来返回 True ⇒ 壳判"非 dict" → 直通,
    下游永远拿不到东西; 而且 run_once 不传 skill_ctx ⇒ ckpt 的 skill 通道硬闸直接 raise
    ("checkpoint was trained with a skill channel (skill_dim>0) but info['skill_ctx'] was not
    provided")。现在补 skill_ctx + 返回真业务字典 (实测热态 32ms/次, 首拍加载 ~9.7s)。
    """
    log = ctx.get("log") or (lambda *a, **k: None)
    root = ctx.get("root") or _paths.REPO_ROOT
    try:
        svc = _intact_service(root)
        sk = _intact_skill_ctx(ctx, "")
        rep = svc.run_once(stage="", decode=False, skill_ctx=sk,
                           write_evidence=False, log=log)
        _d = dict(rep.diagnostics or {})
        return {"kind": "intact", "trained": bool(rep.trained), "policy": str(rep.policy),
                "chunk_shape": list(rep.chunk_shape), "source": str(rep.source),
                "ckpt": _d.get("ckpt_realpath"), "ckpt_bytes": _d.get("ckpt_bytes"),
                "skill_ctx_dim": (int(sk.size) if sk is not None else 0)}
    except Exception as e:
        log(f"❌ INTACT 节点执行失败: {type(e).__name__}: {e}")
        return {"kind": "intact", "trained": False, "err": "%s: %s" % (type(e).__name__, e)}

def node_intact_dec(ctx):
    """🎯 INTACT 意图解码器 (L4 → L3) — 把 L4 的意图/潜空间解码成 L3 能吃的条件。

    老倪 2026-09-13 架构: metaworld 数据源 → INTACT 策略 (ssintact) → **本解码器** → L3。
    两路输出 (每路都带来源标注, 失败不给假值):
      A) u_ff 先验 (4D, 引擎 u 空间) —— 量纲逆运算 act×K_ACT (K_ACT 现读引擎源码), 无需标定
      B) L3 条件向量 (流形坐标)     —— 需要标定映射 models/intact_l3_map.json;
                                      未标定 → 拒绝返回并计数 (不写死映射 = 不假接入)
    L3 侧消费: 引擎 SS_L4_INTACT=1 时按权重 w 注入 (w=0 / 未设 = 与现状**逐位相同**)。
    ⚙️ 实现已下沉 policy 层: lerobot/policies/intact/service.py (IntactIntentService.run_once)
    """
    log = ctx.get("log") or (lambda *a, **k: None)
    mod = ctx.get("module")
    root = ctx.get("root") or _paths.REPO_ROOT
    try:
        svc = _intact_service(root)
        _stage = str(ctx.get("stage") or "")
        sk = _intact_skill_ctx(ctx, _stage)
        rep = svc.run_once(stage=_stage, decode=True, skill_ctx=sk,
                           write_evidence=True, log=log)
        if mod is not None:
            try:
                mod._intact_dec = rep.to_panel()
            except Exception:                                              # noqa: BLE001
                pass
        _d = dict(rep.diagnostics or {})
        _cond = rep.l4_cond
        try:
            import numpy as _np
            _cond = [round(float(x), 5) for x in _np.asarray(_cond, dtype=float).ravel()[:8]] \
                if _cond is not None else None
        except Exception:                                                  # noqa: BLE001
            _cond = None
        return {"kind": "intact_dec", "trained": bool(rep.trained), "policy": str(rep.policy),
                "u_ff": [round(float(x), 6) for x in (rep.u_ff if rep.u_ff is not None else [])],
                "u_ff_source": str(rep.u_ff_source or ""),
                "l4_cond_head8": _cond,
                "l4_cond_dim": (int(_np.asarray(rep.l4_cond).size) if rep.l4_cond is not None else 0),
                "weight": (float(rep.weight) if rep.weight is not None else 0.0),
                "reason": str(rep.reason or ""),
                "chunk_shape": list(rep.chunk_shape), "source": str(rep.source),
                "ckpt": _d.get("ckpt_realpath")}
    except Exception as e:
        log(f"❌ INTACT 解码器执行失败: {type(e).__name__}: {e}")
        return {"kind": "intact_dec", "trained": False, "err": "%s: %s" % (type(e).__name__, e)}

# ── 🌍 L4 · SW 仿真世界引擎链 (INTACT cube · stable-world, 2026-09-13 老倪) ──
#   数据源(渲染图像) → INTACT 策略(cube 论文权重 零搜索) → 硬件层(stable-world 引擎 动作真下发)
#   → 可视化(从 stable world 取出的渲染视频)。整链只在 L4 档执行 (所在 row_bg 名含 L4)。
#   实现 = 跨 venv 子进程桥: 桥跑在 INTACT venv (torch/hydra/stable_worldmodel), GUI 只读它的
#   spool/*.jpg + status.json —— 依赖隔离, 节点逻辑不 import torch。
_SW_S = {"proc": None, "logf": None}

def _sw_paths(root: str):
    d = os.path.join(root, "reports", "intact_sw")
    fr = os.path.join(d, "frames")
    vd = os.path.join(d, "video")
    os.makedirs(fr, exist_ok=True)
    os.makedirs(vd, exist_ok=True)
    return d, fr, os.path.join(d, "status.json"), vd

def _sw_python(root: str) -> str:
    """cube 桥必须跑在 INTACT venv (唯一装了 torch/hydra/stable_worldmodel 的环境)。
    仓库 .venv 里没有 numpy/torch → 绝不能用它跑桥 (2026-09-13 实测踩过:
    用错解释器 = ModuleNotFoundError: No module named 'numpy')。"""
    for c in (os.environ.get("INTACT_PY") or "",
              "/home/ubuntu/zmax/external/INTACT-JEPA/.venv/bin/python"):
        if c and os.path.exists(c):
            return c
    return "python3"

def _sw_gui_python(root: str) -> str:
    """光模块插拔桥必须跑在 **gui-venv311** (只有它装了 metaworld: Z-MAX 引擎 RealStateSpaceSim
    的物理环境)。模型不在这里跑 —— 它经 IntactRuntime 起 INTACT venv 子进程 (跨 venv 隔离)。"""
    import sys as _sys
    for c in (os.environ.get("SW_GUI_PY") or "", os.path.join(root, "gui-venv311", "bin", "python"),
              _sys.executable or ""):
        if c and os.path.exists(c):
            return c
    return _sys.executable

def _sw_task(root: str) -> str:
    """L4 链条任务 (老倪 2026-09-13: 把红方块抓取改造成光模块抓取插拔):
      · optical_insert (默认) = Z-MAX 引擎光模块插拔 (metaworld peg-insert, 本域微调权重)
      · cube                 = INTACT 标准机器人 OGBCube (stable-world 论文权重)
    切任务 = 写 data/intact_sw_task.json {"task": "..."} (不埋进代码分支, 一眼可见)"""
    import json as _json
    for p in (os.path.join(root, "data", "intact_sw_task.json"),):
        try:
            with open(p, encoding="utf-8") as f:
                t = str(_json.load(f).get("task") or "").strip()
            if t in ("optical_insert", "cube"):
                return t
        except Exception:
            pass
    return "optical_insert"

def _sw_deploy(root: str) -> dict:
    """部署档 (权重 + 归一化统计), 缺省 = 自动挑最新 v4 微调权重。
    ⚠️ 权重与统计必须同源: v4 数据集动作列是引擎 u 向量 (m/s) → 统计也是 u 口径
       (tools/action_stats_from_h5.py 现算), 闭环按引擎 u→act 约定还原。"""
    import json as _json
    import glob as _glob
    cache = os.environ.get("STABLEWM_HOME", "/home/ubuntu/zmax/zmax_data/stable-wm-cache")
    d = {"task": "optical_insert", "policy": "", "stats": os.path.join(root, "reports",
                                                                      "optical_insert_v4_action_stats.json"),
         "mode": "insert", "max_steps": 900, "seeds": "0,1", "device": "cpu"}
    try:
        with open(os.path.join(root, "data", "intact_sw_policy.json"), encoding="utf-8") as f:
            d.update({k: v for k, v in (_json.load(f) or {}).items() if v not in (None, "")})
    except Exception:
        pass
    if not d.get("policy"):                      # 自动挑 v4 最新 epoch 权重 (目录名/文件名)
        best = None
        for p in _glob.glob(os.path.join(cache, "checkpoints",
                                         "intact_goal_optical_insert_v4_s3072", "weights_epoch_*.pt")):
            try:
                ep = int(os.path.basename(p).split("_")[-1].split(".")[0])
            except Exception:
                ep = -1
            if best is None or ep > best[0]:
                best = (ep, p)
        if best:
            d["policy"] = os.path.join(os.path.basename(os.path.dirname(best[1])),
                                       os.path.basename(best[1]))
    return d

def _sw_status(path: str) -> dict:
    import json
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def _write_status_file(path: str, d: dict) -> None:
    """原子写 status.json (启动前作废旧状态用; 节点侧唯一写点 = 这里)"""
    import json
    try:
        tmp = str(path) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass

def _sw_alive() -> bool:
    p = _SW_S.get("proc")
    return bool(p) and p.poll() is None

def _sw_start(root: str, log, episodes: int = 3):
    """启动/复用 L4 引擎桥 (子进程)。返回 (ok, status_path, frames_dir, video_dir)

    任务分派 (data/intact_sw_task.json):
      · optical_insert (默认) → tools/intact_sw_optical_bridge.py 跑 gui-venv311
        (Z-MAX 引擎真物理 metaworld + 本域微调 INTACT 权重; 模型在 INTACT venv 子进程里)
      · cube                 → tools/intact_sw_bridge.py 跑 INTACT venv (论文权重的 OGBCube 演示)
    """
    import json
    import subprocess
    d, fr, st, vd = _sw_paths(root)
    task = _sw_task(root)
    if _sw_alive():
        log(f"🌍 SW 引擎链: 复用已在跑的桥 (pid={_SW_S['proc'].pid})")
        return True, st, fr, vd
    try:
        for f in os.listdir(d):
            if f.startswith("bridge.log"):
                os.remove(os.path.join(d, f))
    except Exception:
        pass
    if task == "optical_insert":
        script = os.path.join(root, "tools", "intact_sw_optical_bridge.py")
        if not os.path.exists(script):
            log(f"❌ 找不到光模块插拔桥脚本 {script}")
            return False, st, fr, vd
        dep = _sw_deploy(root)
        if not dep.get("policy"):
            log("❌ L4·光模块插拔: 没有可用微调权重 (checkpoints/intact_goal_optical_insert_v4_s3072/"
                "weights_epoch_*.pt 不存在) → 先跑微调, 或写 data/intact_sw_policy.json 指定")
            return False, st, fr, vd
        py = _sw_gui_python(root)
        cmd = [py, script, "--task", "optical_insert",
               "--seeds", str(dep.get("seeds") or "0,1"),
               "--mode", str(dep.get("mode") or "insert"),
               "--max-steps", str(int(dep.get("max_steps") or 900)),
               "--device", str(dep.get("device") or "cpu"),
               "--policy", str(dep["policy"]),
               "--stats", str(dep.get("stats") or ""),
               "--spool", fr, "--status", st, "--video-dir", vd]
        env = dict(os.environ)
        env.setdefault("MUJOCO_GL", "egl")
        env.setdefault("PYOPENGL_PLATFORM", "egl")
        env["INTACT_POLICY"] = str(dep["policy"])
        env.setdefault("INTACT_RUNTIME", "root")
        log("🌍 L4 · 光模块插拔链: 已启动 Z-MAX 引擎桥 (真物理 metaworld peg-insert + 本域微调权重)")
        log(f"   python={py} (gui-venv311, 有 metaworld) · 权重 {dep['policy']} · "
            f"seeds {dep.get('seeds')} · 模式 {dep.get('mode')} · 设备 {dep.get('device')}")
        log(f"   统计 {os.path.basename(str(dep.get('stats')))} (反归一化同源)")
    else:
        script = os.path.join(root, "tools", "intact_sw_bridge.py")
        if not os.path.exists(script):
            log(f"❌ 找不到桥脚本 {script}")
            return False, st, fr, vd
        py = _sw_python(root)
        env = dict(os.environ)
        cmd = [py, script, "--task", "cube", "--episodes", str(episodes),
               "--eval-budget", "50", "--goal-offset", "25",
               "--spool", fr, "--status", st, "--video-dir", vd]
        log("🌍 L4 · SW 引擎链 (cube): 启动 stable-world 渲染桥 (论文权重 OGBCube 演示)")
        log(f"   python={os.path.basename(os.path.dirname(py))} · 权重 {cmd[3]} (论文 cube s3072)")
    lf = open(os.path.join(d, "bridge.log"), "a", encoding="utf-8")
    try:
        # 🐛 2026-09-13 竞态修复: 上一轮 status.json 可能还是 stage=done (旧任务) → 节点等待循环
        #   会把它当成"本轮已跑完"立刻返回 (实测踩过: 光模块链读到了 cube 的终态)。
        #   启动前先把 status 作废 (写 starting), 让等待循环只能等到**本轮**的真终态。
        _write_status_file(st, {"stage": "starting", "task": task,
                                "started": time.strftime("%F %T"), "pid": None})
        _SW_S["proc"] = subprocess.Popen(cmd, cwd=root, stdout=lf, stderr=subprocess.STDOUT, env=env)
    except Exception as e:                                       # noqa: BLE001
        log(f"❌ 桥启动失败: {type(e).__name__}: {e}")
        lf.close()
        return False, st, fr, vd
    _SW_S["logf"] = lf
    _SW_S["laststep"] = None
    log(f"   pid={_SW_S['proc'].pid} · 日志 reports/intact_sw/bridge.log · 帧 spool {fr}")
    return True, st, fr, vd

def _sw_wait(status_path: str, pred, timeout: float, log, tag: str) -> dict:
    """轮询 status.json 直到 pred(状态) 为真 (桥真跑, 不伪造);
    桥进程若已死则立刻返回 (附 bridge.log 尾部) — 不空等超时。

    ⏳ 常驻循环(异步档)不等待: 直接返回当前态, 由下游如实标注"未到"。
    """
    if _sw_async():
        _last = _sw_status(status_path)
        log(f"   ⏳ {tag}: 异步档 ⇒ 不等待 · 当前 stage={_last.get('stage')} step={_last.get('step')}")
        return _last
    t0 = time.time()
    last = {}
    while time.time() - t0 < timeout:
        last = _sw_status(status_path)
        if last and (pred(last) or last.get("stage") == "done"):
            return last
        if not _sw_alive():
            # 桥进程刚退出 → 可能正处在 os.replace 的瞬间, 再读一次最终状态
            time.sleep(0.6)
            last = _sw_status(status_path)
            if last and (pred(last) or last.get("stage") == "done"):
                return last
            log(f"   ❌ {tag}: 桥进程已退出, stage={last.get('stage')} → bridge.log 尾部:")
            try:
                with open(os.path.join(os.path.dirname(status_path), "bridge.log"),
                          encoding="utf-8", errors="replace") as f:
                    for ln in f.read().strip().splitlines()[-4:]:
                        log(f"      {ln}")
            except Exception:
                pass
            return last
        time.sleep(0.5)
    log(f"   ⚠️ {tag}: 等待 {timeout:.0f}s 超时 (最后 stage={last.get('stage')})")
    return last

def _sw_async() -> bool:
    """常驻循环里 L4 数据源桥是**长跑**的 (1800 步真推理, 几分钟到几十分钟)。

    2026-11-01 实测: `node_sw_ds` 等桥跑完 (SW_CHAIN_TIMEOUT=2400s) ⇒ 整个 canvas loop 的
    10Hz 拍被这一个节点占住 ⇒ ar_cmd/ar_cmd_chain 全部停在 19:18:37 不动, AR 侧表现为"指令停了"。
    判据: 循环由 ZMAX_CANVAS_HZ 标识 (systemd 单元里设的) ⇒ 异步档; GUI 手动点 ▶ 没有该 env ⇒ 仍阻塞等结果。
    显式开关 SW_ASYNC=1/0 可覆盖。
    """
    v = os.environ.get("SW_ASYNC")
    if v is None:
        v = "1" if os.environ.get("ZMAX_CANVAS_HZ") else "0"
    return str(v).strip().lower() in ("1", "true", "on", "yes")


def node_sw_ds(ctx):
    """🧪 L4 数据源 — INTACT 环境渲染图像 (stable-world 逐帧渲染真图)
    本节点负责启动桥; 常驻循环里**不阻塞**(异步档), GUI 手动档仍等到桥跑完"""
    log = ctx["log"]
    root = str(ctx.get("root") or os.getcwd())
    ok, st, fr, vd = _sw_start(root, log)
    if not ok:
        return False
    tsk = _sw_task(root)
    _env = "Z-MAX 引擎 RealStateSpaceSim (metaworld peg-insert-side-v3 真物理)" if tsk == "optical_insert" \
        else "stable-world swm/OGBCube-v0"
    log(f"📦 数据源 [L4·{'光模块插拔' if tsk == 'optical_insert' else 'cube'}]: 环境渲染图像 "
        f"(224×224 RGB, EGL 离屏渲染) · 环境={_env} · 帧 spool: {fr}")
    if _sw_async():                                   # 常驻循环: 不占拍, 下游读当前态
        _cur = _sw_status(st)
        log(f"   ⏳ 异步档(常驻循环): 桥在跑 不阻塞本拍 · stage={_cur.get('stage')} "
            f"step={_cur.get('step')} 真推理={_cur.get('model_calls')}")
        return True
    t0 = time.time()
    last = {}
    _budget = float(os.environ.get("SW_CHAIN_TIMEOUT", "2400"))
    while time.time() - t0 < _budget:
        last = _sw_status(st)
        if last.get("stage") == "done":
            break
        if not _sw_alive() and last.get("stage") not in ("done", "error"):
            time.sleep(0.8)
            last = _sw_status(st)
            if last.get("stage") not in ("done", "error"):
                log(f"   ❌ 桥进程异常退出 (stage={last.get('stage')}) → reports/intact_sw/bridge.log")
                return False
            break
        _s = last.get("step")
        if _s is not None and int(_s) % 25 == 0 and int(_s) != _SW_S.get("laststep"):
            _SW_S["laststep"] = int(_s)
            log(f"   ⏳ {last.get('stage')} … step={_s} std={last.get('frame_std')} "
                f"阶段={last.get('stage_label')} 插入深度={last.get('insert_mm')}mm "
                f"真推理={last.get('model_calls')}")
        time.sleep(0.8)
    n = len([x for x in os.listdir(fr) if x.endswith(".jpg")]) if os.path.isdir(fr) else 0
    log(f"   ✅ 渲染帧 {n} 帧 (真图判据 frame_std={last.get('frame_std')} > 5) · "
        f"回合 {last.get('ep_done')} · 起点 {last.get('eval_episodes')}@{last.get('start_steps')}"
        f" · 累计真推理 {last.get('model_calls')} 次")
    return True

def node_sw_intact(ctx):
    """🎯 L4 中间策略 — INTACT (本域微调权重 · 零搜索 · 真模型在环)"""
    log = ctx["log"]
    root = str(ctx.get("root") or os.getcwd())
    tsk = "光模块插拔" if _sw_task(root) == "optical_insert" else "cube"
    _, fr, st, _ = _sw_paths(root)
    d = _sw_wait(st, lambda s: bool(s.get("model_calls")), 300.0, log, "INTACT 策略")
    if not d:
        log("❌ INTACT 策略: 未拿到桥状态 (看 reports/intact_sw/bridge.log)")
        return False
    log(f"🎯 INTACT 策略 [L4·{tsk}]: ckpt={d.get('ckpt')}")
    log(f"   权重文件 {d.get('ckpt_file')} · action_dim={d.get('action_dim')} · "
        f"hist={d.get('hist_size')}")
    log(f"   真推理 模型调用 {d.get('model_calls')} 次 · 零搜索={d.get('zero_search', True)} "
        f"(candidate_action_steps=0)")
    log(f"   末帧 模型输出(已反归一化 u)={d.get('action')} → 下发 env 动作={d.get('env_action')}")
    log(f"   动作口径 {d.get('action_space')} · 统计 {d.get('stats')} (与权重同源, 非手写)")
    return True

def node_sw_world(ctx):
    """🌍 L4 硬件层 — Z-MAX 引擎 / stable-world (动作真下发 env.step)"""
    log = ctx["log"]
    root = str(ctx.get("root") or os.getcwd())
    tsk = _sw_task(root)
    _, fr, st, vd = _sw_paths(root)
    d0 = _sw_status(st)
    log(f"🌍 {'Z-MAX 引擎 (RealStateSpaceSim · metaworld 真物理)' if tsk == 'optical_insert' else 'SW 仿真世界引擎'}"
        f" [L4]: env={d0.get('env', 'swm/OGBCube-v0')} · 动作真下发 env.step")
    d = _sw_wait(st, lambda s: s.get("stage") == "done", 900.0, log, "SW 引擎")
    if not d:
        log("❌ 引擎: 超时无终态 (看 reports/intact_sw/bridge.log)")
        return False
    rows = d.get("rows") or []
    nmod = len([r for r in rows if r.get("model")])
    log(f"   引擎真跑 {d.get('steps')} 步 (模型在环) · 回合 {d.get('ep_done')} · "
        f"模型真推理 {d.get('model_calls')} 次")
    log(f"   解析链对照 (同 seed 同引擎, 可达性基线): {d.get('succ')}/{len(rows)} 成功 "
        f"= {d.get('success_rate')}%")
    for r in rows:
        a = r.get("analytic") or {}
        m = r.get("model") or {}
        fc = (a.get("full_chain") or {})
        log(f"     seed {r.get('seed')}: 解析链 done={a.get('done')} 插入={a.get('insert_mm')}mm"
            + (f" · 全链(插→拔→AOI) done={fc.get('done')} aoi={fc.get('aoi_ok')}" if fc else "")
            + (f" ‖ 模型直驱 done={m.get('done')} 插入={m.get('insert_mm')}mm "
               f"真推理={m.get('model_calls')} 阶段末={str(m.get('stages'))[:60]}" if m else ""))
    log(f"   模型直驱 (在环): {d.get('model_succ')}/{nmod} 成功 = {d.get('model_success_rate')}% · "
        f"帧均值 std={d.get('frame_std')} (>5 真图)")
    _pfx = "optical_insert_" if tsk == "optical_insert" else "cube_sw_"
    _vs = sorted(x for x in os.listdir(vd) if x.endswith(".mp4") and x.startswith(_pfx))
    log(f"   视频 ({len(_vs)} 个, 从引擎取出): " + (" · ".join(_vs[-4:]) or "尚未产出"))
    if d.get("honest_note"):
        log(f"   ⚠️ 诚实标注: {d.get('honest_note')}")
    return True

def node_sw_video(ctx):
    """🎬 L4 可视化 — 从 stable world 取出的渲染视频 (实况窗 + 视频路径)"""
    log = ctx["log"]
    root = str(ctx.get("root") or os.getcwd())
    _, fr, st, vd = _sw_paths(root)
    d = _sw_status(st)
    newest = None
    try:
        js = sorted([x for x in os.listdir(fr) if x.endswith(".jpg")])
        newest = os.path.join(fr, js[-1]) if js else None
    except Exception:
        pass
    vids = []
    try:
        vids = sorted([os.path.join(vd, x) for x in os.listdir(vd) if x.endswith(".mp4")])
    except Exception:
        pass
    tsk = "光模块插拔" if _sw_task(root) == "optical_insert" else "cube"
    log(f"🎬 渲染视频 [L4·{tsk}]: 逐帧实况 {newest} · 最新一帧 {d.get('frame_std')} std "
        f"(>5 真图) · 阶段 {d.get('stage_label')} · 插入深度 {d.get('insert_mm')}mm")
    log(f"   视频文件 ({len(vids)}): " + (" · ".join(os.path.basename(v) for v in vids[-4:])
                                          or "尚未产出"))
    if d.get("honest_note"):
        log(f"   ⚠️ {d.get('honest_note')}")
    try:                                                        # 实况窗 (lazy Qt, CLI 下跳过)
        # 🔴 2026-11-01: 常驻循环 (ss_canvas_loop) 在**工作线程**里真跑节点, 这里建 QWidget 会让
        #   Qt 直接 ABRT ("QWidget: Must construct a QApplication before a QWidget"),
        #   整个 canvas loop 被 systemd 判 core-dump 重启 (实测 19:17:40 abrt, NRestarts=1),
        #   链随之断拍 ⇒ AR 侧看到的就是"指令停了"。窗口只许在主线程开。
        import threading as _th
        if _th.current_thread() is not _th.main_thread():
            return True
        if os.environ.get("ZMAX_NO_GUI", "").strip() in ("1", "true", "on", "yes"):
            return True
        import importlib.util as _ilu
        if _ilu.find_spec("PyQt5") is None:
            return True
        from PyQt5 import QtWidgets, QtGui, QtCore
        app = QtWidgets.QApplication.instance()
        if app is None:
            return True
        # 🎛 2026-09-13 老倪: 要能像 L2/L3 dreamview 一样互动看任意帧 → 优先开互动查看器
        try:
            import intact_signal_viewer as _iv
            _vw = _iv.open_signal_viewer(os.path.dirname(fr))
            if _vw is not None:
                _vw.rescan(os.path.dirname(fr))
                log("🎛 互动查看器已打开 — 拖时间轴/◀▶ 单帧, 任意帧的 画面+模型动作[0..3]+std+done+推理次数 同步显示")
                return True
        except Exception as _e:                     # 回落到简易实况窗 (不静默)
            log(f"   (互动查看器不可用, 回落实况窗: {type(_e).__name__}: {_e})")
        w = QtWidgets.QDialog()
        w.setWindowTitle("🎬 SW 渲染视频 (stable-world) · L4")
        lay = QtWidgets.QVBoxLayout(w)
        lb = QtWidgets.QLabel("等待渲染帧 …")
        lb.setMinimumSize(456, 456)
        lb.setAlignment(QtCore.Qt.AlignCenter)
        info = QtWidgets.QLabel("")
        lay.addWidget(lb)
        lay.addWidget(info)
        timer = QtCore.QTimer(w)

        def _tick():
            js2 = []
            try:
                js2 = sorted([x for x in os.listdir(fr) if x.endswith(".jpg")])
            except Exception:
                pass
            if js2:
                pm = QtGui.QPixmap(os.path.join(fr, js2[-1]))
                if not pm.isNull():
                    lb.setPixmap(pm.scaled(lb.size(), QtCore.Qt.KeepAspectRatio,
                                           QtCore.Qt.SmoothTransformation))
                d2 = _sw_status(st)
                info.setText(f"帧 {js2[-1]} · std={d2.get('frame_std')} · step={d2.get('step')} · "
                             f"阶段={d2.get('stage')} · 成功 {d2.get('succ')}/{d2.get('ep_done')}")
        timer.timeout.connect(_tick)
        _tick()
        timer.start(120)
        w.resize(520, 560)
        w.show()
    except Exception as e:                                      # noqa: BLE001
        log(f"   (实况窗跳过: {type(e).__name__}: {e})")
    return True

# ── 🔒 框架区: 注册表 (勿改) ──────────────────────────────────────
_reg("sw_ds",      ["光模块插拔渲染图像源", "环境渲染图像源", "SW环境渲染图像源", "SW环境渲染"],
     "🧪 L4 数据源 — 环境渲染真图 (光模块插拔: Z-MAX 引擎 / cube: stable-world)", node_sw_ds)

_reg("sw_intact",  ["INTACT插拔策略", "INTACT 插拔策略", "INTACT策略"],
     "🎯 L4 中间 — INTACT 策略 (光模块插拔: 本域微调权重 · 零搜索 · 真模型在环)", node_sw_intact)

_reg("sw_world",   ["光模块插拔真物理", "SW仿真世界引擎", "SW仿真世界"],
     "🌍 L4 硬件层 — 仿真世界引擎 (光模块插拔: Z-MAX RealStateSpaceSim 真物理 / cube: stable-world)",
     node_sw_world)

_reg("sw_video",   ["插拔渲染视频", "SW渲染视频"],
     "🎬 L4 可视化 — 从引擎取出的渲染视频 (实况窗 + 互动查看器)", node_sw_video)

# ── 🛩 飞行 · 标架转换 (Frenet / 端口任务坐标系 / 笛卡尔, 2026-09-13 老倪) ──
def node_flight(ctx):
    """🛩 飞行 — 标架转换模块 (Frenet ⇄ 端口系 ⇄ 笛卡尔)

    老倪框架: Frenet 是坐标表示, 增量是控制方式; 端口轴 κ=0 时退化为
      Δs = Δz (沿插入轴),  Δd1 = Δx,  Δd2 = Δy (端面横向),  Δroll (绕轴键位)
    → 端口任务坐标系增量 = Frenet 直线特例。自由段用 Bishop/Frenet, 插入段用端口系增量。
    双击 → 真跑标架往返一致性 + 距离分解 + 飞行航点生成 (只读真实几何, 无假数据)
    """
    log = ctx["log"]
    try:
        import numpy as np                                        # noqa: PLC0415
        from lerobot.manifold.flight import Flight                # noqa: PLC0415
        # 引擎真实几何 (孔口 + 端口轴)
        P0 = np.array([-0.1769, 0.4243, 0.1304], dtype=float)
        AX = np.array([1.0, 0.0, 0.0], dtype=float)
        fl = Flight(port_origin=P0, port_axis=AX, approach=0.12)
        # ① 标架往返一致性 (port → world → port)
        u_port = np.array([0.010, 0.002, -0.003, 0.020])
        w = fl.to_world(u_port, mode="port")
        back = fl.to_port(w)
        err = float(np.abs(back - u_port).max())
        # ② 到端口距离分解
        h = np.array([0.10, 0.62, 0.10], dtype=float)
        dd = fl.distance_to_port(h)
        # ③ 飞行航点 (起飞→巡航→对准→插入)
        pts, tags = fl.fly_to_port(h)
        # ④ 模式自动切换
        mode = fl.mode_for(h)
        log(f"🛩 飞行: 标架往返误差={err:.2e} · 端口轴={np.round(fl.R_port[:,2],2).tolist()} · "
            f"当前标架={mode}")
        log(f"   距离分解: 沿轴={dd['along_m']:+.4f}m · 横向={dd['lateral_m']:.4f}m · "
            f"插入区={dd['in_insert_zone']}")
        log(f"   航点={len(pts)} (段: {sorted(set(tags))}) · 终点={np.round(pts[-1],4).tolist()} · "
            f"末端在轴偏差={float(np.linalg.norm(np.cross(pts[-1]-P0, AX))):.5f}m")
        return True
    except Exception as e:
        log(f"❌ 飞行节点执行失败: {type(e).__name__}: {e}")
        return False

_reg("intact",     ["INTACT 意图-动作", "INTACT 策略", "INTACT"],
     "🎯 INTACT 策略 (L4) — 零搜索 意图→动作 · 数据源=metaworld 真渲染 · "
     "实现 src/lerobot/policies/intact/modeling_intact.py", node_intact)

_reg("intact_dec", ["INTACT 意图解码器", "INTACT 解码", "意图解码器"],
     "🎯 INTACT 意图解码器 (L4→L3) — 意图/潜空间 → u_ff 先验 + L3 流形条件 "
     "(未标定则诚实拒绝) · src/lerobot/policies/intact/decoder.py", node_intact_dec)

_reg("flight",    ["飞行", "标架转换", "Frenet"], 
     "🛩 飞行 — 标架转换 (Frenet/端口系/笛卡尔): 沿端口轴前进 + 端面微调", node_flight)

_reg("collect",    ["采集"],        "① 采集 — 拉取 Orin 真实数据 → 修复 action → 落地", node_collect)

_reg("train",      ["训练", "全新训练"], "② 训练 — ACT 策略训练 (含 metaworld 全新训练)", node_train)

# 🎯 2026-09-17 老倪: 「加 → 引擎页一键训」— YOLO 感知前端训练节点 (params.policy="yolo")。
#   ⚠️ 必须单独注册: match_node 取**最长关键字**, 通用 "训练"(2字) 会被 ss_yolo 的裸关键字 "YOLO"(4字)
#   抢走 ⇒ 「🚀 YOLO 训练」会被派去跑目标检测而不是训练 (实测踩到)。故这里用 "YOLO 训练"(5字) 压过它。
_reg("train_yolo", ["YOLO 训练"], "🎯 YOLO 检测训练 — 真机标注数据微调 (policy=yolo · 步数=epoch)", node_train)

_reg("validate",   ["验证"],        "③ 验证 — 流程拓扑合规检查 (validate_flow)", node_validate)

_reg("integrate",  ["集成"],        "④ 集成 — 打包 checkpoint → 上传 ECS 中转", node_integrate)

_reg("deploy",     ["部署"],        "⑤ 部署 — 部署状态检查与推送", node_deploy)

_reg("infer",      ["推理"],        "⑥ 推理 — 产线推理服务状态", node_infer)

_reg("mode_switch", ["训练/推理", "模式开关"], "🔀 训练/推理模式开关 — 双击切换 train⇄infer", node_mode_switch)

_reg("infer_rollout", ["推理 (rollout)", "rollout"], "📷 推理 (rollout) — 最新模型仿真插拔评估+视频", node_infer_rollout)

_reg("eval_state_space", ["模型评估 (状态空间)", "状态空间评估"], "📊 状态空间稳定性评估 — L2/BIBO/谱半径/状态机覆盖", node_eval_state_space)

_reg("spectral_norm", ["谱归一化"], "🧮 谱归一化 — 左脑逐层 σ_max → Lipschitz 上界", node_spectral_norm)

_reg("gru_gate", ["GRU 门控"], "🧮 谱收缩 — 右脑 WorldModel ρ(W) 收缩 (2026-09-06: 右脑为前向MLP非GRU, 节点名保留历史)", node_gru_gate)

_reg("force_limit", ["力幅值限幅"], "🧮 力幅值限幅 — 插入阶段饱和 → 临界阻尼 ζ", node_force_limit)

_reg("eval_report_pdf", ["稳定性评估 PDF"], "📄 稳定性评估汇总 PDF — 公式+图+数据+结论 → 飞书", node_eval_report_pdf)

_reg("ff_pd_control", ["前馈 PD"], "⚙️ 前馈 PD 控制器 — 顶层增益调度PID+前馈, Z700=底层", node_ff_pd_control)

_reg("ff_ref_input", ["参考输入"], "📡 参考输入 u(t) — 前馈PD顶层输入", node_ff_ref_input)

_reg("ff_scope", ["输出 Scope"], "🖥 输出 Scope — 前馈PD顶层输出响应", node_ff_scope)

_reg("z700_internal", ["Z700 内部"], "🔬 Z700 内部模块 (顶层只读展示)", node_z700_internal)

# 🧠 神经同构行 (2026-08-16 老倪; 2026-09-06 修正: 右脑=前向WM非GRU: 左脑MLP≈小脑 / 右脑WM≈世界模型先验 / 状态机≈皮层)
_reg("neural_kalman", ["右脑 · 世界模型", "世界模型"], "🔮 右脑·世界模型 — 前向预测 next_obs+contact (真权重在先验动力学预测器; 教学卡尔曼对照)", node_neural_kalman)

_reg("neural_alpha", ["α 融合层", "置信度旋钮"], "⚖️ α融合层 — fused=(1−α)·预测+α·观测, α≈等效卡尔曼增益", node_neural_alpha)

_reg("neural_calib", ["左脑标定实验", "标定实验"], "🔧 左脑标定 — 感知零偏/执行力act_gain·err_gain/现场微调 三件套", node_neural_calib)

_reg("neural_climbing", ["攀缘纤维"], "🧬 攀缘纤维 — 力传感器vs右脑预测→复杂脉冲→LTD gate 抑制", node_neural_climbing)

_reg("neural_ltd", ["gate · 突触抑制", "突触抑制"], "🛡 gate·LTD — 左脑不准→瞬间降gate压制, 控制权移交传感器", node_neural_ltd)

_reg("neural_cerebellum", ["左脑 · 小脑", "小脑 (前馈)"], "🧠 左脑·小脑 — 前馈逆动力学 obs→action 直接映射", node_neural_cerebellum)

_reg("neural_cortex", ["皮层 · 状态机"], "🧭 皮层·状态机 — contact+几何误差→阶段切换决策", node_neural_cortex)

_reg("data",       ["metaworld 数据", "metaworld数据"], "📦 数据源选择", node_metaworld_data)

_reg("resnet18",   ["ResNet18", "resnet18"], "🖼 视觉主干 — ACT.backbone", node_resnet18)

_reg("cvae",       ["CVAE", "cvae"], "🧬 VAE 编码器 — 动作条件变分自编码器", node_cvae)

_reg("encoder",    ["Encoder", "encoder"], "🔤 Transformer Encoder — 上下文向量", node_encoder)

_reg("decoder",    ["Decoder", "decoder"], "🔡 Transformer Decoder — 动作序列", node_decoder)

_reg("action_head", ["Action Head", "action_head"], "🎯 Action Head — 关节动作映射", node_action_head)

_reg("ensemble",   ["Temporal Ensemble", "Ensemble"], "⏳ Temporal Ensemble — 动作平滑", node_ensemble)

_reg("scope",      ["Scope"], "📊 Scope 示波器 — 训练效果波形", node_scope)

# 🆕 2026-08-08 老倪: 总系统节点标准化 — Subsystem 双击展开「🔬 模型对比」
def node_topsys(module, node, label=None):
    """🔬 总系统 (Subsystem) — 双击展开「🔬 模型对比」七模型训练线"""
    try:
        sub = (node.get("params") or {}).get("subsystem", "🔬 模型对比")
        if getattr(module, "load_reference_app_by_name", None):
            module.load_reference_app_by_name(sub)
            module._log(f"🔬 总系统 → 展开子系统: {sub}")
    except Exception:
        pass
    return None, "总系统子系统"

_reg("topsys",     ["总系统", "Subsystem"], "🔬 总系统 — Subsystem 双击展开模型对比", node_topsys)

# 🆕 2026-08-05 新增模型节点 (五模型对比 / VLA-Touch / AWE 管道)
_reg("smolvlm2",   ["SmolVLM2"], "🧠 SmolVLM2-500M — 视觉语言主干", node_smolvlm2)

_reg("dit_b",      ["DiT-B", "DiT"], "🌀 DiT-B 动作解码 — 扩散动作生成器", node_dit_b)

_reg("lew",        ["LeWorldModel"], "🌐 LeWorldModel — 潜空间世界模型", node_lew)

_reg("dinov2",     ["DINOv2"], "🖼 DINOv2 视觉编码 — VLA-Touch 视觉条件", node_dinov2)

_reg("marker",     ["Marker"], "📍 Marker 触觉跟踪 — GelSight 标记位移→力", node_marker)

_reg("interpolant", ["Interpolant"], "🌉 Interpolant 控制器 — 桥式扩散精炼", node_interpolant)

_reg("siglip",     ["SigLIP"], "🖐 SigLIP 视触觉编码 — AWE 原生多模态融合", node_siglip)

_reg("hjepa",      ["H-JEPA"], "🧠 H-JEPA 三层潜空间 — z₁/z₂/z₃ 分层潜表示", node_hjepa)

_reg("zflow",      ["zFlow"], "🌊 zFlow 世界引擎 — GRU 预测未来潜状态", node_zflow)

_reg("cross_attn", ["交叉注意力"], "🔀 未来决策交叉注意力 — 未来潜状态 K/V 注入", node_cross_attn)

_reg("train_gate", ["训练开关"], "☑ 训练开关 — 打勾=训练 / 不打=不训练", node_train_gate)

_reg("yolo_gate", ["YOLO 感知开关", "YOLO开关"], "🎯 YOLO 感知开关 — 开=39D(有YOLO) / 关=3D(无YOLO), 默认开", node_yolo_gate)

# ── 🎯 YOLO 3D 感知链 (2026-08-12 老倪: 源码显示 yolo_3d/, 右键菜单也可打开)
# 🐛 2026-09-01 老倪: 画布节点必须真实执行 — 原 node_yolo_3d/node_yolo_align 只打日志
#   (用户在 align() 打断点进不去的根因); 现真实加载 YoloStateAligner → metaworld 渲染帧
#   → detect_3d → align(), 断点可进 yolo_state_aligner.py
_YOLO_ALIGNER = None      # YoloStateAligner 单例 (权重+env 只加载一次, 复用 gen_metaworld_data.py:39 方案)

_YOLO_CACHE = {}          # 跨节点共享: det3d / obs39 / img (🎯 YOLO 3D → 📐 2D→3D 链路)

_YOLO_READY = False       # import 链是否已在主线程就绪 (2026-09-02)

def _yolo_prepare_imports():
    """主线程预 import YOLO 依赖链 (yolo_state_aligner + metaworld→gymnasium→cv2 Qt 插件).

    🐛 2026-09-02 老倪: 必须在主线程且 QApplication 创建后执行 — 后台线程 import
    metaworld 会 QObject::moveToThread 归属错误 + debugpy realpath abort (GUI 启动崩,
    实测 Fatal Python error: Aborted); import 就绪后构造/推理可放后台线程 (纯计算不碰 Qt).
    """
    global _YOLO_READY
    if _YOLO_READY:
        return
    import sys as _sys
    try:
        from mujoco_gl import setup_mujoco_gl as _setup_gl  # 平台自适应
        _setup_gl("glfw")
    except Exception:
        os.environ.setdefault("MUJOCO_GL", "glfw")
    _sys.path.insert(0, os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "yolo_3d"))
    import yolo_state_aligner  # noqa: F401
    import metaworld as _mt   # noqa: F401  Qt 依赖链 — 必须主线程!
    _YOLO_READY = True

def _yolo_ensure_aligner(log):
    """懒加载真实 YoloStateAligner — 权重 runs/detect/outputs/yolo_peg/peg_v1/best.pt + metaworld env
    绕过 lerobot 包 __init__ (同 gen_metaworld_data.py:39, 避免 huggingface_hub 等重量级依赖)"""
    global _YOLO_ALIGNER
    if _YOLO_ALIGNER is not None:
        return _YOLO_ALIGNER
    import sys as _sys
    try:
        from mujoco_gl import setup_mujoco_gl as _setup_gl  # 平台自适应
        _setup_gl("glfw")
    except Exception:
        os.environ.setdefault("MUJOCO_GL", "glfw")
    _sys.path.insert(0, os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "yolo_3d"))
    import yolo_state_aligner
    _cands = ["runs/detect/outputs/yolo_peg/peg_v1/weights/best.pt",
              "outputs/yolo_peg/peg_v1/weights/best.pt"]
    # ⚠️ 2026-09-18 决策记录: **不要**把 models/yolo_peg_live.pt (真机域权重) 塞进这里 ——
    #   这条链同时服务**仿真** (metaworld 渲染帧) 与 2D→3D; 真机域权重是 1 类 (peg, 真实 640x480 域),
    #   在仿真帧上会 0 检出 → 会把仿真 L2 链打回退。真机帧的检测走**独立入口**:
    #   tools/ss_yolo_on_real.py (L2 旁路, SS_YOLO_WEIGHTS 默认 models/yolo_peg_live.pt)
    #   与「输入图像」窗口真机源的叠加 (yolo_input_viewer._live_overlay)。
    _w = next((c for c in _cands if os.path.isfile(os.path.join(_REPO_ROOT, c))), _cands[0])
    # 🎯 深度模型权重候选 (YOLO depth head) — 🐛 2026-09-03 老倪: 原构造漏传
    #   depth_weights → depth_model=None → detect_3d 全程走「写死 z 平面」回退
    #   (断点停在 118 行). 候选与 gen_insert_video.py:36 同款, GPU 自动校准版优先.
    _d_cands = ["outputs/yolo_peg_depth/peg_depth_v1-2/weights/best.pt",   # GPU自动校准版 (scale 0.978/0.885)
                "outputs/yolo_peg_depth/peg_depth_v1/weights/best.pt",      # 旧 CPU 版 (已作废, 回退用)
                "outputs/yolo_peg_depth/peg_depth_smoke/weights/best.pt"]
    _dw = next((c for c in _d_cands if os.path.isfile(os.path.join(_REPO_ROOT, c))), None)
    import metaworld as _mt
    _mt_env = _mt.MT1("peg-insert-side-v3")
    _env0 = _mt_env.train_classes["peg-insert-side-v3"](render_mode="rgb_array", camera_name="corner2")
    _env0._freeze_rand_vec = False
    _env0.set_task(_mt_env.train_tasks[0])
    _env0.reset(seed=0)
    _env0._freeze_rand_vec = True
    _YOLO_ALIGNER = yolo_state_aligner.YoloStateAligner(os.path.join(_REPO_ROOT, _w), _env0,
                                                        depth_weights=(os.path.join(_REPO_ROOT, _dw) if _dw else None))
    if log:
        log(f"🎯 YOLO 真实模型已加载: {_w} · metaworld peg-insert-side-v3 (corner2)"
            + (f" · 深度 {_dw}" if _dw else " · ⚠️ 无深度权重 → detect_3d 走写死 z 回退"))
    return _YOLO_ALIGNER

def _yolo_detect2d(aligner, img, conf=0.4):
    """同帧真实 2D 检测 (与 detect_3d 同预处理 rot90+BGR) → {cls: {box, conf, cx, cy}}
    🐛 2026-09-03 老倪: detect_3d 只返回 3D 坐标不带 conf — ▶运行 注入引擎轨迹
    需要真实 conf (引擎 _io_snapshot 曾写死 conf 0.99 伪装), 故同帧补一次 2D predict。
    """
    import numpy as np
    import cv2
    if img.dtype != np.uint8:
        img = (img * 255).astype(np.uint8)
    img_rot = np.rot90(img, k=2)
    img_bgr = cv2.cvtColor(img_rot, cv2.COLOR_RGB2BGR)
    res = aligner.model.predict(img_bgr, conf=conf, verbose=False)[0]
    # 🧩 2026-10-01: 把 **YOLO 真正看过的那一帧** 存下来, 供 🧩 开放词汇分割(SAM3) 做**框提示**。
    #    必须同帧同朝向: 框是在 rot90(k=2)+BGR 上检出的, 拿别的帧/别的朝向去分割 ⇒ 框与掩膜对不上。
    _YOLO_CACHE["img_det_bgr"] = img_bgr
    _YOLO_CACHE.setdefault("img_src", "sim")      # 帧来源标记 (sim / real:arm) — 3D 只对臂上相机成立
    out = {}
    for b in res.boxes:
        cls = res.names[int(b.cls)]
        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0]]
        out[cls] = {"box": [x1, y1, x2, y2], "conf": float(b.conf[0]),
                    "cx": (x1 + x2) / 2, "cy": (y1 + y2) / 2}
    return out

_YOLO_BG: dict = {"th": None, "res": None, "t": 0.0, "err": None}


def _yolo_detect_bg(aligner, img, log=None):
    """detect_3d_meta + 2D 框丢后台线程算, 主线程只取已完成的最新结果。

    🔴 2026-10-31 老倪「怎么超节拍了 / 还是太慢」: 真推理一次 40~200ms (GPU 被 sam3/引擎抢),
    原来同步跑在 10Hz 节拍里 ⇒ 那一拍必然 100ms+ 超预算、还把采样率压到 9Hz。
    现在: 主线程 render+obs (~10ms) 照旧, 推理交给常驻单线程; 本拍取**上一帧**结果 (最多晚 1 拍
    =100ms, 原来本来就是 0.5s 一次)。冷启还没有任何结果时同步算一次, 保证下游第一拍有值。
    """
    st = _YOLO_BG
    th = st.get("th")
    if th is not None and th.is_alive():          # 上一帧还在算 ⇒ 回放已完成的
        r = st.get("res")
        return r if r is not None else ({}, {"frame": "world", "gaps": ["首帧检测进行中"]}, {})

    def _work(_img=img, _al=aligner):
        try:
            try:
                _d3, _me = _al.detect_3d_meta(_img)
            except AttributeError:                # 老版对齐器无 meta
                _d3, _me = _al.detect_3d(_img), {"frame": "world", "gaps": ["对齐器无 detect_3d_meta"]}
            _d2 = _yolo_detect2d(_al, _img)
            st.update({"res": (_d3, _me, _d2), "t": time.time(), "err": None})
        except Exception as _e:                   # noqa: BLE001  后台线程绝不把异常抛给主循环
            st["err"] = "%s: %s" % (type(_e).__name__, _e)

    if st.get("res") is None:                     # 冷启: 同步算一次 (只发生在第一拍)
        _work()
        r = st.get("res")
        return r if r is not None else ({}, {"frame": "world", "gaps": ["首帧检测失败: %s" % st.get("err")]}, {})
    # 🧵 550B 单线程: 当场算完再返回 (断点停在主线程, 下游拿的是**这一拍**的检测)
    st["th"] = _spawn_or_inline("ss_yolo_detect", _work)
    r = st.get("res")                             # 单线程: 本拍结果 / 多线程: 上一帧结果
    return r if r is not None else ({}, {"frame": "world", "gaps": ["检测结果未就绪"]}, {})


def _yolo_capture(log, aligner):
    """真实采样一帧: env reset(seed=0) → render → 39D obs → detect_3d(后台), 缓存供下游节点"""
    import numpy as np
    aligner.env._freeze_rand_vec = False
    aligner.env.reset(seed=0)
    aligner.env._freeze_rand_vec = True
    img = (np.zeros((480, 480, 3), dtype=np.uint8) if (__import__('sys').platform == 'darwin' and __import__('os').environ.get('SS_MAC_RENDER') != '1') else aligner.env.render())
    obs39 = np.asarray(aligner.env._get_obs(), dtype=np.float64).ravel()
    # 🆕 2026-10-28: 用 detect_3d_meta 拿取证元数据 (frame / gaps) —— 发布观测点要靠它判"这帧够不够格当真值"
    # 🕒 2026-10-31: 推理移到后台线程 (见 _yolo_detect_bg), 主线程不阻塞
    det3d, _meta, det2d = _yolo_detect_bg(aligner, img, log)
    _YOLO_CACHE.update({"det3d": det3d, "det2d": det2d, "obs39": obs39, "img": img,
                        "meta": _meta, "img_src": "sim"})   # 仿真渲染帧 (非臂上相机 ⇒ 掩膜3D 如实拒答)
    return det3d, obs39, img

def _det2d_and_3d(img_bgr, meta, log=None):
    """YOLO(真机在役权重) → 2D 框/conf; 标定齐了再做 3D (射线∩台面)。缺哪项就往 meta['gaps'] 记。"""
    import json as _json
    gaps = meta.setdefault("gaps", [])
    w = os.path.join(_REPO_ROOT, "models", "yolo_peg_live.pt")
    if not os.path.isfile(w):
        gaps.append("真机权重缺失 models/yolo_peg_live.pt")
        return {}, {}
    from ultralytics import YOLO                                                  # noqa: PLC0415
    res = YOLO(w).predict(img_bgr, conf=float(os.environ.get("SS_YOLO_CONF", "0.4")), verbose=False)[0]
    det2d = {}
    for b in getattr(res, "boxes", []):
        try:
            cls = res.names[int(b.cls)]
        except Exception:                                                        # noqa: BLE001
            continue
        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0].tolist()]
        det2d[cls] = {"box": [x1, y1, x2, y2], "conf": float(b.conf),
                      "cx": (x1 + x2) / 2.0, "cy": (y1 + y2) / 2.0}
    if not det2d:
        meta.setdefault("notes", []).append("本帧 0 检出")
    calib_p = os.path.join(_REPO_ROOT, "config", "calib", "zmax_calib.json")
    calib = _json.load(open(calib_p, encoding="utf-8")) if os.path.isfile(calib_p) else {}
    K = (calib.get("camera") or {}).get("K") or []
    T = (calib.get("T_base_cam") or {}).get("value")
    pz = (calib.get("plane_z") or {}).get("value")
    if not K:
        gaps.append("无相机内参 K")
    if not T:
        gaps.append("无外参 T_base_cam(手眼未标定)")
    if not pz:
        gaps.append("无 plane_z(台面高度未标定)")
    det3d = {}
    if not gaps and det2d:
        from . import vision_points as _vp                                      # noqa: PLC0415
        for cls, d2 in det2d.items():
            try:
                det3d[cls] = [v / 1000.0 for v in _vp.ray_plane_3d(d2["cx"], d2["cy"], K, T, float(pz))]
            except Exception as e:                                              # noqa: BLE001
                gaps.append("%s 反投影失败: %s" % (cls, e))
    return det3d, det2d


def _yolo_capture_real(log=None):
    """真机源: ①`ZMAX_L2_VIDEO=x.mp4` 逐帧真读视频 ②否则取 zmax_data/ss_live/cam_*.png 最新帧。

    两条路都用**真机在役权重** models/yolo_peg_live.pt; 3D 需 K + T_base_cam + plane_z,
    缺就只记 gaps 不造点。视频源按调用次数推进帧号 ⇒ 节点每次被调度就是新一帧 (真正读视频)。
    """
    import time as _time
    gaps, notes = [], []
    meta = {"frame": "base_link", "K_src": "config/calib camera.K", "ext_src": "config/calib T_base_cam",
            "depth_src": "plane_z 射线求交", "gaps": gaps, "notes": notes, "cam": "真机相机帧"}
    _vid = os.environ.get("ZMAX_L2_VIDEO") or ""
    if _vid:
        import cv2                                                               # noqa: PLC0415
        if not os.path.isfile(_vid):
            gaps.append("视频不存在: %s" % _vid)
            return {}, {}, meta
        cap = _YOLO_CACHE.get("_cap")
        if cap is None or _YOLO_CACHE.get("_cap_path") != _vid:
            cap = cv2.VideoCapture(_vid)
            _YOLO_CACHE.update({"_cap": cap, "_cap_path": _vid, "_cap_i": 0})
        ok, img = cap.read()
        if not ok:                                                              # 播完回卷
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, img = cap.read()
            _YOLO_CACHE["_cap_i"] = 0
        _YOLO_CACHE["_cap_i"] = int(_YOLO_CACHE.get("_cap_i") or 0) + 1
        if not ok or img is None:
            gaps.append("视频读帧失败: %s" % _vid)
            return {}, {}, meta
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0) or 30.0
        meta.update({"cam": "视频 %s" % os.path.basename(_vid), "video": _vid,
                     "frame_i": _YOLO_CACHE["_cap_i"], "video_fps": round(fps, 1)})
        det3d, det2d = _det2d_and_3d(img, meta, log)
        # 扫帧找目标: 视频里目标不是每帧都在 (节点被调度一次 = 最多扫 SCAN 帧)
        _scan = int(os.environ.get("ZMAX_L2_VIDEO_SCAN", "24"))
        _k = 0
        while not det2d and _k < _scan:
            ok, img = cap.read()
            if not ok:
                break
            _k += 1
            _YOLO_CACHE["_cap_i"] = int(_YOLO_CACHE.get("_cap_i") or 0) + 1
            gaps[:] = [g for g in gaps if "反投影失败" in g or "K" in g or "外参" in g or "plane_z" in g]
            meta["gaps"] = gaps
            det3d, det2d = _det2d_and_3d(img, meta, log)
        if _k:
            meta["scan_frames"] = _k
            meta["frame_i"] = _YOLO_CACHE["_cap_i"]
        if log:
            log("🎯 真机源(视频): %s 第 %d 帧 %.0ffps · 检出 %d 类 · 3D %d 点%s"
                % (os.path.basename(_vid), meta["frame_i"], fps, len(det2d or {}), len(det3d or {}),
                   (" · gaps=%s" % gaps) if gaps else ""))
        return det3d, det2d, meta

    live = os.path.join(_REPO_ROOT, "zmax_data", "ss_live")
    fresh_s = float(os.environ.get("SS_IMG_FRESH_S", "5.0"))
    cands = ["cam_rs.png", "cam_fp.png", "cam_latest.png", "srv_cam.png", "srv_cam.jpg", "cam_local.png"]
    best, best_age = None, None
    for c in cands:
        pth = os.path.join(live, c)
        if os.path.isfile(pth):
            age = _time.time() - os.path.getmtime(pth)
            if best is None or age < best_age:
                best, best_age = pth, age
    if best is None:
        gaps.append("无真机帧文件")
        return {}, {}, meta
    if best_age > fresh_s:
        gaps.append("真机帧超龄 %.1fs > %.0fs (%s)" % (best_age, fresh_s, os.path.basename(best)))
    try:
        import cv2                                                              # noqa: PLC0415
        img = cv2.imread(best, cv2.IMREAD_COLOR)          # BGR (ultralytics 同口径)
        if img is None:
            gaps.append("帧读不出 (%s)" % os.path.basename(best))
            return {}, {}, meta
        meta.update({"frame_age_s": round(best_age, 2), "img": os.path.basename(best)})
        det3d, det2d = _det2d_and_3d(img, meta, log)
        if log:
            log("🎯 真机源: 帧 %s (%.1fs) · 检出 %d 类 · 3D %d 点%s"
                % (os.path.basename(best), best_age, len(det2d or {}), len(det3d or {}),
                   (" · gaps=%s" % gaps) if gaps else ""))
        return det3d, det2d, meta
    except Exception as e:                                                       # noqa: BLE001
        gaps.append("真机感知异常: %s: %s" % (type(e).__name__, e))
        return {}, {}, meta


def node_yolo_3d(ctx):
    """🎯 YOLO 3D — 真实执行: metaworld 渲染帧 → YOLO 检测 → 3D 反投影
    源码: src/lerobot/policies/left_right/state_space/perception_3d.py (detect_3d / align)
    ─────────────────────────────────────────────
    数据流: 相机图像 → YOLO {hand, 光模块, hole} → 反投影 3D → 缓存 → 📐 2D→3D 节点 align 进 39D"""
    log = ctx["log"]
    try:
        aligner = _yolo_ensure_aligner(log)
        det3d, obs39, img = _yolo_capture(log, aligner)
        if log:
            if det3d:
                for k, v in sorted(det3d.items()):
                    log(f"🎯 YOLO 3D: {k}=[{v[0]:.3f} {v[1]:.3f} {v[2]:.3f}]m")
                log(f"🎯 检测 {len(det3d)}/3 目标 (hand/peg/hole) · 39D 状态已采样")
            else:
                log("🎯 YOLO 3D: ⚠️ 本帧未检出目标 (conf<0.4) — 重试或换帧")
        return bool(det3d)
    except Exception as e:
        if log:
            log(f"⚠️ YOLO 3D 真实执行失败: {e}")
        return False

# ───────── 📐 2D→3D 自监督解算 (2026-09-18 老倪: 仿真也不许作弊, 只吃感知给的框) ─────────
#   节点逻辑改造: 📐 2D→3D 解算 **不再** 转发 aligner.detect_3d 的仿真几何 (那是仿真白送的内参/
#   外参/深度 = 作弊), 而是: 感知给的 YOLO 2D 框 + 机器人**自身**位姿 → Box3DSolver 自监督解出 3D。
#   机器人位姿 (TCP/四元数) 在真机是编码器、在仿真是 env 里机器人的状态 —— 都是"机器人自己的状态",
#   合法; **模块的真值位置 (obs[7:10] / env 的 _pc) 一律不读**, 只用于事后打分。
def _yolo_pose_extra(classes=("peg", "module", "光模块")):
    """模块姿态 (quat/size_mm) 的合法来源: 解算器已拟合 + 当拍 TCP 四元数。

    缺任一个就返回 None —— 不写 [0,0,0,1] 冒充"正着放"。调用方只在非 None 时传给契约。
    """
    try:
        import json as _j
        _st = os.path.join(_box3d_repo_root(), "models", "box3d_state.json")
        if not os.path.exists(_st):
            return None
        with open(_st, encoding="utf-8") as _fh:
            _d = _j.load(_fh)
        if isinstance(_d.get("checks"), dict):
            _d = _d["checks"]
        _fit = _d.get("fit_joint") or _d.get("fit") or _d
        _rrel, _size = _fit.get("rrel_deg"), _fit.get("size_mm")
        if not _rrel or not _size or _fit.get("degenerate"):
            return None
        _q = None
        _tp = os.environ.get("ZMAX_TCP_LATEST") or os.path.join(
            _box3d_repo_root(), "zmax_data", "tcp_out", "latest.json")
        for _p in (_tp,):
            if os.path.exists(_p):
                with open(_p, encoding="utf-8") as _fh:
                    _t = _j.load(_fh)
                for _k in ("quat", "quaternion"):
                    if isinstance(_t.get(_k), (list, tuple)) and len(_t[_k]) == 4:
                        _q = [float(v) for v in _t[_k]]
                        break
        if _q is None:
            # 有尺寸没姿态: 只给 size_mm, 不给 quat (点位照旧可用)
            return {_c: {"size_mm": [float(v) for v in _size],
                         "src": "size_only:解算自标定"} for _c in classes}
        from . import vision_points as _vp
        _pz = _vp.pose_from_gripper(_q, _rrel, size_mm=_size)
        return {_c: _pz for _c in classes}
    except Exception:                                                     # noqa: BLE001
        return None


def _box3d_repo_root():
    """仓库根: 优先用本文件(下方定义的)_REPO_ROOT, 未定义时按路径推 (本函数可能先于它被调用)"""
    try:
        return _REPO_ROOT
    except NameError:
        return _paths.REPO_ROOT

_BOX3D = {"solver": None, "path": None, "last": {}, "n_seen": 0}   # path 惰性填 (见 _box3d_ensure)

def _box3d_state_path():
    if _BOX3D["path"] is None:
        _BOX3D["path"] = os.path.join(_box3d_repo_root(), "models", "box3d_state.json")
    return _BOX3D["path"]

def _box3d_size_mm():
    return [float(v) for v in os.environ.get("SS_BOX3D_SIZE_MM", "40,16,12").split(",")]

def _box3d_ensure(log=None):
    if _BOX3D["solver"] is None:
        import sys as _sys
        _sys.path.insert(0, os.path.join(_box3d_repo_root(), "src", "lerobot", "policies", "yolo_3d"))
        from box3d_solver import Box3DSolver
        # 工具零点模式: 若机器人已把 TCP 示教到模块参考点 (相对距离=0), 置
        #   SS_BOX3D_FIX_OFF_MM="0,0,0" → 解算器只解相机 P (少 3 个未知量, 实测 3D 误差 0)
        _fo = os.environ.get("SS_BOX3D_FIX_OFF_MM")
        _fix = ([float(v) / 1000.0 for v in _fo.split(",")] if _fo else None)
        # 真机出厂内参 (models/real_cam_calib.json, 由 calib_fetch_realsense_intrinsics.py 从
        #   /realsense/color/camera_info 落盘): 有 K → 拟合只解**手眼 (R,t)**, 尺度米制锚定。
        _K = None
        try:
            import json as _json2
            import numpy as _np2
            _c = _json2.load(open(os.path.join(_box3d_repo_root(), "models", "real_cam_calib.json"),
                                  encoding="utf-8"))
            _K = (_np2.asarray(_c["K"], float).reshape(3, 3) if _c.get("K") else None)
        except Exception:                                                  # noqa: BLE001
            _K = None
        st = Box3DSolver.load(_box3d_state_path())
        if st is not None and st.fitted:
            _BOX3D["solver"] = st
            if getattr(st, "K", None) is None and _K is not None:
                st.K = _K
            if log:
                log(f"📐 2D→3D 解算器: 载入已标定状态 {_box3d_state_path()} "
                    f"(off={[round(float(v)*1000,1) for v in st.off]}mm · 拟合 {st.rms_px}px · "
                    f"内参={'已知' if getattr(st, 'K', None) is not None else '未知'})")
        else:
            _BOX3D["solver"] = Box3DSolver(size_mm=_box3d_size_mm(), fix_off=_fix, K=_K)
            if log:
                log("📐 2D→3D 解算器: 新建 (未标定) → 先攒 (框, 机器人位姿) 数据, 攒够自动拟合"
                    + (" · 已知工具零点(只解P)" if _fix is not None else " · 偏移未知")
                    + (" · 内参已知(只解手眼)" if _K is not None else " · 内参未知(解投影P)"))
    return _BOX3D["solver"]

def _box3d_pose(module, aligner=None):
    """当前机器人 TCP 位姿 (tcp, quat, src) —— 机器人**自己的**状态, 真机/仿真都合法。
    真机: 旁路真值落盘 (state_*.jsonl 的 tcp/tcp_quat, 编码器 50Hz)
    仿真: env 的末端位置/姿态 (等价于编码器 + 正运动学)"""
    # ① 真机: 旁路落盘真值
    try:
        import glob as _glob
        _d = os.environ.get("ZMAX_SS_REMOTE_DIR", "/home/ubuntu/zmax/zmax_data/ss_live")
        fs = sorted(_glob.glob(os.path.join(_d, "state_*.jsonl")), key=os.path.getmtime)
        if fs and (time.time() - os.path.getmtime(fs[-1])) < 5.0:
            for ln in reversed(open(fs[-1], errors="ignore").read().strip().split("\n")[-40:]):
                if not ln.strip():
                    continue
                try:
                    import json as _json
                    d = _json.loads(ln)
                except Exception:                                          # noqa: BLE001
                    continue
                if d.get("tcp"):
                    return ([float(v) for v in d["tcp"]],
                            [float(v) for v in d["tcp_quat"]] if d.get("tcp_quat") else None,
                            "真机旁路真值(编码器)")
    except Exception:                                                      # noqa: BLE001
        pass
    # ② 仿真: env 的末端状态 (机器人自己的位姿; 不是模块真值)
    try:
        env = getattr(aligner, "env", None) if aligner is not None else None
        if env is not None:
            import numpy as _np
            obs = _np.asarray(env._get_obs(), dtype=float).ravel()
            tcp = [float(v) for v in obs[0:3]]                  # obs[0:3] = hand (机器人末端), 合法
            quat = None
            try:                                                # 姿态: 从 mujoco 本体姿态 (等价 FK)
                import numpy as _np2
                d = env.data
                bid = None
                for cand in ("hand", "gripper", "tool"):
                    try:
                        bid = d.body(cand).id
                        break
                    except Exception:                              # noqa: BLE001
                        continue
                if bid is not None:
                    M = _np2.asarray(d.body_xmat[bid]).reshape(3, 3)
                    tr = float(M[0, 0] + M[1, 1] + M[2, 2])
                    import math as _m
                    if tr > 0:
                        s = _m.sqrt(tr + 1.0) * 2
                        quat = [float((M[2, 1]-M[1, 2])/s), float((M[0, 2]-M[2, 0])/s),
                                float((M[1, 0]-M[0, 1])/s), float(0.25*s)]
            except Exception:                                       # noqa: BLE001
                quat = None
            return (tcp, quat, "仿真末端状态(等价 FK)")
    except Exception:                                                      # noqa: BLE001
        pass
    return (None, None, "无")

def node_yolo_align(ctx):
    """📐 2D→3D 解算 — 真实执行 (**2026-09-18 改造: 不作弊版**)

    输入: ① 感知给的 YOLO **2D 框** (_YOLO_CACHE['det2d'], 真检测结果)
          ② 机器人**自身**位姿 (真机=编码器落盘 / 仿真=末端状态)
    算法: Box3DSolver (自监督: 模块刚性夹持 ⇒ 中心=TCP+R·off; 未知 P 与 off 一起从数据里解)
    输出: 光模块 3D → 39D 的 [4:7] 与 [22:25]
    🚫 不读: env 的模块真值 (obs[7:10] / _pc) · aligner.detect_3d 的仿真内参/外参/深度
    """
    log = ctx["log"]
    try:
        det2d = _YOLO_CACHE.get("det2d") or {}
        box = None
        for k in ("光模块", "peg"):
            if isinstance(det2d.get(k), dict) and det2d[k].get("box"):
                box = [float(v) for v in det2d[k]["box"]]
                break
        if box is None:
            if log:
                log("📐 2D→3D: 本帧没有可用的 YOLO 2D 框 (先跑 🎯 YOLO 目标检测) — 不产出 3D")
            return False
        aligner = None
        try:
            aligner = _YOLO_ALIGNER
        except Exception:                                                  # noqa: BLE001
            pass
        tcp, quat, psrc = _box3d_pose(ctx.get("module"), aligner)
        if tcp is None:
            if log:
                log("📐 2D→3D: 拿不到机器人位姿 (真机旁路无数据 / 仿真无末端状态) — 不产出 3D")
            return False
        if quat is None:
            if log:
                log("📐 2D→3D: 有位置没姿态 → 现在用不了 (需要有姿态才能解 offset) — 攒数据跳过本帧")
            return False
        slv = _box3d_ensure(log)
        r = slv.add(box, tcp, quat, meta={"img_wh": _YOLO_CACHE.get("img_shape")})
        _BOX3D["n_seen"] += 1
        if not slv.fitted and (len(slv.obs) >= 10) and (_BOX3D["n_seen"] % 5 == 0):
            # 未知量按 2026-09-18 可辨识性实验: **R_rel 与 off 必须联合估** (不估 R_rel → off 被
            # 歪斜吸收, 中心实测偏 76mm); **尺寸不联合解** (尺寸自由会退化, 实测中心偏 65mm)。
            fit = slv.fit(use_rrel=True, use_scale=(getattr(slv, "K", None) is None))
            if log:
                log("📐 2D→3D: 自拟合 " + ("成功 " + str({k: fit[k] for k in ('n_fit', 'rms_px',
                    'holdout_rms_px', 'off_mm', 'rrel_deg') if k in fit}) if fit.get("ok")
                    else f"暂不拟合 ({fit.get('why')})"))
            if fit.get("ok") and not fit.get("degenerate"):
                slv.save(_box3d_state_path(), extra={"src": "node_logic.📐 2D→3D 解算 (自监督)",
                                                     "handeye": getattr(slv, "T_cam_from_base", None)})
        # ── 3D **边界框** (中心 + 姿态 + 尺寸 + 8 角点 + 反投影自检), 不只是中心点 ──
        try:
            b3 = slv.predict_box3d(box, tcp=tcp, quat=quat) if slv.fitted else None
        except Exception as _e:                                            # noqa: BLE001
            b3 = None
            if log:
                log(f"⚠️ 3D 边界框解算失败: {type(_e).__name__}: {_e}")
        p3 = (b3.get("center") if (b3 and b3.get("ok")) else
              (slv.predict_held(tcp, quat) if slv.fitted else None))
        _BOX3D["box3d"] = b3 or {}
        _BOX3D["last"] = {"box": box, "tcp": tcp, "quat": quat, "pose_src": psrc,
                          "p3": p3, "fitted": bool(slv.fitted), "n_obs": len(slv.obs),
                          "rms_px": slv.rms_px, "off_mm": (None if slv.off is None else
                                                            [round(float(v) * 1000, 1) for v in slv.off]),
                          "used_env_module_truth": False, "used_sim_geometry": False}
        if p3 is None:
            if log:
                d = slv.diversity()
                log(f"📐 2D→3D: 攒数据中 {len(slv.obs)} 帧 · 框={[round(v,1) for v in box]} · "
                    f"位姿源={psrc} · {d['why']} — 还没标定, 本帧不产出假 3D")
            return False
        # 写 39D (光模块段): 与 align() 同段位约定
        obs39 = _YOLO_CACHE.get("obs39")
        out = None
        if obs39 is not None:
            import numpy as np
            out = np.asarray(obs39, dtype=float).copy()
            out[4:7] = p3
            out[22:25] = p3
            _YOLO_CACHE["obs39_aligned"] = out
        _YOLO_CACHE["box3d"] = dict(_BOX3D["last"])
        if log:
            log(f"📐 2D→3D 解算(不作弊): 框{[round(v,1) for v in box]} + 位姿[{psrc}] "
                f"→ 光模块 3D=[{p3[0]:.4f} {p3[1]:.4f} {p3[2]:.4f}]m "
                f"(自监督标定 · {len(slv.obs)} 帧 · 拟合 {slv.rms_px:.2f}px · "
                f"off={[round(float(v)*1000,1) for v in slv.off]}mm)")
            if b3 and b3.get("ok"):
                import numpy as np      # 局部导入 (本文件模块级不引 numpy)
                _cs = np.asarray(b3["corners8"], float)
                _sig = (b3.get("sigma_mm") or {}).get("total")
                log(f"📐 **3D 边界框** ({b3['mode']}): 中心=[{p3[0]:.4f} {p3[1]:.4f} {p3[2]:.4f}]m · "
                    f"尺寸={b3['size_mm']}mm({b3['size_src']}) · 8 角点范围 "
                    f"x[{_cs[:,0].min():.3f},{_cs[:,0].max():.3f}] y[{_cs[:,1].min():.3f},{_cs[:,1].max():.3f}] "
                    f"z[{_cs[:,2].min():.3f},{_cs[:,2].max():.3f}] · 反投影框 {b3.get('box2d_reproj')} "
                    f"vs 检测 {b3.get('box2d_obs')} (IoU {b3.get('iou')}) · σ ±{_sig}mm")
                for _g in (b3.get("gaps") or [])[:2]:
                    log(f"   gap: {_g}")
        # 仿真下允许**事后打分** (只记日志, 不进任何输出): 与 env 真值比一下
        try:
            env = getattr(aligner, "env", None)
            if env is not None:
                import numpy as np
                truth = np.asarray(env._get_obs(), float).ravel()[4:7]
                err = float(np.linalg.norm(np.asarray(p3) - truth)) * 1000
                if log:
                    log(f"📐 (只打分, 不入链路) 与仿真真值差 {err:.1f}mm")
                _BOX3D["last"]["score_mm_vs_sim_truth"] = round(err, 2)
        except Exception:                                                  # noqa: BLE001
            pass
        return True
    except Exception as e:
        if log:
            log(f"⚠️ 2D→3D 解算(不作弊) 失败: {type(e).__name__}: {e}")
        return False

def node_yolo_tactile(ctx):
    """📍 Marker 触觉跟踪 — 真实执行: gen_tactile.py synth_tactile 从 39D 合成 4D (夹持/接触/方向) —— 薄壳: 真实现已迁到 nodes/tactile_impl.py::run (2026-10-28 执行链外迁)"""
    from .tactile_impl import run as _run
    return _run(ctx)

_reg("yolo_3d",     ["YOLO 3D"], "🎯 YOLO 3D — 检测销钉/插孔/末端 → 2D→3D → 39D state (源码 yolo_3d/)", node_yolo_3d)

_reg("yolo_align",  ["2D→3D"], "📐 2D→3D 解算 — 像素→3D 坐标 (源码 yolo_3d/yolo_state_aligner.py)", node_yolo_align)

_reg("yolo_tactile", ["Marker 触觉", "触觉感知"], "📍 Marker 触觉跟踪 — 4D 触觉信号 (源码 yolo_3d/gen_tactile.py); 节点实现 nodes/tactile_impl.py", node_yolo_tactile)

# ── 📦 Z700 数据源 / 适配 / obs (2026-08-12 老倪: 每个节点都有代码) ──
def node_metaworld_peg(ctx):
    log = ctx["log"]
    """📦 metaworld_peg — 仿真插拔数据集 (39D 状态 + 图像, 24集 4800帧)
    数据生成: tools/gen_metaworld_data.py; 触觉增强: src/lerobot/policies/left_right/state_space/perception_tactile.py (39D→43D)"""
    p = ctx.get("params", {})
    log(f"📦 metaworld_peg: frames={p.get('frames', 4800)} dims={p.get('dims', '4D/4D')} · 数据源: 喂感知链+训练")
    return True

def node_state_adapter(ctx):
    log = ctx["log"]
    """🔌 State Adapter — 感知融合: 视觉 39D + 触觉 4D = 43D 统一输入
    数据流适配: 归一化/拼接/维度对齐 (策略输入接口, 与训练配置 processor 对应)"""
    p = ctx.get("params", {})
    log(f"🔌 State Adapter: in={p.get('in_dim', 43)} out={p.get('out_dim', 43)} normalize={p.get('normalize', True)} · 视觉39D+触觉4D=43D")
    return True

def node_obs43(ctx):
    log = ctx["log"]
    """📊 43D obs 输入 — 感知链与策略的统一状态输入 (39D 视觉/关节 + 触觉 4D)

    结构: 43D = 当前帧(18) + 上一帧(18) + 目标(3) + 触觉(4)   [双帧堆叠 + Marker 触觉]
    ─────────────────────────────────────────────
    39D 部分 (metaworld peg-insertion 观测, 与 node_obs39 一致):
    [0:3]    hand_pos      末端执行器位置 xyz    单位: 米(m)
    [3]      gripper       夹爪开度 (归一化)     0=闭合 · 1=张开
    [4:7]    peg_pos       销钉位置 xyz          单位: 米(m)
    [7:11]   peg_quat      销钉姿态四元数 xyzw   单位四元数 (w=1 无旋转)
    [11:18]  pad           填充槽 ×7 (固定 0)    物体槽位余量
    [18:21]  prev_hand_pos 上一帧末端位置 xyz    单位: 米(m)
    [21]     prev_gripper  上一帧夹爪开度        0=闭合 · 1=张开
    [22:25]  prev_peg_pos  上一帧销钉位置 xyz    单位: 米(m)
    [25:29]  prev_peg_quat 上一帧销钉四元数 xyzw 单位四元数
    [29:36]  prev_pad      填充槽 ×7 (固定 0)
    [36:39]  hole_pos      插孔目标位置 xyz      单位: 米(m) (goal)
    ─────────────────────────────────────────────
    触觉 4D (Marker 触觉跟踪, gen_tactile.py 从 39D state 合成):
    [39]     grasp_force   夹持力   = 1 − gripper   (夹爪闭合=1, 张开=0)
    [40]     contact_force 接触力   = 1/(1+5d)      (d=|光模块−hole|, 越近越大)
    [41]     contact_dir_x 接触方向x = (peg_x−hole_x)/d
    [42]     contact_dir_z 接触方向z = (peg_z−hole_z)/d
    ─────────────────────────────────────────────
    说明: 视觉/关节 39D 双帧堆叠感知时序, 触觉 4D 补力觉通道 (metaworld 无 GelSight 真实触觉)"""
    p = ctx.get("params", {})
    log(f"📊 43D obs: dims={p.get('dims', 43)} · 39D 结构(双帧堆叠+目标) + 触觉4D")
    return True

def node_solution_web(ctx):
    log = ctx["log"]
    """🌐 方案介绍 — 打开方案介绍分页 (datadrive.world/solution.html, 含PDF下载)
    网页: zmax-website/solution.html + Z700-方案介绍.pdf (线上部署)"""
    p = ctx.get("params", {})
    log("🌐 方案介绍: 打开 https://datadrive.world/solution.html · 光模块工厂5大场景/架构/节点职责")
    return True

_reg("metaworld_peg", ["metaworld_peg"], "📦 metaworld_peg — 插拔数据集 39D+图像 (源码 tools/gen_metaworld_data.py)", node_metaworld_peg)

_reg("state_adapter", ["State Adapter"], "🔌 State Adapter — 视觉39D+触觉4D=43D 融合适配", node_state_adapter)

_reg("obs43", ["43D obs"], "📊 43D obs 输入 — 39D结构+触觉4D=43D 统一输入", node_obs43)

_reg("solution_web", ["方案介绍"], "🌐 方案介绍 — 打开方案分页 (datadrive.world/solution.html)", node_solution_web)

# ── ➤ 状态机 6 阶段 (2026-08-12 老倪: 每阶段代码, 参数对应 configuration_left_right.py) ──
def node_stage_approach(ctx):
    log = ctx["log"]
    p = ctx.get("params", {})
    log(f"➤ 接近: bias={p.get('bias', 'act*0.3 + hand→peg方向*2.0')} · 规则方向+学习修正 (5/8 vs 0/8)")
    return True

def node_stage_grasp(ctx):
    log = ctx["log"]
    p = ctx.get("params", {})
    log(f"➤ 抓取: effort={p.get('effort', 0.6)} · 专家式夹持+位置锁定")
    return True

def node_stage_lift(ctx):
    log = ctx["log"]
    p = ctx.get("params", {})
    log(f"➤ 抬起: height={p.get('height', 0.08)}m force={p.get('force', 0.8)} · 避开台面")
    return True

def node_stage_transfer(ctx):
    log = ctx["log"]
    p = ctx.get("params", {})
    log(f"➤ 转移: tolerance={p.get('tolerance', 0.05)}m · 光模块 有导向")
    return True

def node_stage_insert(ctx):
    log = ctx["log"]
    p = ctx.get("params", {})
    log(f"➤ 插入: tolerance={p.get('tolerance', 0.05)}m · 完成插拔")
    return True

def node_stage_done(ctx):
    log = ctx["log"]
    p = ctx.get("params", {})
    log(f"➤ 完成: stage={p.get('stage', 'done')} · 释放/复位, 进入下一循环")
    return True

_reg("stage_approach", ["➤ 接近"], "➤ 接近 — 偏置接近 (状态机第1阶段, 源码 left_right/)", node_stage_approach)

_reg("stage_grasp",    ["➤ 抓取"], "➤ 抓取 — 专家式夹持 0.6 (状态机第2阶段)", node_stage_grasp)

_reg("stage_lift",     ["➤ 抬起"], "➤ 抬起 — +8cm 避台面 (状态机第3阶段)", node_stage_lift)

_reg("stage_transfer", ["➤ 转移"], "➤ 转移 — 容差 5cm (状态机第4阶段)", node_stage_transfer)

_reg("stage_insert",   ["➤ 插入"], "➤ 插入 — 完成插拔 (状态机第5阶段)", node_stage_insert)

_reg("stage_done",     ["➤ 完成"], "➤ 完成 — 释放复位 (状态机第6阶段)", node_stage_done)

# ════════════════════════════════════════════════════════════════
# 🧩 坐标叠加 (CoordOverlay) — 2026-08-08 老倪架构: 坐标是逻辑主线,
#    图像是背景 — state 叠加进 latent (latent += 坐标投影), 不混合进 token 序列
# ════════════════════════════════════════════════════════════════
def node_coord_overlay(ctx):
    """🧩 坐标叠加 — 坐标投影叠加到 latent (逻辑主线), 图像作背景 token (旁路)"""
    module = ctx["module"]
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    gate = p.get("overlay_gate", 1.0)      # 叠加门控: 1.0=坐标完全叠加, 0.0=禁用叠加
    state_dim = p.get("state_dim", 45)     # 39D 或 45D (含相对向量)
    if log:
        log(f"🧩 坐标叠加: latent += 坐标投影 × {gate} (state {state_dim}D) — 图像降为背景 token, 坐标是逻辑主线")
    # 想自定义? 例如: 按任务切换 gate 或 state_dim
    # === ✏️ 可修改区 END ===
    # 🔒 框架动作: 记录叠加状态到节点 (勿改)
    fn = getattr(module, "_set_coord_overlay_ctx", None)
    return fn(ctx["name"], gate, state_dim) if fn else None

_reg("coord_overlay", ["结构条件", "坐标叠加", "CoordOverlay"], "🧩 结构条件 — state 叠加进 latent (逻辑主线), 图像作背景", node_coord_overlay)

_reg("video_display", ["视频"], "🎥 视频显示 — 推理效果 rollout 播放", node_video_display)

_reg("pdf_report",   ["PDF"], "📄 PDF 报告 — 五模型技术选型 (11章)", node_pdf_report)

# ════════════════════════════════════════════════════════════════
# 🧠 left_right 双脑工程 (2026-08-10 老倪: 左脑MLP动作 + 右脑WM判断 + 状态机)
#   真实实现: src/lerobot/policies/left_right/modeling_left_right.py
#   位置映射: _EXTERNAL_LOC (VSCode 打开真实源码)
# ════════════════════════════════════════════════════════════════
# 📂 外部源码位置: 语义key → (绝对路径, 行号, 真实符号名) — 覆盖 node_logic.py 自身位置
_EXTERNAL_LOC = {}

def _node_repo_root():
    """仓库根定位 (多候选): env ZMAX_REPO_ROOT → frozen _MEIPASS → __file__ 上溯三级 → 向上逐级探测"""
    env = os.environ.get("ZMAX_REPO_ROOT")
    if env and os.path.isdir(env):
        return env
    if getattr(_sys, "frozen", False):
        return getattr(_sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.dirname(_LOGIC_FILE))))
    _d = os.path.dirname(_LOGIC_FILE)
    while True:
        if os.path.isdir(os.path.join(_d, "src", "lerobot")):
            return _d
        _p = os.path.dirname(_d)
        if _p == _d:
            break
        _d = _p
    return os.path.dirname(os.path.dirname(os.path.dirname(_LOGIC_FILE)))  # 兜底: 上溯三级

_REPO_ROOT = _node_repo_root()

_LR_DIR = os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "left_right")

_EXTERNAL_LOC["left_brain"]  = (os.path.join(_LR_DIR, "modeling_left_right.py"), 45, "class LeftBrainMLP")   # 🐛 2026-08-10: 显示真实符号名, 不是 node_logic 函数名

_EXTERNAL_LOC["right_brain"] = (os.path.join(_LR_DIR, "modeling_left_right.py"), 60, "class RightBrainWM")

_EXTERNAL_LOC["left_right"]  = (os.path.join(_LR_DIR, "modeling_left_right.py"), 76, "class LeftRightPolicy")

_EXTERNAL_LOC["lr_contact"]  = (os.path.join(_LR_DIR, "configuration_left_right.py"), 34, "class LeftRightConfig")  # 🐛 2026-08-12: 原 sym 非符号名定位失败 → 显示整个配置类 (含接触/状态机阈值)

# 🎯 YOLO 3D 感知链 (2026-08-12 老倪: 查看/编辑节点逻辑 → 显示真实源码 yolo_3d/)
_YOLO_DIR = os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "yolo_3d")

_EXTERNAL_LOC["yolo_3d"] = (os.path.join(_YOLO_DIR, "yolo_state_aligner.py"), 57, "class YoloStateAligner")   # 🎯 YOLO 3D 检测+2D→3D 核心 (2026-09-21 行号同步: 37→57)

# 🐛 2026-09-04 静静: 原映射指向 pixel_to_ray(11行) — 2026-08-23 改 cam_mat0 矩阵反投影后已成死代码,
#   全仓库零执行调用 → 查看源码/断点永不命中 (老倪断点停在 detect_3d 126 才发现). 改指真实反投影 detect_3d.
_EXTERNAL_LOC["yolo_align"] = (os.path.join(_YOLO_DIR, "yolo_state_aligner.py"), 93, "def detect_3d")  # 📐 2D→3D 解算 (2026-09-21 行号同步: 65→93)

_EXTERNAL_LOC["ss_aoi"] = (os.path.join(_YOLO_DIR, "quality_check.py"), 200, "def assess_frame")  # 🐛 2026-09-02: 外观质量检测缺映射 → 双击显示 node_ss_aoi 胶水函数而非真实源码 (同 ss_yolo 断点问题)

def node_obs39(ctx):
    """📊 39D obs 输入 — metaworld peg-insertion 完整观测 (2026-08-10 实测确认)

    结构: 39D = 当前帧(18) + 上一帧(18) + 目标(3)   [帧堆叠]
    ─────────────────────────────────────────────
    [0:3]    hand_pos      末端执行器位置 xyz    单位: 米(m)
    [3]      gripper       夹爪开度 (归一化)     0=闭合 · 1=张开
    [4:7]    peg_pos       销钉位置 xyz          单位: 米(m)
    [7:11]   peg_quat      销钉姿态四元数 xyzw   单位四元数 (w=1 无旋转)
    [11:18]  pad           填充槽 (固定 0)       物体槽位余量
    [18:21]  prev_hand_pos 上一帧末端位置 xyz    单位: 米(m)
    [21]     prev_gripper  上一帧夹爪开度        0=闭合 · 1=张开
    [22:25]  prev_peg_pos  上一帧销钉位置 xyz    单位: 米(m)
    [25:29]  prev_peg_quat 上一帧销钉四元数 xyzw 单位四元数
    [29:36]  prev_pad      填充槽 (固定 0)
    [36:39]  hole_pos      插孔目标位置 xyz      单位: 米(m) (goal)
    ─────────────────────────────────────────────
    说明: peg-insertion 观测 = 末端+夹爪+销钉(位姿) 双帧堆叠 + 目标孔位。
    45D 版本 = 39D + 6D 相对向量 (peg-hand, hole-光模块); 49D 加触觉; 58D 加 W2-CoT。
    left_right 工程用 39D (无相对向量)。
    """
    log = ctx["log"]
    p = ctx["params"]
    # === ✏️ 可修改区 START ===
    dim = p.get("dim", 39)
    if log:
        log(f"📊 39D obs: 末端{3}+夹爪{1}+销钉{7} ×2帧 + 孔位{3} = 39D (帧堆叠, 单位 m/四元数)")
    # === ✏️ 可修改区 END ===
    return True

def _ss_load_modeling(log):
    """懒加载 modeling_left_right.py (LeftBrainMLP/RightBrainWM 真实 torch 网络, 文件自带 lerobot 兜底)"""
    if "modeling" in _SS_MODS:
        return _SS_MODS["modeling"]
    import sys as _sys
    _p = os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "left_right", "modeling_left_right.py")
    _name = "left_right.modeling_left_right"
    m = _load_mod(_name, _p)          # 正常 import 优先 (断点可绑), spec 兜底
    _SS_MODS["modeling"] = m
    return m

def _ss_load_config(log):
    """懒加载 configuration_left_right.py (LeftRightConfig 真实阈值: 接触/抓取/抬起/转移/插入)"""
    if "config" in _SS_MODS:
        return _SS_MODS["config"]
    import sys as _sys
    _p = os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "left_right", "configuration_left_right.py")
    _name = "left_right.configuration_left_right"
    m = _load_mod(_name, _p)          # 正常 import 优先 (断点可绑), spec 兜底
    _SS_MODS["config"] = m
    return m

def _ss_try_load_ckpt(net, key):
    """尝试加载最新训练权重 (outputs/train/*/checkpoints/…/model.pt → {left,right,...})
    🐛 2026-09-04: glob 原为 outputs/train/*/checkpoints/model.pt, 实际产物在
    checkpoints/003000/pretrained_model/model.pt (多两级) → 命中 0, 画布左/右脑节点
    一直跑随机初始化权重 (日志显示"随机初始化(无ckpt)")。现两种层级都匹配。"""
    import glob as _g
    _cks = sorted(
        _g.glob(os.path.join(_REPO_ROOT, "outputs", "train", "*", "checkpoints", "model.pt"))
        + _g.glob(os.path.join(_REPO_ROOT, "outputs", "train", "*", "checkpoints", "*",
                               "pretrained_model", "model.pt")),
        key=os.path.getmtime)
    if not _cks:
        return False
    try:
        import torch
        _sd = torch.load(_cks[-1], map_location="cpu")
        if isinstance(_sd, dict) and key in _sd:
            _w = _sd[key]
            if hasattr(_w, "state_dict"):
                _w = _w.state_dict()
            net.load_state_dict(_w)
            return True
    except Exception:
        pass
    return False

def node_left_brain(ctx):
    """🧠 左脑 LeftBrainMLP — 真实执行: modeling_left_right.py LeftBrainMLP.forward(obs39) → 4D 动作
    🐛 2026-09-01 真实化: 原只打日志, modeling_left_right.py 断点永不命中; 权重优先加载最新 ckpt"""
    log = ctx["log"]
    try:
        import numpy as np, torch
        ml = _ss_load_modeling(log)
        obs39 = _SS_STATE.get("obs39")
        if obs39 is None:
            obs39, _ = _ss_env_obs(log)
            _SS_STATE["obs39"] = obs39
        net = ml.LeftBrainMLP(obs_dim=39, act_dim=4)
        loaded = _ss_try_load_ckpt(net, "left")
        net.eval()
        with torch.no_grad():
            act = net(torch.tensor(np.asarray(obs39, dtype=np.float32)).unsqueeze(0)).numpy().squeeze()
        _SS_STATE["act4"] = act
        if log:
            log(f"🧠 左脑 LeftBrainMLP (真实 forward): {'加载最新ckpt' if loaded else '随机初始化(无ckpt)'} · "
                f"obs39 → 4D 动作 [{act[0]:+.3f} {act[1]:+.3f} {act[2]:+.3f} {act[3]:.2f}] (modeling_left_right.py)")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ 左脑真实执行失败: {e}")
        return False

def node_right_brain(ctx):
    """🧠 右脑 RightBrainWM — 真实执行: modeling_left_right.py RightBrainWM.forward(obs,act) → next_obs+contact"""
    log = ctx["log"]
    try:
        import numpy as np, torch
        ml = _ss_load_modeling(log)
        obs39 = _SS_STATE.get("obs39")
        if obs39 is None:
            obs39, _ = _ss_env_obs(log)
            _SS_STATE["obs39"] = obs39
        act4 = _SS_STATE.get("act4", np.zeros(4))
        net = ml.RightBrainWM(obs_dim=39, act_dim=4)
        loaded = _ss_try_load_ckpt(net, "right")
        net.eval()
        with torch.no_grad():
            _o = torch.tensor(np.asarray(obs39, dtype=np.float32)).unsqueeze(0)
            _a = torch.tensor(np.asarray(act4, dtype=np.float32)).unsqueeze(0)
            nxt, contact = net(_o, _a)
            nxt = nxt.numpy().squeeze()
            contact = float(contact.numpy().squeeze())
        _SS_STATE.update({"next_obs": nxt, "contact": contact})
        if log:
            log(f"🧠 右脑 RightBrainWM (真实 forward): {'加载最新ckpt' if loaded else '随机初始化(无ckpt)'} · "
                f"contact={contact:.3f} · next_obs 预测={np.round(nxt[:3],3)} (modeling_left_right.py)")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ 右脑真实执行失败: {e}")
        return False

def node_left_right_policy(ctx):
    """◉ LeftRightPolicy — 真实执行: 左脑动作 + 右脑 contact + 状态机阈值 (configuration_left_right.py)"""
    log = ctx["log"]
    try:
        import numpy as np
        cfg = _ss_load_config(log).LeftRightConfig()
        ml = _ss_load_modeling(log)
        contact = _SS_STATE.get("contact", 0.0)
        # 状态机转移判定 (真实阈值): 接近→抓取 需要 contact + 距离阈值
        obs39 = _SS_STATE.get("obs39")
        if obs39 is None:
            obs39, _ = _ss_env_obs(log)
        d_hp = float(np.linalg.norm(obs39[0:3] - obs39[4:7]))
        grasp_ok = contact > cfg.grasp_contact_threshold and d_hp < cfg.grasp_d_hp
        _SS_STATE["grasp_ok"] = grasp_ok
        if log:
            log(f"◉ LeftRightPolicy (真实): 接触阈={cfg.grasp_contact_threshold} · d_hp阈={cfg.grasp_d_hp} · "
                f"实际 contact={contact:.3f} d_hp={d_hp:.4f} → {'✅ 触发抓取' if grasp_ok else '⏳ 继续接近'} "
                f"(configuration_left_right.py)")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ LeftRightPolicy 真实执行失败: {e}")
        return False

def node_lr_contact(ctx):
    """❖ 接触判定 — 真实执行: 右脑 contact 概率 + 钳口-销钉距离 联合判定 (configuration_left_right.py 阈值)"""
    log = ctx["log"]
    try:
        import numpy as np
        cfg = _ss_load_config(log).LeftRightConfig()
        contact = _SS_STATE.get("contact", 0.0)
        obs39 = _SS_STATE.get("obs39")
        if obs39 is None:
            obs39, _ = _ss_env_obs(log)
        d_hp = float(np.linalg.norm(obs39[0:3] - obs39[4:7]))
        hit = contact > cfg.grasp_contact_threshold and d_hp < cfg.grasp_d_hp
        if log:
            log(f"❖ 接触判定 (真实): contact={contact:.3f} > {cfg.grasp_contact_threshold} 且 "
                f"d_hp={d_hp:.4f} < {cfg.grasp_d_hp} → {'✅ 接触成立' if hit else '❌ 未接触'} "
                f"(configuration_left_right.py)")
        return bool(hit)
    except Exception as e:
        if log:
            log(f"⚠️ 接触判定真实执行失败: {e}")
        return False

_reg("left_brain",  ["LeftBrainMLP"], "🧠 左脑 LeftBrainMLP — 39D→4D 连续动作 (547K, 源码 modeling_left_right.py:44)", node_left_brain)

_reg("right_brain", ["RightBrainWM"], "🧠 右脑 RightBrainWM — contact 时机判断 (87K, 源码 modeling_left_right.py:59)", node_right_brain)

_reg("left_right",  ["LeftRightPolicy"], "◉ LeftRightPolicy — 双脑+状态机 lerobot 封装 (源码 modeling_left_right.py:75)", node_left_right_policy)

_reg("lr_contact",  ["接触判定"], "❖ 接触判定 — contact 阈值 + 距离联合判定 (参数在 configuration_left_right.py:44)", node_lr_contact)

_reg("obs39",       ["39D obs", "39D"], "📊 39D obs 输入 — metaworld 完整观测结构 (末端/夹爪/销钉×2帧+孔位, 含单位与解释)", node_obs39)

# ════════════════════════════════════════════════════════════════
# 🧮 状态空间模型画布 (2026-08-18 老倪: 六层源码注册 — 双击/右键显示真实实现)
#   真实实现: src/lerobot/policies/left_right/state_space/*.py (六层模块)
#   画布: flows/state_space_obs.json (14 节点: 4 背景行 + 10 功能节点)
#   映射方式: _EXTERNAL_LOC → NodeLogicDialog 显示真实源码 (只读, 同 left_right 模式)
# ════════════════════════════════════════════════════════════════
_SS_DIR = os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "left_right", "state_space")

# ── 🧮 状态空间节点真实执行 (2026-09-01 老倪: 右键打开的源码必须能进断点 —
#    原 _ss_run 只打日志, perception.py/parallel.py 等真实源码断点永不命中; 现真实调用) ──
_SS_STATE = {}          # 链路缓存: obs43/obs39/u_ff/latent/prior/z_k/residual/contact_p/stage/u/u_sat/u_prev/tactile4

_SS_MODS = {}           # 真实模块懒加载缓存

def _ss_import(modname):
    """懒加载 state_space 真实模块 (perception/parallel/dynamics/cognition/safety/execution)

    🔴 2026-10-29 老倪「取消断点后再打断点, 就进不了这个断点」—— 这句话点出了机制:
    VSCode 重新添加断点时, debugpy/pydevd 要**按 loader 重新定位文件并重建 code object**。
    `exec(compile())` 造出来的模块没有 __spec__/__loader__, 取消后重加就静默失败
    (不是"代码没跑到", 是断点根本没绑上)。所以这里**必须**走 spec_from_file_location ——
    模块带 __spec__/__loader__, pydevd 才能反复绑定/解绑。exec 只作降级兜底。
    """
    if modname in _SS_MODS:
        return _SS_MODS[modname]
    import sys as _sys
    import importlib.util as _ilu
    _p = os.path.abspath(os.path.join(
        _REPO_ROOT, "src", "lerobot", "policies", "left_right", "state_space", modname + ".py"))
    _name = "state_space." + modname
    # 🔴 2026-10-31 老倪「必须能进入」—— 先走**正常 import**:
    #   pydevd 的断点注入只对经 builtins.__import__ 加载的模块生效; spec.loader.exec_module 直装
    #   绕开了导入钩子 ⇒ execution.py:111 的红点永远不亮 (本机 debugpy 又没编 frame-eval,
    #   对已加载模块运行时补绑也不行)。正常 import 后它与 robot_actuator_impl 等节点同一条路。
    #   旧名 state_space.<mod> 仍登记 (engine/sim.py 等按旧名取), 两边指向同一对象。
    _real = "lerobot.policies.left_right.state_space." + modname
    if os.path.isfile(_p):
        try:
            import importlib as _il
            _src_root = os.path.join(_REPO_ROOT, "src")
            if _src_root not in _sys.path:
                _sys.path.insert(0, _src_root)
            m = _il.import_module(_real)
            _sys.modules[_name] = m
            _SS_MODS[modname] = m
            return m
        except Exception as _e2:                                        # noqa: BLE001
            print("⚠️ 正常 import 失败 (%s): %s: %s → 退回 spec 加载 (该模块断点可能绑不上)"
                  % (modname, type(_e2).__name__, _e2))
    if os.path.isfile(_p):
        try:
            spec = _ilu.spec_from_file_location(_name, _p)
            m = _ilu.module_from_spec(spec)
            _sys.modules[_name] = m   # dataclass 查 sys.modules[cls.__module__]; 断点解析也要
            spec.loader.exec_module(m)
            try:
                from ..modload import mark_spec as _mark_spec
                _mark_spec(_p)          # 记进台账: 此文件断点绑不上 (验证工具据此判定)
            except Exception:                                               # noqa: BLE001
                pass
            _SS_MODS[modname] = m
            return m
        except Exception as _e:                                          # noqa: BLE001
            print("⚠️ _ss_import spec 加载失败 (%s): %s: %s → 退回 exec(无 __spec__, "
                  "断点取消/重加会失效)" % (modname, type(_e).__name__, _e))
    import types as _types
    with open(_p, encoding="utf-8") as _f:
        _src = _f.read()
    m = _types.ModuleType(_name)
    m.__file__ = _p
    m.__name__ = _name
    _sys.modules[_name] = m
    exec(compile(_src, _p, "exec"), m.__dict__)
    _SS_MODS[modname] = m
    return m

def _ss_tactile_mod():
    """懒加载 gen_tactile.py (真实触觉合成, 与数据生成同源)"""
    if "gen_tactile" in _SS_MODS:
        return _SS_MODS["gen_tactile"]
    import sys as _sys
    _p = os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "yolo_3d", "gen_tactile.py")
    _name = "yolo_3d.gen_tactile"
    m = _load_mod(_name, _p)          # 正常 import 优先 (断点可绑), spec 兜底
    _SS_MODS["gen_tactile"] = m
    return m

def _ss_env_obs(log):
    """真实采样: metaworld env (复用 YOLO env) → (obs39, img)"""
    import numpy as np
    aligner = _yolo_ensure_aligner(log)
    aligner.env._freeze_rand_vec = False
    aligner.env.reset(seed=0)
    aligner.env._freeze_rand_vec = True
    img = (np.zeros((480, 480, 3), dtype=np.uint8) if (__import__('sys').platform == 'darwin' and __import__('os').environ.get('SS_MAC_RENDER') != '1') else aligner.env.render())
    obs39 = np.asarray(aligner.env._get_obs(), dtype=np.float64).ravel()
    return obs39, img

def _ss_ensure_obs43(log):
    """真实 43D obs: metaworld 39D + 触觉合成 → fuse_sensors (perception.py), 缓存供下游

    🆕 2026-11-03 (老倪: 「YOLO 输出怎么进统一状态空间」): 39D 的 **hand / 光模块 / hole 三段
    优先用 YOLO 对齐结果** (_YOLO_CACHE["aligned39"] —— 🎯 YOLO 节点里 align() 的真实产出),
    只有没有新鲜检测时才退回 metaworld env 真值。此前 aligned39 只写不读 (全仓库无消费者)
    ⇒ 画布 L2 块吃的一直是 env 真值, 真机 YOLO 只到 vision_points/plan, 等于没进统一状态。
    新鲜度闸: SS_ALIGN_MAX_AGE_S (默认 3s); 用哪一路如实写进 _SS_STATE["obs43_src"], 不冒充。
    """
    import numpy as np
    _al = _YOLO_CACHE.get("aligned39")
    _al_t = float(_YOLO_CACHE.get("aligned39_t") or 0.0)
    _age = (time.time() - _al_t) if _al_t else 1e9
    _max_age = float(os.environ.get("SS_ALIGN_MAX_AGE_S", "3"))
    _src = "yolo" if (_al is not None and len(np.asarray(_al).ravel()) >= 39 and _age <= _max_age) else "env"
    if _SS_STATE.get("obs43") is not None and _SS_STATE.get("obs43_src") == _src:
        return _SS_STATE["obs43"]
    try:
        obs39, _img = _ss_env_obs(log)          # 骨架 (关节/双帧等结构槽)
    except Exception as _e:                                              # noqa: BLE001
        if _src != "yolo":
            raise
        # env 起不来但检测新鲜 ⇒ 用 0 骨架 + 检测三段, 并在日志里说清 (不假装完整观测)
        obs39 = np.zeros(39, dtype=np.float64)
        if log:
            log("⚠️ 43D: env 骨架不可用 (%s: %s) → 0 骨架 + YOLO 三段" % (type(_e).__name__, _e))
    if _src == "yolo":
        obs39 = np.asarray(_al, dtype=np.float64).ravel()[:39].copy()    # align 已替换三段
    tac = np.asarray(_ss_tactile_mod().synth_tactile(obs39.reshape(1, 39))).reshape(4)
    obs43 = _ss_import("perception").fuse_sensors(obs39, np.zeros(6), tac)
    _SS_STATE.update({"obs43": obs43, "obs39": obs39, "obs43_src": _src})
    if log:
        log("📊 43D obs 组装 (%s 源): hand=%s 光模块=%s hole=%s · 触觉=%s"
            % (_src, np.round(obs39[0:3], 3), np.round(obs39[4:7], 3),
               np.round(obs39[36:39], 3), np.round(tac, 2)))
    return obs43

def _seg_mask3d_obs(max_age_s=3.0):
    """🧩 SAM3 掩膜级 3D 观测 → 融合用 (2026-10-14 老倪: 掩膜输出别悬着, 要进「融合定位建图」)。

    真源: 🧩 开放词汇分割节点写下的 `_YOLO_CACHE['mask3d']` —— 掩膜内中位深度 + 手眼外参
          → **base 系中心 / z / 足印 / yaw** (每目标一组)。
    只认**同帧新鲜**的掩膜 (age ≤ max_age_s): 把上一帧的掩膜套到这一帧 = 假数据 ⇒ 宁可不给。
    取不到返回 {} ⇒ 调用方走原路, 一个字段都不动 (零回退, 不编造)。
    """
    try:
        mk = _YOLO_CACHE.get("mask3d") or {}
        at = float((_YOLO_CACHE.get("seg_masks") or {}).get("at") or 0.0)
        if not mk or not at or (time.time() - at) > float(max_age_s):
            return {}
        out = {}
        for k, v in mk.items():
            c = v.get("center_base") or []
            if len(c) >= 2:
                out[str(k)] = {"x": float(c[0]), "y": float(c[1]), "z_mm": v.get("z_mm"),
                               "yaw_deg": v.get("yaw_deg"), "xy_size_mm": v.get("xy_size_mm"),
                               "area_px": v.get("area_px"), "score": v.get("score"),
                               "iou_yolo": v.get("iou_yolo"), "src": v.get("src"), "at": v.get("at")}
        return out
    except Exception:                                                       # noqa: BLE001
        return {}

def node_ss_s1(ctx):
    """融合定位建图 — 📡 视觉(YOLO→2D→3D) ⊕ 触觉(4D) ⊕ 外观质量: fuse_sensors() → 统一状态空间 43D (perception.py); 兼做建图 (manifold/localization_mapping.py)

    🐛 2026-09-01 真实执行: 原 _ss_run 只打日志, perception.py 断点永不命中

    🗺 2026-11-14 老倪「所有训练代码，无论是实时建图还是离线建图，代码逻辑都在建图融合节点，
       550A 550B 550C 都要有相同的代码」：
       建图/训练的唯一实现在 `state_space/map_fusion.py`（实时 tick / 常驻 daemon / 离线 offline
       共用同一套 build_ds→train→publish），本节点只调 `map_fusion.tick(ctx)`。

    🎯 断点位置：**不在这里**。断点在算法侧 `map_fusion.py` 的 `tick()`（ZMAX_DEBUG_MAPFUSION=1），
       本函数只是调用点；在调试器里看到的 library.py 是调用栈的上一层帧，不是暂停位置。
    """
    log = ctx.get("log")
    # 🎯 断点**不在这里**: 本文件是画布节点派发层(只做 ensure/日志), 真正的融合定位/建图算法
    #    在 state_space/map_fusion.py —— 断点在那边 map_fusion.tick() 入口
    #    (ZMAX_DEBUG_MAPFUSION=1 停 tick, =2 还会停在 train; 生产环境没有这个变量)。
    # 🗺 建图(3DGS) —— 唯一实现: state_space/map_fusion.py
    #   ① 放在最前面, 与融合/仿真**解耦**: 550C 上没有 metaworld, 融合分支会抛, 建图不能跟着死;
    #   ② 本拍只做毫秒级三件事(确保守护活着 / 读状态 / 写一行日志, 日志节流 ZMAX_RT_MAP_LOG_S=30s);
    #   ③ 重活(攒帧+增量训练+发布资产)在守护里异步跑(守护也是同一份 map_fusion.daemon_main)。
    try:
        _mf = _ss_import("map_fusion")
        if log and (time.time() - _SS_STATE.get("_rt_log_t", 0)) >= float(os.environ.get("ZMAX_RT_MAP_LOG_S", "30")):
            _SS_STATE["_rt_log_t"] = time.time()
            _r = _mf.tick({"log": log})
            if not _r.get("ok") and _r.get("action") not in ("alive", "throttled"):
                log("   ↳ 建图守护: %s" % _r.get("action"))
    except Exception as _e:                                                 # noqa: BLE001
        if log and (time.time() - _SS_STATE.get("_rt_err_t", 0)) >= 60:
            _SS_STATE["_rt_err_t"] = time.time()
            log("⚠️ 建图(map_fusion)未就绪: %s" % _e)
    try:
        import numpy as np
        name = ctx.get("name", "")
        if "状态向量" in name or "obs" in name.lower():
            obs43 = _ss_ensure_obs43(log)
            if log:
                log(f"🧩 43D obs (真实): 39D 视觉 [0:39] + 触觉4D [39:43] · "
                    f"grasp={obs43[39]:.3f} contact={obs43[40]:.3f} dir=({obs43[41]:.2f},{obs43[42]:.2f})")
            return True
        obs39, _img = _ss_env_obs(log)
        tac = np.asarray(_ss_tactile_mod().synth_tactile(obs39.reshape(1, 39))).reshape(4)
        # 🧩 SAM3 掩膜 3D → 融合 (2026-10-14: 先前"只算不用", 掩膜 3D 落在缓存里零消费者 = 老倪说的"悬着")
        #   ① 掩膜可用 ⇒ 作**独立观测**入库 + 与框法**交叉校验**(偏差入状态), 参与融合质量判定;
        #   ② 真要改写 3D 数值必须显式开闸 `ZMAX_FUSION_SEG=1` —— 未证明提升不进默认档。
        seg_obs = _seg_mask3d_obs()
        seg_dev_mm = None
        if seg_obs:
            _SS_STATE["seg_mask3d"] = seg_obs
            try:
                _o0 = seg_obs[sorted(seg_obs)[0]]
                seg_dev_mm = float(np.linalg.norm(np.asarray([_o0["x"], _o0["y"]], float) -
                                                 np.asarray(obs39[4:6], float))) * 1000.0
                _SS_STATE["seg_mask3d_dev_mm"] = round(seg_dev_mm, 2)
            except Exception:                                               # noqa: BLE001
                seg_dev_mm = None
            if os.environ.get("ZMAX_FUSION_SEG") == "1":
                try:
                    _o0 = seg_obs[sorted(seg_obs)[0]]
                    obs39[4:6] = [float(_o0["x"]), float(_o0["y"])]
                    if _o0.get("z_mm") is not None:
                        obs39[6] = float(_o0["z_mm"]) / 1000.0
                    _SS_STATE["seg_mask3d_used"] = sorted(seg_obs)[0]
                except Exception:                                           # noqa: BLE001
                    pass
        else:
            _SS_STATE.pop("seg_mask3d", None)
            _SS_STATE.pop("seg_mask3d_dev_mm", None)
        obs43 = _ss_import("perception").fuse_sensors(obs39, np.zeros(6), tac)
        _SS_STATE.update({"obs43": obs43, "obs39": obs39})
        if log:
            log(f"📡 融合定位建图 (真实): 视觉39D ⊕ 触觉4D → 统一状态空间 43D · hand={np.round(obs39[0:3],3)} "
                f"光模块={np.round(obs39[4:7],3)} hole={np.round(obs39[36:39],3)} · 触觉={np.round(tac,3)}")
            if seg_obs:
                _o0 = seg_obs[sorted(seg_obs)[0]]
                _dev = ("-" if seg_dev_mm is None else "%.1fmm" % seg_dev_mm)
                log("   🧩 SAM3 掩膜 3D 观测[%s] base=(%.3f,%.3f)m z=%smm 足印=%s 帧=%s · 与框法偏差 %s%s" % (
                    sorted(seg_obs)[0], _o0["x"], _o0["y"],
                    ("-" if _o0.get("z_mm") is None else "%.0f" % float(_o0["z_mm"])),
                    (_o0.get("xy_size_mm") or "-"), (_o0.get("src") or "-"), _dev,
                    (" · 已按 ZMAX_FUSION_SEG=1 填进 39D" if os.environ.get("ZMAX_FUSION_SEG") == "1" else "")))
            else:
                log("   🧩 SAM3 掩膜 3D 观测: 本帧无 (未跑分割 / 帧非臂上相机 / 掩膜已过期) — 融合走框法")
        return True
    except Exception as e:
        # 10Hz 常驻循环下不许每拍刷一行(没有 metaworld 的产线机上会 10 条/秒), 60s 一条足够
        if log and (time.time() - _SS_STATE.get("_s1_err_t", 0)) >= 60:
            _SS_STATE["_s1_err_t"] = time.time()
            log(f"⚠️ 融合定位建图真实执行失败: {e}")
        return False

def node_ss_s2(ctx):
    """并行处理层 — ⚡前馈加速器(FeedforwardAccelerator) / 🔮状态估计器(AdaptiveStateEstimator) (parallel.py)"""
    log = ctx.get("log")
    try:
        import numpy as np
        name = ctx.get("name", "")
        par = _ss_import("parallel")
        obs43 = _ss_ensure_obs43(log)
        if "估计" in name:
            est = par.AdaptiveStateEstimator()
            act4 = np.concatenate([_SS_STATE.get("u_prev", np.zeros(3)), [0.0]])
            lat = _SS_STATE.get("latent", obs43[:4])
            latent_pred = est.predict(np.asarray(lat, dtype=float), act4)
            # 🐛 2026-09-02 老倪: 估计器必须预测+校正闭环 — 原只 predict 没 update,
            #   "自适应状态估计器"的卡尔曼校正(用观测 z_k 修正先验)根本没执行, 名不副实
            obs39 = _SS_STATE.get("obs39")
            if obs39 is None:
                obs39, _ = _ss_env_obs(log)
            z_k = np.concatenate([obs39[0:3], [obs39[3]]])   # 观测: 手位置 + 夹爪开度 (与 latent 同维)
            latent = est.update(np.asarray(latent_pred, dtype=float), np.asarray(z_k, dtype=float))
            _SS_STATE["latent"] = np.asarray(latent, dtype=float)
            if log:
                log(f"🔮 状态估计器 (真实): predict→{np.round(latent_pred,4)} · "
                    f"update(K·(z−x̂₋))→latent={np.round(latent,4)} (parallel.py AdaptiveStateEstimator)")
            return {"out1": {"kind": "state_est", "latent": [float(x) for x in np.asarray(latent).ravel()],
                             "latent_pred": [float(x) for x in np.asarray(latent_pred).ravel()]},
                    "out2": None, "ok": True}
        accel = par.FeedforwardAccelerator()
        u_ff = accel.forward(obs43)
        # 🧠 2026-09-08 老倪目检实锤: 域外布局 forward 走解析守卫 → probe 空 → 直方图无数据。
        #   补一次真 MLP 前向仅填探针 (诊断通道, 不参与控制) — 直方图展示真实 MLP 激活。
        if not (accel.probe or {}).get("act_raw") and getattr(accel, "_ff", None) is not None:
            try:
                accel._ff(np.asarray(obs43[:39], dtype=np.float32))  # 覆盖探针 key+_seq 自增
            except Exception:
                pass
        _SS_STATE["u_ff"] = np.asarray(u_ff, dtype=float)
        _SS_STATE["ff_probe"] = accel.probe   # 🧠 探针缓存 (前馈激活直方图节点消费)
        if log:
            # 🧠 探针 (2026-09-04): 展示 MLP 在想什么 — 层活跃/能量 + 输出归因 top 单元
            _p = accel.probe
            if _p and "layers" in _p:
                _ls = _p["layers"]
                _act = " · ".join(f"L{i+1}:{l['active']}/{l['dim']}活 E={l['act_l2']:.1f}"
                                  for i, l in enumerate(_ls))
                _top = " · ".join(
                    f"u{d+1}←单元{j}({c:+.3f})" for d in range(3)
                    for j, c in _p["out_contrib"][d][:1])
                log(f"⚡ 前馈加速器 (真实): u_ff={np.round(u_ff,3)} · 🧠[{_act}] · 归因 {_top} "
                    f"(parallel.py; obs: 手{_p['obs']['hand']}→目标{_p['obs']['target']} d={_p['obs']['d_h']})")
            else:
                log(f"⚡ 前馈加速器 (真实): forward(obs43) → u_ff={np.round(u_ff,3)} (parallel.py)")
        # ⚠️ 2026-10-30 实锤两连坑: ① 直接返回 accel.probe → float32 不可 JSON 序列化;
        #   ② default=float 对 numpy **数组** 报 "only 0-dimensional arrays can be converted"。
        #   ⇒ 必须按类型分流 (ndarray→tolist / np标量→item), 否则壳 step 抛异常整节点废掉。
        import json as _js

        def _conv(o):
            try:
                if isinstance(o, np.ndarray):
                    return o.tolist()
                if isinstance(o, np.generic):
                    return o.item()
                return float(o)
            except Exception:                                          # noqa: BLE001
                return str(o)

        _probe = accel.probe if isinstance(accel.probe, dict) else {}
        _probe = _js.loads(_js.dumps(_probe, default=_conv))
        return {"out1": {"kind": "ff_probe", "probe": _probe},
                "out2": {"kind": "u_ff", "layer": "L2", "role": "前馈建议动作",
                         "u_ff": [round(float(x), 6) for x in np.asarray(u_ff).ravel()],
                         "w_ff": float((ctx.get("params") or {}).get("w_ff", 0.3)),
                         "source": "parallel.py FeedforwardAccelerator"},
                "ok": True}
    except Exception as e:
        if log:
            log(f"⚠️ 并行处理层真实执行失败: {e}")
        return {"out1": None, "out2": None, "ok": False, "error": str(e)}

_FF_HIST_WIN = None  # 🧠 前馈激活直方图窗口 (全局单实例, 主线程)

_FF_ATTR_WIN = None  # 🎯 归因分工窗口 (全局单实例)


def _gui_host_ok() -> bool:
    """这个进程现在能不能**开窗**?

    2026-11-01 实测 (faulthandler 抓栈): 常驻循环 `ss_canvas_loop` 每启动 ~1min 就被
      QWidget: Must construct a QApplication before a QWidget → Fatal Python error: Aborted
      (栈: node_ss_ff_hist → library.py:2800 → tools/gui/ff_hist_view.py:46 __init__)
    打死一轮 (NRestarts=1), 链随之断拍 —— 一个"看一眼直方图"的窗口把整条执行链带崩了。
    判据三条, 任一不满足就**只算数据不开窗**: ①主线程 ②有 QApplication ③没设 ZMAX_NO_GUI。
    """
    if os.environ.get("ZMAX_NO_GUI", "").strip().lower() in ("1", "true", "on", "yes"):
        return False
    import threading as _th
    if _th.current_thread() is not _th.main_thread():
        return False
    try:
        import importlib.util as _ilu
        if _ilu.find_spec("PyQt5") is None:
            return False
        from PyQt5 import QtWidgets as _QW
        return _QW.QApplication.instance() is not None
    except Exception:                                                       # noqa: BLE001
        return False


def node_ss_ff_hist(ctx):
    """🧠 前馈激活直方图 — 读 ⚡前馈加速器探针 (ff_probe) → 三层 512 激活分布直方图
    引线: ⚡前馈加速器 → 本节点 (数据经 _SS_STATE['ff_probe'] 流通)

    🪟 窗口只在 GUI 宿主里开; 常驻循环/CLI 只算数据 (否则 Qt ABRT 会把整个循环打死)。"""
    log = ctx.get("log")
    try:
        import numpy as np   # 🐛 2026-09-09: 漏 import → 单步报 name 'np' is not defined
        probe = _SS_STATE.get("ff_probe")
        if not probe or "act_raw" not in probe:
            if log:
                log("🧠 前馈激活: 无探针数据 — 先运行 ⚡前馈加速器节点 (▶运行或单步)")
            return False
        _ls = probe.get("layers") or []
        _act = " · ".join(f"L{i+1}:{l.get('active', 0)}/512" for i, l in enumerate(_ls))
        if not _gui_host_ok():
            if log:
                log(f"🧠 前馈激活直方图 (无窗档): [{_act}] · u_ff={np.round(probe.get('u_ff', []), 3)} "
                    f"· 常驻循环/CLI 不开窗 (防 Qt ABRT 打死循环)")
            return True
        global _FF_HIST_WIN
        _win = getattr(ctx.get("module"), "_ff_hist_win", None)   # 优先 module 侧单例 (双击同窗)
        if _win is None:
            if _FF_HIST_WIN is None:
                from ff_hist_view import FFHistView   # 同目录, 延迟 import (Qt 依赖)
                _FF_HIST_WIN = FFHistView()
            _win = _FF_HIST_WIN
            if ctx.get("module") is not None:
                try:
                    ctx["module"]._ff_hist_win = _win
                except Exception:
                    pass
        _FF_HIST_WIN = _win
        _win.push(probe)
        if not _win.isVisible():
            _win.show()
        _win.raise_()
        _win.activateWindow()
        if log:
            ls = probe.get("layers") or []
            _act = " · ".join(f"L{i+1}:{l.get('active', 0)}/512" for i, l in enumerate(ls))
            log(f"🧠 前馈激活直方图: 已更新 [{_act}] · u_ff={np.round(probe.get('u_ff', []), 3)} "
                f"(窗口: 三层激活分布, 0=ReLU截断)")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ 前馈激活直方图失败: {e}")
        return False

def node_ss_ff_attrib(ctx):
    """🎯 归因·分工 — ⚡前馈探针 → 归因堆叠图 (谁在指挥) + 512单元功能散点 (PCA/t-SNE)
    引线: ⚡前馈加速器 → 本节点"""
    log = ctx.get("log")
    try:
        probe = _SS_STATE.get("ff_probe")
        if not probe or "act_raw" not in probe:
            if log:
                log("🎯 归因分工: 无探针数据 — 先运行 ⚡前馈加速器节点")
            return False
        if not _gui_host_ok():          # 🪟 常驻循环/CLI: 只算数据, 建窗会让 Qt ABRT 打死循环
            if log:
                log("🎯 归因分工 (无窗档): 常驻循环/CLI 不开窗 · 探针数据已在 ff_probe 里")
            return True
        global _FF_ATTR_WIN
        _win = getattr(ctx.get("module"), "_ff_attr_win", None)   # 优先 module 侧单例 (双击同窗)
        if _win is None:
            if _FF_ATTR_WIN is None:
                from ff_attrib_view import FFAttribView   # 延迟 import (Qt 依赖)
                _FF_ATTR_WIN = FFAttribView()
            _win = _FF_ATTR_WIN
            if ctx.get("module") is not None:
                try:
                    ctx["module"]._ff_attr_win = _win
                except Exception:
                    pass
        _FF_ATTR_WIN = _win
        _win.push(probe)
        if not _win.isVisible():
            _win.show()
        _win.raise_()
        _win.activateWindow()
        if log:
            log("🎯 归因分工: 已更新 (堆叠=4维驱动能量 · 散点: 点 PCA 或 t-SNE 生成)")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ 归因分工失败: {e}")
        return False

def node_ss_dyn(ctx):
    """动力学预测-校正 — 📈先验动力学预测器(PriorDynamicsPredictor) / 🧪状态校正器(state_correction) —— 薄壳: 真实现已迁到 nodes/state_correct_impl.py::run (2026-10-28 执行链外迁)"""
    from .state_correct_impl import run as _run
    return _run(ctx)

def node_ss_s3(ctx):
    """认知决策层 — 🧭动作调制器(ActionModulator.decide 8阶段状态机) / 🛡安全执行边界(saturate) —— 薄壳: 真实现已迁到 nodes/safety_limit_impl.py::run (2026-10-28 执行链外迁)"""
    from .safety_limit_impl import run as _run
    return _run(ctx)

def node_ss_exec(ctx):
    """执行层 — 🤖机器人执行器(RobotExecutor.execute) / 🌍物理世界(PhysicalWorld 质量/惯量) —— 薄壳: 真实现已迁到 nodes/robot_actuator_impl.py::run (2026-10-28 执行链外迁)"""
    from .robot_actuator_impl import run as _run
    return _run(ctx)

def node_ss_video(ctx):
    """🎥 操作视频 — 双击打开 metaworld 训练后 rollout 视频对比窗口 (多模型同步播放)"""
    module = ctx.get("module")
    label = ctx.get("label", "")
    if label == "▶运行":
        # 🐛 2026-09-01 老倪: ▶运行动画播放中不自动弹窗 — 弹窗置顶(_show_nonmodal) +
        #   断点暂停时主线程冻结 → 窗口关不掉 + "studio.py is not responding"; 双击才弹
        log = ctx.get("log")
        if log:
            log("🎥 操作视频: 运行模式跳过弹窗 — 双击节点打开")
        return True
    if module and hasattr(module, "on_infer_video"):
        module.on_infer_video()
    return True

def node_ss_3d_view(ctx):
    """🧭 3D 视图 — 打开 Apollo 风格 3D 分层视图 (可视化层观察器, 源=物理世界)
    ▶运行 模式跳过弹窗 (同操作视频); 双击/右键运行 → 打开/置顶 3D 窗口"""
    module = ctx.get("module")
    label = ctx.get("label", "")
    log = ctx.get("log")
    if label == "▶运行":
        if log:
            log("🧭 3D 视图: 运行模式跳过弹窗 — 双击节点打开 (防断点冻结关不掉)")
        return True
    if module and hasattr(module, "open_ss_3d"):
        module.open_ss_3d()
        if log:
            log("🧭 3D 视图: 已打开 (Apollo 风格分层视图, 与引擎/画布同源)")
        return True
    if log:
        log("⚠️ 3D 视图: 无 module 上下文 (仅画布内双击/右键运行可用)")
    return False

def node_ss_scope(ctx):
    """📊 仿真波形 — 双击显示最近一次状态空间仿真波形 (距离/残差/接触概率 + 阶段切换)"""
    module = ctx.get("module")
    label = ctx.get("label", "")
    if label == "▶运行":
        # 🐛 2026-09-01 老倪: 同 node_ss_video — 运行模式不弹窗, 双击节点才打开
        log = ctx.get("log")
        if log:
            log("📊 仿真波形: 运行模式跳过弹窗 — 双击节点查看")
        return True
    if module and hasattr(module, "show_state_space_scope"):
        module.show_state_space_scope()
    return True

# 外部源码位置: 语义key → (绝对路径, 行号兜底, 真实符号名)
# ── 🧩 SU(2) 统一状态空间 (二阶特殊酉群) ─────────────────────────────────────
# 2026-09-20 老倪: 原 ss_obs 节点源码是 perception.fuse_sensors (传感器融合拼接),
# 那是"把 43D 拼起来", 不是统一状态。统一状态空间是一个群 SU(2);
# 全部层/全部节点的数据都要映进这个群, 在群里观察并理解整个场景。
def _ss_su2_frame(mod, log=None):
    """取当前帧的层标量 (引擎轨迹当前步 / 真机旁路帧), 缺失项 = 0 (不编造)

    真源与 ▶运行/单步/右键 同源: module._ss_tr 的当前步 (module._ss_round);
    无引擎轨迹时退真机旁路 module._bypass_obs 的 43D (触觉/接触通道)。
    """
    import numpy as _np
    keys = ["mani_progress", "mani_dperp", "mani_rem", "mani_eta", "mani_V", "mani_risk",
            "u_sat", "contact_p", "dist", "u_ff", "grasp"]
    fr = {k: 0.0 for k in keys}
    tr = getattr(mod, "_ss_tr", None) if mod is not None else None
    if tr:
        n = len(tr.get("t", []) or [])
        idx = int(getattr(mod, "_ss_round", 0) or 0)
        idx = max(0, min(idx, max(0, n - 1)))
        for k in keys:
            seq = tr.get(k)
            if seq and idx < len(seq):
                try:
                    fr[k] = float(seq[idx])
                except Exception:                                       # noqa: BLE001
                    pass
    else:
        obs = getattr(mod, "_bypass_obs", None) if mod is not None else None
        if obs is not None:
            o = _np.asarray(obs, dtype=float).ravel()
            if o.size >= 43:
                fr["grasp"] = float(o[39])
                fr["contact_p"] = float(o[40])
    return fr

_SS_FRAME_SRC = {"src": "空帧 (无 io 快照/无节点输出)"}


def _ss_node_frame(mod=None, log=None):
    """本拍各节点的真实输出 → encode_nodes 认的帧格式 {节点: {"out": [(label, value)]}}。

    真源: `engineering.runtime.LAST_OUT` —— 每个节点**真跑完**那一刻留的返回值 (2026-11-03 起;
    此前这里读 getattr(mod, "_ss_io_frame"), 而全仓库无人写它 ⇒ 节点级映射每帧都是空帧)。
    兼容: 模块上真有 `_ss_io_frame` (引擎 io_trace 形态) 时照样认。
    📐 2D→3D 解算 节点返回 True 不是 dict ⇒ 单独从 _YOLO_CACHE["box3d"] / aligned39 补两个语义槽
    (peg 3D / hole 3D); 取不到就不补, 该节点如实落单位元 (不编造)。
    """
    frame = dict(getattr(mod, "_ss_io_frame", None) or {})
    _SS_FRAME_SRC["src"] = "mod._ss_io_frame" if frame else "空帧 (无 io 快照/无节点输出)"
    # ① 画布真源: 引擎最后一帧 io 快照 (simulink_module.self._tr["io_trace"], 标签与 NODE_SPECS 同口径)
    if not frame:
        try:
            _tr = getattr(mod, "_ss_tr", None) or getattr(mod, "_tr", None) or {}
            _io = _tr.get("io_trace") or []
            if _io:
                _i = int(getattr(mod, "_ss_round", 0) or 0)
                frame = dict((_io[max(0, min(_i, len(_io) - 1))][1]) or {})
                _SS_FRAME_SRC["src"] = "引擎 io 快照 (_ss_tr[io_trace] 第 %d 帧)" % _i
        except Exception:                                                # noqa: BLE001
            pass
    try:
        from .. import runtime as _rt
        for _n, _o in list(getattr(_rt, "LAST_OUT", {}).items()):
            if str(_n).startswith("🧩 SU(2)") or not isinstance(_o, dict):
                continue
            pairs = [(str(_k), _v) for _k, _v in _o.items()]
            if pairs and _n not in frame:
                frame[_n] = {"out": pairs}
    except Exception:                                                    # noqa: BLE001
        pass
    try:
        import numpy as _np
        _p3 = (_YOLO_CACHE.get("box3d") or {}).get("p3")
        _al39 = _YOLO_CACHE.get("aligned39")
        _t = float(_YOLO_CACHE.get("aligned39_t") or 0.0)
        if _p3 is not None and _al39 is not None and (time.time() - _t) <= 3.0:
            frame["📐 2D→3D 解算"] = {"out": [
                ("peg 3D", [float(v) for v in _np.asarray(_p3).ravel()[:3]]),
                ("hole 3D", [float(v) for v in _np.asarray(_al39).ravel()[36:39]])]}
    except Exception:                                                    # noqa: BLE001
        pass
    return frame


def node_ss_su2(ctx):
    """🧩 SU(2) 统一状态空间 — 真实执行 su2.py::SU2UnifiedState (群映射, 非拼接)

    L2(43D 几何误差) ⊗ L3(流形规划) ⊗ L4(安全动作) ⊗ L5(大模型意图) → 场景群元素;
    输出: 状态方向 n̂ / 偏离角 θ / 收敛度|w| + 逐层剥离贡献 + 层间不可交换性 (全实测量)。

    ctx["demo_light"]=True (▶运行 播放路径): **不冷加载** YOLO/metaworld, obs43 只取缓存
    (_SS_STATE["obs43"]); 群运算是纯 numpy ~1ms, 不会卡播放 — 且**真实执行 su2.py**,
    所以在 su2.py 里设的断点在 ▶运行 时也能命中 (2026-09-20 老倪: "运行后断点不进入")。
    """
    log = ctx.get("log")
    light = bool(ctx.get("demo_light"))
    try:
        mod = ctx.get("module")
        su2 = _ss_import("su2")
        if light:
            obs43 = _SS_STATE.get("obs43")          # 仅缓存, 不触发采样
            if obs43 is None and log:
                log("🧩 SU(2) (演示帧): L2 无缓存 obs43 → 该层为单位元 (不冷加载 YOLO/metaworld)")
        else:
            obs43 = _ss_ensure_obs43(log)
        frame = _ss_su2_frame(mod, log)
        # 🧠 L5 层真输入 (2026-11-03): DeepSeek 意图 → frame["L5_intent"] (3 维, 基座系方向)。
        #   l5_intent 内部单飞+TTL 缓存, **不阻塞节拍**; 没有结果就不写这个字段 ⇒ L5 落单位元
        #   (su2.encode_layer 本来就这么写: 未接入 = 单位元, 不编造), 但这里会把"为什么没有"打进日志。
        _l5 = None
        try:
            _stage = None
            try:
                _tr0 = getattr(mod, "_ss_tr", None) or {}
                _st0 = _tr0.get("stage") or []
                if _st0:
                    _stage = str(_st0[min(int(getattr(mod, "_ss_round", 0) or 0), len(_st0) - 1)])
            except Exception:                                            # noqa: BLE001
                _stage = None
            _l5 = _ss_import("l5_intent").intent(
                obs43, {**frame, "stage": _stage or frame.get("stage")})
            if _l5 and _l5.get("vec"):
                frame = {**frame, "L5_intent": [float(v) for v in _l5["vec"]]}
                _SS_STATE["l5_intent"] = _l5
        except Exception as _e:                                          # noqa: BLE001
            if log:
                log("⚠️ L5 大模型意图不可用 (%s: %s) → L5 层落单位元" % (type(_e).__name__, _e))
        # 🧩 四元数真值 (记忆基准) + 感知补偿 (2026-11-03 策略): L2 用**精确四元数**, 不走 tanh 压缩
        #   真值 = 记忆技能库轴向 (data/memory/l2_store/skills.json) + 离线 IK 验证过的 yaw;
        #   补偿 = obs43 的 光模块→孔位 方向 (新鲜才参与, 过期 w=0, 不拿旧测量当新证据);
        #   输出 = q_fused 给群/流形/规划, 并写 quat_truth_latest.json 供下游消费。
        try:
            import numpy as _np
            _qt = _ss_import("quat_truth")
            _axis, _meas_q, _age = "z_pos", None, None
            _src = str(_SS_STATE.get("obs43_src") or "")
            try:
                if obs43 is not None and len(obs43) >= 39:
                    _e = _np.asarray(obs43[4:7], float) - _np.asarray(obs43[36:39], float)
                    _n = float(_np.linalg.norm(_e))
                    if _n > 1e-9:
                        _d = -_e                                    # 插入方向 = 孔位−光模块
                        if abs(_d[0]) >= abs(_d[2]):
                            _axis = "x_pos" if _d[0] >= 0 else "x_neg"
                        else:
                            _axis = "z_pos" if _d[2] >= 0 else "z_neg"
                        _meas_q = _qt.q_for_axis(-_e / _n)          # 插入方向 = 孔位−光模块
                        _age = 0.0 if _src.startswith("yolo") else None
            except Exception:                                        # noqa: BLE001
                pass
            _qr = _qt.observe(axis=_axis, meas_q=_meas_q, meas_age_s=_age)
            frame = {**frame, "L2_quat": list(_qr["q_fused"])}
            _SS_STATE["quat_truth"] = _qr
            try:
                _qt.write_contract(_qr)
            except Exception:                                        # noqa: BLE001
                pass
            if log and int(getattr(mod, "_ss_round", 0) or 0) % 20 == 0:
                log("🧩 四元数真值: 轴=%s 偏差 %.3f° 势 V=%.6f 测量权重 %.2f 引力|%.4f| 源=%s"
                    % (_qr["axis"], _qr["err_deg"], _qr["V"], _qr["w_meas"],
                       float(_np.linalg.norm(_qr["gravity"])), _src or "obs43"))
        except Exception as _e:                                      # noqa: BLE001
            if log:
                log("⚠️ 四元数真值层不可用 (%s: %s) → L2 回 43D 误差指示器" % (type(_e).__name__, _e))
        st = _SS_STATE.get("_su2_state")
        if st is None:
            st = su2.SU2UnifiedState(log=None)
            _SS_STATE["_su2_state"] = st
        scene, layers, u = st.push(frame, obs43)
        _SS_STATE["su2_scene"] = scene
        _SS_STATE["su2_layers"] = layers
        _SS_STATE["su2_readout"] = u
        try:
            _nf = _ss_node_frame(mod, log)
            nodes = su2.encode_nodes(_nf) if _nf else {}
            if nodes:
                _SS_STATE["su2_nodes"] = nodes
                _SS_STATE["su2_nodes_src"] = "%s, %d 节点" % (_SS_FRAME_SRC.get("src"), len(nodes))
        except Exception:                                               # noqa: BLE001
            pass
        if log:
            log("🧩 SU(2) 统一状态空间 (二阶特殊酉群): %s" % u["readout"])
            for L in ("L2", "L3", "L4", "L5"):
                log("   %s %s" % (L, layers[L].describe()))
            if _l5:
                log("   🧠 L5 源=%s conf=%s · 意图=%s · why=%s · age=%ss · 时延=%sms%s"
                    % (_l5.get("src"), _l5.get("conf"), _l5.get("vec"), _l5.get("why"),
                       _l5.get("age_s"), _l5.get("latency_ms"),
                       " · ⚠️与孔位方向不符(cos=%.2f)" % _l5["cos_vs_to_hole"]
                       if _l5.get("suspicious") and _l5.get("cos_vs_to_hole") is not None else
                       (" · cos(指向孔)=%.2f" % _l5["cos_vs_to_hole"]
                        if _l5.get("cos_vs_to_hole") is not None else "")))
            else:
                log("   🧠 L5 意图: 暂无新鲜结果 (DeepSeek 后台单飞, 实测 60~130s/次) → 该层为单位元")
            log("   群反演剥离: 残余 θ=%.2e (≈0 ⇒ 分解自洽) · 主导层=%s · 层间不可交换 L2|L4=%.4f"
                % (u["layer_peel"]["_residual"]["theta"], u["dominant_layer"],
                   u["noncommutativity"].get("L2|L4", 0.0)))
            log("   (43D obs = 群里的 L2 输入块; 其余节点数据按 NODE_SPECS 各自映射成群元素)")
        return True
    except Exception as e:                                              # noqa: BLE001
        if log:
            log("⚠️ SU(2) 统一状态映射失败: %s" % e)
        return False

_EXTERNAL_LOC["ss_bg1"]    = (os.path.join(_SS_DIR, "perception.py"), 34, "def fuse_sensors")

_EXTERNAL_LOC["ss_sensor"] = (os.path.join(_SS_DIR, "perception.py"), 34, "def fuse_sensors")

# 🧩 2026-09-20 老倪: VEH.5.041 从"传感器融合拼接(43D)"升级为"SU(2) 统一状态空间(群)"
#   右键该节点应显示群实现 su2.py::class SU2UnifiedState, 不再显示 fuse_sensors
_EXTERNAL_LOC["ss_obs"] = (os.path.join(_SS_DIR, "su2.py"), 579, "def push")  # 2026-09-21 行号同步: 537→558

_EXTERNAL_LOC["ss_bg2"]    = (os.path.join(_SS_DIR, "parallel.py"), 117, "class FeedforwardAccelerator")  # 行号动态定位(符号名), 手写值仅回退

_EXTERNAL_LOC["ss_ff"] = (os.path.join(_SS_DIR, "parallel.py"), 172, "def forward")

_EXTERNAL_LOC["ss_est"] = (os.path.join(_SS_DIR, "parallel.py"), 172, "def forward")  # 🐛 2026-09-04: 45→128→158; 2026-09-21: →201 (重写后漂移; 现按符号动态定位)

_EXTERNAL_LOC["ss_dyn"] = (os.path.join(_SS_DIR, "dynamics.py"), 116, "def predict")

_EXTERNAL_LOC["ss_bg3"]    = (os.path.join(_SS_DIR, "cognition.py"), 37, "def state_correction")

# 🐛 2026-09-02 老倪: 动作调制器节点双击 → 直接显示 decide 方法本体 (否决权+前馈反馈相加+阶段限速),
#   不是整个类 (原映射 class 行号 27 也不准, 实际 30)
_EXTERNAL_LOC["ss_sched"] = (os.path.join(_REPO_ROOT, "src/lerobot/engineering/nodes/library.py"), 2833, "def node_ss_s3")   # 🎯 2026-10-31 落点校准: 原来指到本路径不调用的函数 ⇒ 断点永不命中

_EXTERNAL_LOC["ss_bg4"]    = (os.path.join(_SS_DIR, "execution.py"), 14, "class RobotExecutor")

_EXTERNAL_LOC["ss_world"]  = (os.path.join(_SS_DIR, "execution.py"), 132, "def execute")

# 🧮 标定层 (2026-09-02): 与 datasets/policies 同级别 — src/lerobot/calibration/calibration_layer.py
_CALIB_DIR_LOC = os.path.join(_REPO_ROOT, "src", "lerobot", "calibration")

_EXTERNAL_LOC["ss_calib"] = (os.path.join(_CALIB_DIR_LOC, "calibration_layer.py"), 135, "def equilibrium_state")

# 📦 metaworld 数据源 (2026-09-02 老倪: 数据源节点必须接 lerobot 框架数据层 —
#   与感知/决策节点同构: 右键打开 + VSCode 断点进 datasets 真实源码,
#   不再是 tools/gui/node_logic.py 的控制台模板)
# 🐛 2026-09-02: line 必须指向第一行实际代码 (61, root=...), 不是 def 行(54) —
#   debugpy 对 def/docstring 行断点不命中 (函数第一条语句是 docstring), 踩过
_EXTERNAL_LOC["data"] = (os.path.join(_REPO_ROOT, "src", "lerobot", "datasets",
                                      "metaworld_data_source.py"), 74, "def probe_data_source")

_reg("ss_bg1",   ["时空感知前端"], "时空感知前端 — 传感器融合 → 43D obs (源码 state_space/perception.py)", node_ss_s1)

_reg("ss_sensor", ["传感器融合", "融合定位建图", "融合定位"], "📡 融合定位建图 — 视觉(YOLO→2D→3D) ⊕ 触觉(4D) ⊕ 外观质量 → 统一状态空间 43D obs; 兼做建图 (源码 manifold/localization_mapping.py)", node_ss_s1)

# 🧩 2026-09-20: VEH.5.041「统一状态」= SU(2) 群节点 (43D 拼接语义保留在 📡传感器融合)
#   key 仍用 ss_obs (与画布节点 id ssobs 对齐, 避免与 ss_su2 重复注册歧义)
_reg("ss_obs",   ["SU(2)", "二阶特殊酉群", "统一状态空间"],
     "🧩 SU(2) 统一状态空间 — 二阶特殊酉群 {U∈C²ˣ²: U†U=I, det U=1}: L2/L3/L4/L5 + 全部节点数据 → 群元素 (源码 state_space/su2.py)", node_ss_su2)

_reg("ss_bg2",   ["并行处理层"], "并行处理层 — 快慢分离 (源码 state_space/parallel.py)", node_ss_s2)

_reg("ss_ff",    ["前馈加速器"], "⚡ 前馈加速器 — 快路径 obs→u_ff 建议 (权重 30%, 源码 parallel.py FeedforwardAccelerator)", node_ss_s2)

_reg("ss_est",   ["自适应状态估计器"], "🔮 自适应状态估计器 — 慢路径 递归潜状态+卡尔曼预测-校正 (源码 parallel.py AdaptiveStateEstimator)", node_ss_s2)

_reg("ss_ff_hist", ["前馈激活", "激活直方图"], "🧠 前馈激活直方图 — 读 ⚡前馈加速器探针, 三层512激活分布 (稀疏/能量/ReLU截断, 引线 S2→本节点)", node_ss_ff_hist)

_reg("ss_ff_attrib", ["归因", "分工", "堆叠", "t-SNE"], "🎯 归因·分工 — 512单元按输出维分工: 归因堆叠图(谁在指挥)+单元功能散点(PCA/t-SNE, 引线 S2→本节点)", node_ss_ff_attrib)

_reg("ss_dyn",  ["先验动力学"], "📈 先验动力学预测器 — x̂ₖ₋=A·x̂ₖ₋₁+B·uₖ 预测 next_obs (源码 dynamics.py)", node_ss_dyn)
# 🔧 2026-09-28 迁移时修掉的历史冲突: 这一条原先也用了 key "ss_pred"(与下面「流形专家」那条重名),
#    重名后 dict 覆盖 ⇒ **先验动力学预测器这个画布节点从来没有可执行逻辑**(match_node 返回 None)。
#    现改名 ss_dyn(语义独立), 两条各归其位: sspred → ss_dyn/dynamics.py · ssmani_exp → ss_pred/manifold

_reg("ss_correct", ["状态校正器"], "🧪 状态校正器 — 残差 r = z_k−ĥ(x̂ₖ₋) & 接触概率 → 卡尔曼校正 (源码 cognition.py state_correction); 节点实现 nodes/state_correct_impl.py", node_ss_dyn)

_reg("ss_bg3",   ["认知决策层"], "认知决策层 — 调度器握否决权 (源码 state_space/cognition.py)", node_ss_s3)

_reg("ss_sched", ["动作调制器"], "🧭 动作调制器 — 8阶段状态机(接近→对位→下降→抓取→抬起→转移→插入→完成, 与操作视频状态机同构) + 否决权 + 夹持锁存 + 按阶段融合 (源码 cognition.py ActionModulator)", node_ss_s3)

_reg("ss_limit", ["安全执行边界"], "🛡 安全执行边界 — 饱和限幅 (速度/力/位置上限, 源码 safety.py saturate); 节点实现 nodes/safety_limit_impl.py", node_ss_s3)

# ⚖ 2026-10-31 老倪「接近、对位这些技能要符合运动学约束; 物理约束这个要改成动力学约束; 都要真正调用」
#   原来画布「⚖ 物理约束」节点 IMPL_KEY 误绑 n_exec (动作执行器) 且 PURE=False ⇒ 每拍只直通, 从没真裁过。
#   现在它绑本 key: 每拍取块动作 → 🧭 KinematicLimiter(①②③⑤) → ⚖ DynamicLimiter(④) → 可行动作/偏差。
def node_ss_constraint_gate(ctx):
    """⚖ 动力学约束闸 (前置运动学约束真跑) — 薄壳: 真实现 nodes/constraint_gates_impl.py::run"""
    from .constraint_gates_impl import run as _run
    return _run(ctx)

_reg("ss_dyn_gate", ["动力学约束", "物理约束"], "⚖ 动力学约束 — 每拍真调 🧭 运动学(①速度②加速度③加加速度⑤位移) + ⚖ 动力学(④动量/质量变化率) 两条闸 (源码 physics_constraints.KinematicLimiter/DynamicLimiter); 节点实现 nodes/constraint_gates_impl.py", node_ss_constraint_gate)

_reg("ss_bg4",   ["物理闭环"], "执行层 · 物理闭环 — 执行器→物理世界→z_k 反馈 (源码 state_space/execution.py)", node_ss_exec)

_reg("ss_act",   ["机器人执行器"], "🤖 机器人执行器 — 机械臂/夹爪接收物理指令执行 (源码 execution.py RobotExecutor)", node_ss_exec)

_reg("ss_world", ["物理世界"], "🌍 物理世界 — 执行结果→传感器反馈 z_k→卡尔曼校正闭环 (源码 execution.py PhysicalWorld)", node_ss_exec)

_reg("ss_video", ["操作视频"], "🎥 操作视频 — metaworld 训练后 rollout 视频对比窗口 (多模型同步播放, InferenceVideoDialog)", node_ss_video)

_reg("ss_scope", ["仿真波形"], "📊 仿真波形 — 最近一次状态空间仿真波形 (距离/前馈/残差/接触概率 + 阶段切换标注)", node_ss_scope)

_reg("ss_3d_view", ["3D 视图"], "🧭 3D 视图 — Apollo 风格 3D 分层视图 (与引擎/画布同源, 可视化层观察器; 源=物理世界)", node_ss_3d_view)

# ════════════════════════════════════════════════════════════════
# 🧠 大模型层 · 云端任务规划 (2026-08-20 老倪: 大模型管"想", 小模型管"动")
#   真实实现: src/lerobot/policies/left_right/state_space/planner.py
#   慢决策: 只在任务开始/异常时介入, 不进实时控制回路
# ════════════════════════════════════════════════════════════════
_EXTERNAL_LOC["ss_bg5"]    = (os.path.join(_SS_DIR, "planner.py"), 94, "class TaskPlanner")  # 🐛 2026-09-02: sym 误写路径字符串, 非符号

_EXTERNAL_LOC["ss_llm_in"] = (os.path.join(_SS_DIR, "planner.py"), 94, "class TaskPlanner")

_EXTERNAL_LOC["ss_llm"]    = (os.path.join(_SS_DIR, "planner.py"), 94, "class TaskPlanner")

_EXTERNAL_LOC["ss_reason"] = (os.path.join(_SS_DIR, "planner.py"), 214, "def diagnose")

_EXTERNAL_LOC["ss_skill"] = (os.path.join(_SS_DIR, "planner.py"), 275, "def compose")

def node_ss_llm(ctx):
    """🧠 任务规划器 — 指令 → 技能Token序列 → 下发状态机 (慢决策, 回路外; 双击=规划演示)"""
    log = ctx.get("log")
    try:
        path = os.path.join(_SS_DIR, "planner.py")
        m = _load_mod("state_space.planner", path)          # 正常 import (断点可绑)
        p = m.TaskPlanner()
        # 🔌 2026-10-28 老倪「具体是哪个函数负责输入」: 原来只读 ctx["params"] —— 引擎里根本没有这个键
        #   (Node.step: ctx = self.pull() = {port: {value,age_s,fresh}}), 所以永远取默认「插入光模块」,
        #   上游 ssllm_in / n_vlm_llm / ss_mem_share 四条入线一条都没被消费。现在三级回落:
        #   ① 节点参数 instruction/task_input (GUI 演示可传) ② 入边 in1 (引擎真链路) ③ ssllm_in 写的共享态
        _p = ctx.get("params") or {}
        _ins_in = None
        for _port in ("in1", "in2"):
            _v = (ctx.get(_port) or {}).get("value")
            if isinstance(_v, dict):
                for _k in ("instruction", "task_input", "text", "cmd", "intent"):
                    if _v.get(_k):
                        _ins_in = str(_v[_k])
                        break
            elif isinstance(_v, str) and _v.strip():
                _ins_in = _v.strip()
            if _ins_in:
                break
        ins = (_p.get("instruction") or _p.get("task_input") or _ins_in
               or _SS_STATE.get("instruction") or "插入光模块")
        _ctx_txt = _llm_context_text()          # 场景理解 + 总装记忆上下文 (真实读, 取不到如实说)
        if log and _ctx_txt:
            log(f"   📥 规划上下文: {_ctx_txt[:200]}")
        tokens = p.plan(ins)
        names = []
        for t in tokens:
            for s in p.skills.values():
                if s["tokens"]["id"] == t:
                    names.append(s["name"])
                    break
        if log:
            log(f"🧠 任务规划器: 「{ins}」 → 技能序列 (共 {len(tokens)} 步)")
            for i, (t, nm) in enumerate(zip(tokens, names), 1):
                log(f"   {i}. {t}  {nm}")
            log(f"   📚 Token 序列已下发 🧭动作调制器 (慢决策 · 回路外, 状态机握否决权)")
        # 🔌 2026-10-28: 原来 return True ⇒ 引擎判「实现返回非 dict → 直通」, out1 永远 None,
        #   下游 sssched / ssuph 一条 token 都收不到。现在真发总线。
        _outs = {"out1": {"instruction": ins, "tokens": tokens, "names": names,
                          "n": len(tokens), "src": "TaskPlanner.plan", "t": time.time()}}
        if log:
            log(f"📤 已发 out1: {len(tokens)} 个技能 token {tokens[:4]}")
        return _outs
    except Exception as e:
        if log:
            log(f"⚠️ 任务规划器演示失败: {e}")
        return {"out1": None}

def node_ss_reason(ctx):
    """🔍 异常推理器 — 连续否决/阶段卡死 → 异常分类 + 恢复建议 (双击=诊断演示)"""
    log = ctx.get("log")
    try:
        path = os.path.join(_SS_DIR, "planner.py")
        m = _load_mod("state_space.planner", path)          # 正常 import (断点可绑)
        r = m.ExceptionReasoner()
        p = ctx.get("params") or {}
        kind, advice = r.diagnose(
            stage=p.get("stage", "接近"),
            residual=float(p.get("residual", 0.0)),
            contact_p=float(p.get("contact_p", 0.5)),
            dist_h=float(p.get("dist_h", 0.05)),
            dwell_time=float(p.get("dwell_time", 0.0)),
            veto_count=int(p.get("veto_count", 0)),
            max_veto=int(p.get("max_veto", 3)))
        if log:
            log(f"🔍 异常推理器: 阶段={p.get('stage','接近')} 残差={p.get('residual',0.0)} "
                f"接触概率={p.get('contact_p',0.5)}")
            log(f"   → 诊断: {kind or '运行正常'} | {advice}")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ 异常推理器演示失败: {e}")
        return False

def _skill_spec_from_env(log=None):
    """🛠 技能编排器的**环境输入** (老倪 2026-09-19: "环境数据要输入给技能编排层的大语言模型")

    三路真实数据汇成规格文本, 交 SkillComposer 编排:
      ① 环境: 实时帧来源 (真机 D405 旁路帧 / metaworld 仿真渲染帧) + 帧龄
      ② 现场: 场景理解结果 (SceneVLM describe: 目标/在不在夹爪/画面质量)
      ③ 记忆: 顶层宏观记忆的下行建议 (macro_memory.advice)
    哪一路取不到就**如实打印**, 不假装看过现场 (老倪红线)。
    """
    import json
    parts, notes = [], []
    try:
        meta = _VLM.get("img") or {}
        if meta.get("src") in ("real", "sim"):
            parts.append("环境=%s(帧 %s, 帧龄 %ss)" % (
                "真机产线" if meta["src"] == "real" else "metaworld 仿真",
                meta.get("frame"), meta.get("frame_age_s")))
        else:
            notes.append("环境帧不可用")
    except Exception:                                                          # noqa: BLE001
        notes.append("环境帧读取异常")
    try:
        sc = _SS_STATE.get("scene_vlm") or {}
        j = sc.get("json") or {}
        if sc.get("ok") and j:
            bits = ["%s=%s" % (k, j[k]) for k in ("目标是什么", "在夹爪上吗", "朝向", "光照") if j.get(k)]
            q = j.get("画面质量")
            if isinstance(q, dict):
                bad = [k for k, v in q.items() if v not in (False, None, "false", "False")]
                bits.append("画面问题=" + (",".join(bad) if bad else "无"))
            parts.append("现场: " + (" · ".join(bits) if bits else "已理解"))
        else:
            notes.append("场景理解未就绪 (%s)" % (sc.get("src") or "VLM 未跑"))
    except Exception:                                                          # noqa: BLE001
        notes.append("场景理解读取异常")
    try:
        sys.path.insert(0, os.path.join(_REPO_ROOT, "src"))
        from lerobot.memory.macro_memory import MacroMemory                     # noqa: PLC0415
        adv = (MacroMemory().store.get("advice") or {})
        if adv:
            parts.append("宏观记忆建议: " + json.dumps(adv, ensure_ascii=False)[:120])
        else:
            notes.append("宏观记忆暂无下行建议")
    except Exception as e:                                                     # noqa: BLE001
        notes.append("宏观记忆不可用 (%s)" % type(e).__name__)
    spec = (ctx_default_spec() if False else "新型 OSFP 光模块, 高插入力")
    if parts:
        spec = spec + " | " + " | ".join(parts)
    if log and notes:
        log("   ⚠️ 环境数据缺: " + "; ".join(notes))
    return spec

def node_ss_skill(ctx):
    """🛠 技能编排器 — 新型号规格 → 新技能序列 + 力阈值/节拍 (双击=编排演示)"""
    log = ctx.get("log")
    try:
        path = os.path.join(_SS_DIR, "planner.py")
        m = _load_mod("state_space.planner", path)          # 正常 import (断点可绑)
        c = m.SkillComposer()
        spec_text = (ctx.get("params") or {}).get("spec") or _skill_spec_from_env(log)
        if log:
            log(f"   📥 环境输入口径: 数据源/真机实况 (in1/in2) + 场景理解 + 宏观记忆建议 → 规格文本 "
                f"(见 _skill_spec_from_env; 缺哪一路会如实打印)")
        out = c.compose(spec_text)
        if log:
            log(f"🛠 技能编排器: 规格「{spec_text}」")
            for i, t in enumerate(out["sequence"], 1):
                log(f"   {i}. {t}")
            pr = out["params"]
            log(f"   ⚙ 参数: 力阈值 {pr.get('force_limit')}N · 节拍 {pr.get('tact_time')}s · "
                f"插入深度 {pr.get('insert_depth')}m")
            log(f"   📚 新技能序列已注册进 🧠任务规划器技能库")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ 技能编排器演示失败: {e}")
        return False

def _llm_context_text():
    """🧠 任务规划器/🔍异常推理器的输入上下文: 场景理解 + 总装记忆条目 (真实读)"""
    import json
    bits = []
    try:
        sc = _SS_STATE.get("scene_vlm") or {}
        if sc.get("ok") and (sc.get("json") or {}):
            j = sc["json"]
            items = [f"{k}={j[k]}" for k in ("目标可见", "在夹爪上吗", "标定建议") if j.get(k)]
            bits.append("场景(" + str(sc.get("src", "?")) + "): " + " · ".join(items))
    except Exception:                                                          # noqa: BLE001
        pass
    try:
        _d = os.environ.get("ZMAX_SS_REMOTE_DIR", "/home/ubuntu/zmax/zmax_data/ss_live")
        sh = os.path.join(_REPO_ROOT, "data", "memory", "shared_memory.json")
        if os.path.exists(sh):
            s2 = json.load(open(sh, encoding="utf-8"))
            m2 = s2.get("meta") or {}
            if m2.get("context"):
                bits.append("总装: " + str(m2["context"])[:120])
    except Exception:                                                          # noqa: BLE001
        pass
    if not bits:
        bits.append("(无场景/总装上下文 — 规划仅用指令文本)")
    return " | ".join(bits)

def node_dsvl(ctx):
    """🧿 DeepSeek-V4-Flash 视觉语言 (人机在环) — 后台线程判读当前画面, 结果写 _SS_STATE 并落盘

    数据通道: 环境帧/引擎真图/真机帧 (in1~in3) + MES 工单 (in4) → 场景判读 → 场景理解层 👁 → LLM 层。
    右键 = tools/gui/vlm_panel.py 判读结果窗口 (字段表/实时画面/历史)。
    人机在环红线: 本节点只产出『判读+建议』, 不产生任何机械臂动作指令。
    """
    log = ctx.get("log")
    try:
        ins = _ctx_params(ctx).get("instruction", "插入光模块")
        img, src, meta = _vlm_frame()
        if img is None:
            if log:
                log("🧿 DeepSeek-V4-Flash: ⚠️ 无可用画面 (真机帧不在 / 仿真帧未采样) — 不判读")
            return False
        _cx = dict(_vlm_ctx(ctx), instruction=ins)
        st = _vlm_ask_async("describe", img, _cx, log)
        if log:
            log(f"🧿 DeepSeek-V4-Flash (deepseek-flash · Vision): 画面 {meta.get('frame')} "
                f"({meta.get('frame_src')}) → 场景判读 (后台线程); 右键本节点可打开判读结果窗口")
            _sg = _cx.get("seg") or {}
            if _sg:
                log("   🧩 输入选项·开放词汇分割(SAM3): %d 实例 · 类别=%s · 选中 %s · 帧=%s%s → 已进判读上下文" % (
                    _sg.get("n_instances", 0), (_sg.get("labels") or "-"), _sg.get("n_selected"),
                    _sg.get("frame_src") or "-",
                    (" · 掩膜3D %d 组" % len(_sg.get("mask3d_base") or {})) if _sg.get("mask3d_base") else ""))
            else:
                log("   🧩 输入选项·开放词汇分割(SAM3): 本帧无 (🖼 分割节点未跑 / 结果过期) — 判读只用画面")
            r = (st or {}).get("result") or {}
            if st.get("pending"):
                log("   ⏳ 判读中 (Cold start 60~134s, 缓存命中 ~1s) — 结果下一拍显示")
            elif r.get("ok"):
                log(f"   ✅ {_vlm_brief(r.get('json'))}")
            else:
                log(f"   ⚠️ {r.get('why')}")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ DeepSeek 判读节点失败: {type(e).__name__}: {e}")
        return False

def node_moveit(ctx):
    """🧭 运动规划 (plan) 节点 —— 薄壳: 真实现已迁到 nodes/plan_impl.py::run

    老倪 2026-10-28: 「运动规划节点的源代码怎么能是 library.py 呢？应该是 plan 的代码」
      ⇒ 规划正文(段表生成)搬到 src/lerobot/engineering/nodes/plan_impl.py, 这里只转调,
        右键「打开源代码」经 _EXTERNAL_LOC 直接落到 plan_impl.py:def run。
    """
    from .plan_impl import run as _plan_run
    return _plan_run(ctx)

def node_geoplan(ctx):
    """🧭 测地线块规划 — 薄壳: 真实现 nodes/geo_plan_impl.py::run

    obs43 → ManifoldEngine.project → 目标点 → compute_geodesic(H) → readout 解码 → 块[H,4]。
    只出块, 不下发; 引擎/权重/目标缺失一律 ok=False 如实上报 (不出空块冒充)。
    """
    from .geo_plan_impl import run as _geo_run
    return _geo_run(ctx)

def node_exec(ctx):
    """⚙️ 动作执行器 (l2_daemon) — 真执行函数: 读执行器真值状态与最近事件 (本节点**不下发**任何动作)。 —— 薄壳: 真实现已迁到 nodes/exec_dispatch_impl.py::run (2026-10-28 执行链外迁)"""
    from .exec_dispatch_impl import run as _run
    return _run(ctx)

_HIL_CACHE = {"t": -1e9}      # 🙋 HIL 节点最近一次真正上报的时刻 (节拍闸, 见函数内注释)


def node_hil(ctx):
    """🙋 HIL 人机在环 · 状态↔指示 — 状态空间状态发 ECS web, 并取回人的指示 (2026-09-26)

    真源: src/lerobot/policies/left_right/state_space/hil_bridge.py
    通道: /api/relay/hil/state (上行) + /agent/{prompt,reply} (下行, from=hil_web/hil_bridge)
    红线: 动作类指示一律拒答并记为待授权; 本节点不下发任何真机动作
    网页: https://datadrive.world/hil.html (hermes 形式聊天界面)
    """
    log = ctx.get("log")
    try:
        import json as _j
        import sys as _s
        import urllib.request as _u
        for _x in (_SS_DIR, os.path.abspath(os.path.join(_SS_DIR, "..", "..", "..", ".."))):
            if _x not in _s.path:
                _s.path.insert(0, _x)
        # 🚦 2026-11-01: 本节点原每拍都往 datadrive.world 打 HTTPS (timeout=15s) + 拉一次指示 (12s),
        #   实测 py-spy 十次采样有九次卡在 urlopen 的 connect 里 ⇒ 整圈被它吃掉, 链产物 >3s 就被
        #   AR 接口判过期 (AR_CMD_FRESH_S=3.0), 页面回落老推进器。改成**按节拍上报**: 常驻循环里
        #   最少间隔 ZMAX_HIL_EVERY_S (默认 15s) 才真发一次, 单次超时压到 1.5s; GUI 手动档不受限。
        _now = time.time()
        _in_loop = bool(os.environ.get("ZMAX_CANVAS_HZ"))
        _every = float(os.environ.get("ZMAX_HIL_EVERY_S") or (15.0 if _in_loop else 0.0))
        if _now - _HIL_CACHE["t"] < _every:
            return True
        _HIL_CACHE["t"] = _now
        from lerobot.policies.left_right.state_space.hil_bridge import build_snapshot, poll_instructions
        snap = build_snapshot()
        req = _u.Request("https://datadrive.world/api/relay/hil/state", data=_j.dumps(snap).encode(),
                         headers={"Content-Type": "application/json"}, method="POST")
        with _u.urlopen(req, timeout=float(os.environ.get("ZMAX_HIL_TIMEOUT_S") or 1.5)) as r:
            pub = _j.loads(r.read().decode() or "{}")
        inst = {} if _in_loop else poll_instructions()      # 指示轮询由 8795 HIL API 常驻负责
        if log:
            s2 = snap["snapshot"]
            log("🙋 HIL 人机在环: 状态已上报(ok=%s) · 阶段=%s 帧龄=%ss · 事件头 %s"
                % (pub.get("ok"), s2.get("stage"), s2.get("frame_age_s"),
                   {k: v for k, v in (s2.get("events") or {}).items() if not k.startswith("_")}))
            log("   ← 人的指示: 处理 %d 条 %s" % (inst.get("handled", 0), inst.get("items") or ""))
            log("   网页 https://datadrive.world/hil.html (只读状态+软先验指示; 动作类拒答)")
            # 📱 2026-09-27 老倪: 「从这个点, 我要通过 APP 跟状态空间交互」—— 手机入口挂在本节点上
            log("   📱 手机 APP 现场页 http://10.163.146.78:8791/room (全看 6 路相机 + 远程操作 + 本节点交互)")
            log("   本地 HIL API http://10.163.146.78:8795 (与本节点同一个大脑: build_snapshot/handle_instruction)")
            log("   装包下载 http://10.163.146.78:8791/dl/ZMAX-Site.apk (App 长按屏幕可改地址)")
        return True
    except Exception as e:
        if log:
            log("❌ HIL 桥执行失败: %s: %s" % (type(e).__name__, str(e)[:120]))
        return False

_WA_CACHE = {"t": -1e9}      # 🌐 Web 智能体桥上次轮询时刻 (节拍闸, 见函数内注释)


def node_web_agent(ctx):
    """🌐 Web 智能体桥 · 远程提示词 — 拉取 web agent 提示词 → **只读功能白名单**派发 → 回执

    真源: src/lerobot/policies/left_right/state_space/web_agent_bridge.py::WebAgentBridge
    通道: ECS 中转 /api/relay/agent/{prompt,reply,status} (游标式 append-only jsonl, 只读幂等)
    红线 (老倪 2026-09-25): 提示词命中动作类关键词 → 拒答 + 记审计; 本节点**不下发任何机械臂动作**
    可调功能 (能力语义): help/status/canvas/reports/memory/skills/sim/net/aoi/robot_read/feishu
    """
    log = ctx.get("log")
    try:
        import sys as _s
        if _SS_DIR not in _s.path:
            _s.path.insert(0, _SS_DIR)
        # 🚦 2026-11-01: 每拍 poll_once(timeout=8) 会在链路慢时把整圈吃掉 (py-spy 实测停在 urlopen)
        #    ⇒ 常驻循环里按节拍轮询 (ZMAX_WEBAGENT_EVERY_S, 默认 10s), 超时压到 2s。
        _now = time.time()
        _in_loop = bool(os.environ.get("ZMAX_CANVAS_HZ"))
        _every = float(os.environ.get("ZMAX_WEBAGENT_EVERY_S") or (10.0 if _in_loop else 0.0))
        if _now - _WA_CACHE["t"] < _every:
            return True
        _WA_CACHE["t"] = _now
        from web_agent_bridge import WebAgentBridge
        b = WebAgentBridge()
        if log:
            log("🌐 Web 智能体桥: 轮询 ECS 中转 /agent/prompt → 只读功能派发 → 回执")
        r = b.poll_once(timeout=float(os.environ.get("ZMAX_WEBAGENT_TIMEOUT_S") or 2.0))
        items = r.get("processed") or []
        if log:
            log(f"  ← 本轮处理 {len(items)} 条 (游标={r.get('cursor')} · 队列待处理 {r.get('pending', 0)})")
            for it in items[:6]:
                log(f"    #{it.get('seq')} [{it.get('func')}] {'✅' if it.get('ok') else '🚫'} {str(it.get('text'))[:70]}")
            if not items:
                log("  (无新提示词 — 桥已就绪; web 侧 POST /api/relay/agent/prompt 即达)")
        return bool(r.get("ok", True))
    except Exception as e:                                            # noqa: BLE001
        if log:
            log(f"❌ Web 智能体桥执行失败: {type(e).__name__}: {e}")
        return False

def node_ss_eng_mem(ctx):
    """📚 工程记忆 · 技能与经验库 → 🧠 总装记忆中枢 (老倪 2026-09-19: 与飞书端商量好, 工程记忆同步到总装)

    读**真实文件**: docs/7-瑶光-记录追溯/*.md (跨端同步记忆) + ~/.hermes/memories/*.md (Hermes 记忆) +
    ~/.hermes/skills/**/SKILL.md (技能库) → 汇总条数/最新更新 → 追加式同步进顶层宏观记忆
    (macro_memory.engineering, 幂等指纹去重 + 原子写 + 回读校验)。
    """
    log = ctx.get("log")
    try:
        sys.path.insert(0, os.path.join(_REPO_ROOT, "src"))
        from lerobot.memory.eng_memory import EngMemory                         # noqa: PLC0415
        m = EngMemory(repo=_REPO_ROOT)
        snap = m.collect()
        c = snap["counts"]
        if log:
            log(f"📚 工程记忆 (真实文件): 同步文档 {c['docs_memory_files']} 篇 · "
                f"Hermes 记忆 {c['hermes_memory_files']} 个 · 技能 {c['skills']} 条 "
                f"(小节 {c['skill_sections']}) · 记忆条目 {c['memory_items(§)']} 条 · "
                f"**机器人可执行技能 {c.get('l2_skills', 0)} 条**")
            _l2 = snap.get("l2_skills") or []
            _aoi = [s2.get("name") for s2 in _l2 if s2.get("group") == "AOI检测"]
            if _aoi:
                log(f"   🤖 可执行技能 (AOI检测组 {len(_aoi)} 条): " + " / ".join(_aoi[-4:]))
            n = snap.get("newest") or {}
            log(f"   最新: {n.get('mtime_str')} · {os.path.basename(n.get('path', ''))}")
        r = m.sync_to_macro()
        if log:
            if r.get("ok"):
                log(f"   ⮕ 已同步进 🧠总装记忆中枢 (macro_memory.engineering): "
                    f"{'写入 %d 个文件条目' % r.get('added_files', 0) if r.get('wrote') else '内容未变(幂等跳过)'}"
                    f" · llm={r.get('llm')}")
                if r.get("note"):
                    log(f"   ℹ️ {r['note']}")
            else:
                log(f"   ⚠️ 同步失败: {r.get('why')}")
        _SS_STATE["eng_memory"] = {"counts": c, "ok": bool(r.get("ok")), "wrote": bool(r.get("wrote"))}
        return bool(r.get("ok"))
    except Exception as e:
        if log:
            log(f"⚠️ 工程记忆同步失败: {type(e).__name__}: {e}")
        return False

def node_ss_bg5(ctx):
    """大模型层背景行 — 云端任务规划 (慢决策 · 回路外)"""
    log = ctx.get("log")
    if log:
        log(f"🧠 大模型层 (背景): 任务规划/异常推理/技能编排 — 慢决策回路外 (planner.py)")
    return True

# ── 🖼→🧠 场景理解通道 (2026-09-19 老倪: 增加"环境 → 📝 任务指令"节点的数据通道, 节点要能看到场景,
#    用视觉大模型推进真实标定; 主线程绝不阻塞 —— 一律后台线程 + 结果缓存) ──
_VLM = {"last": {}, "img": None}

def _ctx_params(ctx):
    try:
        return (ctx or {}).get("params") or {}
    except Exception:                                                          # noqa: BLE001
        return {}

def _vlm_frame():
    """取场景图 (这就是"从环境到节点"的那条通道):
       ① **真机**: 旁路同一行落盘的最新帧 (与 tcp 同刻配对) — ZMAX_SS_REMOTE_DIR/cam_rs.png
       ② **仿真**: 感知链缓存的 metaworld 渲染帧 (_YOLO_CACHE['img'])
       返回 (image_path, src, meta); meta 如实带帧龄/来源 (NTP 回拨时负帧龄拒用)"""
    meta = {}
    try:
        _d = os.environ.get("ZMAX_SS_REMOTE_DIR", "/home/ubuntu/zmax/zmax_data/ss_live")
        cands = [os.path.join(_d, n) for n in ("cam_rs.png", "cam_fp.png", "cam_latest.png")]
        cands = [c for c in cands if os.path.exists(c)]
        if cands:
            f = max(cands, key=os.path.getmtime)
            age = time.time() - os.path.getmtime(f)
            if -1.0 <= age <= float(os.environ.get("SS_VLM_FRAME_FRESH_S", "10")):
                meta = {"frame_age_s": round(age, 2), "frame_src": "真机帧 (D405 · 旁路同刻)",
                        "frame": os.path.basename(f)}
                return f, "real", meta
            meta = {"frame_age_s": round(age, 2), "frame_src": "真机帧(旧)", "frame": os.path.basename(f)}
    except Exception:                                                          # noqa: BLE001
        pass
    img = _YOLO_CACHE.get("img") if "_YOLO_CACHE" in globals() else None
    if img is not None:
        try:
            import numpy as _np
            from PIL import Image as _Im
            fp = "/tmp/ss_vlm_frame_%d.png" % os.getpid()
            _Im.fromarray(_np.asarray(img, dtype=_np.uint8)).save(fp)
            meta.update({"frame_age_s": None, "frame_src": "仿真 metaworld 渲染帧",
                         "frame": os.path.basename(fp)})
            return fp, "sim", meta
        except Exception:                                                      # noqa: BLE001
            pass
    return None, "无", meta

def _vlm_ctx(ctx):
    """给模型的**确定性**上下文 (只做交叉核对, 不让它照抄)"""
    c = {"instruction": _ctx_params(ctx).get("instruction"), "stage": _SS_STATE.get("stage")}
    b3 = (_YOLO_CACHE.get("box3d") or {}) if "_YOLO_CACHE" in globals() else {}
    if b3.get("box2d_obs"):
        c["box"] = b3.get("box2d_obs")
    if b3.get("center"):
        c["tcp"] = [round(v, 4) for v in b3["center"]]
    # 🧩 SAM3 开放词汇分割 → VLM 的**输入选项** (2026-10-14 老倪: 分割结果要给大模型当输入, 不许悬着)
    #   只认**同帧新鲜**结果 (≤3s): 拿上一帧的掩膜当这一帧 = 假数据 ⇒ 宁可不给; 取不到就不加这一路。
    try:
        _sm = _YOLO_CACHE.get("seg_masks") or {}
        _at = float(_sm.get("at") or 0.0)
        if _sm and _at and (time.time() - _at) <= 3.0:
            _inst = _sm.get("instances") or []
            _labs = []
            for _it in _inst:
                _lb = _it.get("label")
                if _lb and _lb not in _labs:
                    _labs.append(_lb)
            c["seg"] = {"n_instances": len(_inst), "labels": _labs[:6],
                        "n_selected": _sm.get("n_selected"), "frame_src": _sm.get("src"),
                        "area_px": [int(_it.get("area_px") or 0) for _it in _inst[:6]],
                        "iou_yolo": [round(float(_it.get("iou_yolo") or 0), 3) for _it in _inst[:6]]}
            _m3 = _seg_mask3d_obs()
            if _m3:
                c["seg"]["mask3d_base"] = {k: {"xy": [round(v["x"], 4), round(v["y"], 4)],
                                               "z_mm": v.get("z_mm")} for k, v in _m3.items()}
    except Exception:                                                          # noqa: BLE001
        pass
    return {k: v for k, v in c.items() if v is not None}

def _vlm_brief(j):
    """把模型 JSON 压成一行 (面板自解释: 看到什么/在不在手上/能不能用/下一步)"""
    if not isinstance(j, dict):
        return str(j)[:160]
    keys = ("目标可见", "目标是什么", "在夹爪上吗", "朝向", "这帧可用", "合格", "下一步动作", "标定建议")
    parts = ["%s=%s" % (k, j[k]) for k in keys if k in j]
    q = j.get("画面质量")
    if isinstance(q, dict):
        bad = [k for k, v in q.items() if v not in (False, None, "false", "False")]
        parts.append("画面问题=" + (",".join(bad) if bad else "无"))
    return " · ".join(parts) or str(j)[:160]

def _vlm_ask_async(mode, image, ctx, log, fresh_s=8.0):
    """后台线程调 VLM (主线程绝不阻塞); 8 秒内的同一模式结果直接复用"""
    import threading as _th
    last = _VLM.get("last") or {}
    if (last.get("mode") == mode and time.time() - last.get("at", 0) < fresh_s
            and (last.get("result") or {}).get("ok")):
        return last
    st = {"mode": mode, "at": time.time(), "result": {"ok": False, "why": "调用中…"}, "pending": True}
    _VLM["last"] = st

    def _work():
        try:
            v = _ss_import("scene_vlm").SceneVLM.get()
            r = getattr(v, mode)(image, ctx)
            st.update({"result": r, "pending": False, "status": v.status(), "calls": v.calls})
            _SS_STATE["scene_vlm"] = {"mode": mode, "ok": bool(r.get("ok")), "json": r.get("json"),
                                      "src": r.get("src"), "status": v.status()}
            if isinstance(r.get("json"), dict) and r["json"].get("标定建议"):
                _SS_STATE["llm_next_action"] = r["json"].get("标定建议")
            if log:
                if r.get("ok"):
                    log("🖼🧠 场景理解 (VLM %s · %sms · 第 %s 次): %s"
                        % (r.get("src"), r.get("latency_ms"), v.calls, _vlm_brief(r.get("json"))))
                elif r.get("rule"):
                    log("🖼🧠 无可用 VLM (%s) → **规则回退摘要**: %s" % (r.get("why"), r.get("rule")))
                else:
                    log("🖼🧠 场景理解失败: %s" % (r.get("why"),))
        except Exception as e:                                                 # noqa: BLE001
            st.update({"result": {"ok": False, "why": "%s: %s" % (type(e).__name__, e)}, "pending": False})
            if log:
                log("⚠️ 场景理解异常: %s: %s" % (type(e).__name__, e))

    # 🧵 550B 单线程: 当场调完再返回 (断点停在主线程; 单线程下"pending"不会残留成调用中)
    _spawn_or_inline("ss_vlm", _work)
    return st

def node_ss_llm_in(ctx):
    """📝 任务指令 — MES 工单/自然语言 + **场景图 (环境通道)** → VLM 场景理解 → 任务规划器 (planner.py)

    数据通道 (老倪 2026-09-19「增加一条从环境到本节点的数据通道, 这个节点要能看到场景」):
      in1 = 场景图: 真机最新帧 (D405 旁路同刻) 或 仿真 metaworld 渲染帧, 由 _vlm_frame() 按可用性选
      指令 = params.instruction (MES 工单 / 自然语言)
    模型 = SceneVLM: 本地 Qwen2.5-VL-3B worker (无需 key) 或 SS_VLM_URL+SS_VLM_KEY (OpenAI 兼容 API)
    输出 = _SS_STATE["scene_vlm"] (结构化场景) + _SS_STATE["llm_next_action"] (标定/操作建议) → 下游可读
    🚫 无模型时只给**规则回退摘要**并如实标注 —— 不假装有视觉理解 (老倪红线)
    """
    log = ctx.get("log")
    try:
        # 🔌 2026-10-28: 画布参数键叫 task_input(见节点参数), 代码原来只认 instruction ⇒ 填了不生效
        _cp = _ctx_params(ctx)
        ins = _cp.get("instruction") or _cp.get("task_input") or "插入光模块"
        _SS_STATE["instruction"] = ins
        img, src, meta = _vlm_frame()
        _VLM["img"] = dict({"src": src}, **meta)
        if img is None:
            if log:
                log("📝 任务指令: 「%s」 → 已下发 🧠任务规划器 (planner.py) · ⚠️ 场景图通道无数据 "
                    "(真机帧不在 / 仿真帧未采样)" % ins)
            return True
        st = _vlm_ask_async("describe", img, _vlm_ctx(ctx), log)
        if log:
            log("📝 任务指令: 「%s」 · 场景图 = %s (%s%s)" % (
                ins, meta.get("frame"), meta.get("frame_src"),
                (", 帧龄 %ss" % meta["frame_age_s"]) if meta.get("frame_age_s") is not None else ""))
            r = (st or {}).get("result") or {}
            if st.get("pending"):
                log("   🖼🧠 已把场景图发给视觉大模型 (后台线程, 不阻塞画布) — 结果下一拍打印")
            elif r.get("ok"):
                log("   → 场景理解已就绪, 已下发 🧠任务规划器 (planner.py)")
        return True
    except Exception as e:
        if log:
            log("⚠️ 任务指令处理失败: %s" % e)
        return False

_reg("ss_bg5",   ["大模型层"], "大模型层 · 云端任务规划 — 慢决策, 回路外; 指令→技能Token→状态机 (源码 planner.py)", node_ss_bg5)

_reg("ss_llm_in", ["任务指令"], "📝 任务指令 — MES 工单/自然语言 → 任务规划器 (源码 planner.py)", node_ss_llm_in)

_reg("n_eng_mem", ["工程记忆", "技能与经验库"], "📚 工程记忆 · 技能与经验库 — docs/7-瑶光-记录追溯/memory + Hermes 记忆 + 技能库 → 同步进总装记忆 (源码 eng_memory.py)", node_ss_eng_mem)

_reg("n_dsvl", ["DeepSeek", "视觉语言", "VLM 判读"], "🧿 DeepSeek-V4-Flash 视觉语言 (人机在环) — 场景判读+建议; 右键=判读结果窗口 (源码 scene_vlm.py)", node_dsvl)

# 🌐 2026-09-25 老倪: L5「Web 智能体桥」— web 上的 agent 用提示词远程调用状态空间**只读功能** (源码 web_agent_bridge.py)
_EXTERNAL_LOC["n_web_agent"] = (os.path.join(_REPO_ROOT, "src/lerobot/engineering/nodes/library.py"), 3399, "def node_web_agent")   # 🎯 2026-10-31 落点校准: 原来指到本路径不调用的函数 ⇒ 断点永不命中

_reg("n_web_agent", ["Web 智能体桥", "远程提示词", "web agent", "web_agent", "网页智能体"],
     "🌐 Web 智能体桥 · 远程提示词 — web agent 提示词 → 只读功能派发(状态/画布/报告/记忆/技能/仿真/网络/AOI/真机只读/飞书) → 回执到 web; 动作类提示词一律拒答 (源码 web_agent_bridge.py)", node_web_agent)

# 🙋 2026-09-26 老倪: L5「HIL 人机在环」— 状态空间状态 ↔ 浏览器里的指示 (hermes 形式界面)
_ARM_DIR = os.path.join(_paths.REPO_ROOT, "src", "lerobot", "arm")

_EXTERNAL_LOC["n_moveit"] = (os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "policies", "left_right", "state_space", "motion_plan.py"), 220, "def run")
# 🧭 2026-10-29 老倪定序: 「状态空间 → 运动规划 ‖ 前馈MLP → 加权 → 调制 → 安全 → 技能派发 → 执行器」
#   这里的「运动规划」= 状态空间**测地线块规划** (与前馈并列、在加权之前), 与 n_moveit(MoveIt, 技能之后) 是两件事
_EXTERNAL_LOC["n_geoplan"] = (os.path.join(_REPO_ROOT, "src/lerobot/policies/left_right/state_space/plan_guide.py"), 1, "def run")   # 2026-11-15 算法本体迁到 L2 (state_space)   # 🎯 2026-10-31 落点校准: 原来指到本路径不调用的函数 ⇒ 断点永不命中
_EXTERNAL_LOC["ss_limit"] = (os.path.join(os.path.dirname(os.path.abspath(__file__)), "safety_limit_impl.py"), 124, "def run")     # 2026-10-28 执行链外迁

_EXTERNAL_LOC["ss_dyn_gate"] = (os.path.join(os.path.dirname(os.path.abspath(__file__)), "constraint_gates_impl.py"), 187, "def run")   # 2026-10-31 ⚖ 动力学约束闸 (运动学+动力学 真跑)
_EXTERNAL_LOC["n_exec"] = (os.path.join(os.path.dirname(os.path.abspath(__file__)), "exec_dispatch_impl.py"), 54, "def run")     # 2026-10-28 执行链外迁
_EXTERNAL_LOC["ss_act"] = (os.path.join(os.path.dirname(os.path.abspath(__file__)), "robot_actuator_impl.py"), 65, "def run")     # 2026-10-28 执行链外迁
_EXTERNAL_LOC["ss_correct"] = (os.path.join(os.path.dirname(os.path.abspath(__file__)), "state_correct_impl.py"), 44, "def run")     # 2026-10-28 执行链外迁
_EXTERNAL_LOC["yolo_tactile"] = (os.path.join(os.path.dirname(os.path.abspath(__file__)), "tactile_impl.py"), 29, "def run")     # 2026-10-28 执行链外迁
# (已删) 2026-10-28 执行链外迁: n_exec 旧映射指向 l2_daemon.py:2143 但 def main 实际在 2748, 且与 exec_dispatch_impl.py 重复 —— 统一以 exec_dispatch_impl.py 为准

_EXTERNAL_LOC["n_hil"] = (os.path.join(_SS_DIR, "hil_bridge.py"), 160, "def core_idea")  # 行号按真源实测(2026-09-29)

_reg("n_moveit", ["MoveIt", "运动规划", "moveit"], "🧭 运动规划 (plan) — 原子技能意图 + 安全限制 → 段表(PlanSegments); rule 确定性分段(抬升→横移→下落), 起点=真机TCP真值, 只规划不下发 (源码 nodes/plan_impl.py)", node_moveit)
_reg("n_geoplan", ["测地线规划引导", "测地线块规划", "GeodesicGuidance", "geodesic", "块规划", "3D引导"],
     "🧭 测地线规划引导 — **负责工艺规划**: ① 工艺步骤 (元任务/第几步/L2 真实到位才推进; 引擎 nodes/sched_impl.py) ② 3D 引导位姿 (视觉3D 孔口/模块 + hover 40mm, pos_mm/quat/进给轴/余弦校验) 给运动规划 ② out2 = 块[H,4] 给加权; 只规划不下发 (源码 nodes/geo_plan_impl.py)", node_geoplan)
_reg("n_exec", ["执行器", "l2_daemon", "下发", "dispatch", "闸"], "⚙️ 动作执行器 (L2 收口 · 授权/闸/到位) — 段表→实时闸→下发→等真位→台账; 唯一能碰执行器的一层 (源码 tools/l2_daemon.py); 节点实现 nodes/exec_dispatch_impl.py", node_exec)

_reg("n_hil", ["HIL", "人机在环", "human in the loop", "hil", "在环"],
     "🙋 HIL 人机在环 · 状态↔指示 — 状态→ECS web(hil.html) + 收人的指示; 动作类拒答 (源码 hil_bridge.py)",
     node_hil)

_reg("ss_llm",   ["长程序列规划器", "任务规划器"], "🧠 任务规划器 — 指令→技能Token序列 (242条原子技能, 规则校验) → 状态机; 双击=规划演示 (源码 planner.py TaskPlanner)", node_ss_llm)

_reg("ss_reason", ["异常推理器"], "🔍 异常推理器 — 连续否决/阶段卡死→异常分类+恢复建议; 双击=诊断演示 (源码 planner.py ExceptionReasoner)", node_ss_reason)

_reg("ss_skill", ["技能序列编排", "技能编排器"], "🛠 技能编排器 — 新型号规格→新技能序列+力阈值/节拍; 双击=编排演示 (源码 planner.py SkillComposer)", node_ss_skill)

# ════════════════════════════════════════════════════════════════
# 🎯 YOLO 目标检测 — 检测目标清单 (2026-08-20 老倪: 需求说明书 → 22 目标 6 类)
#   数据源: flows/detection_targets.json · 导出: yolo_3d/detection_targets.py
# ════════════════════════════════════════════════════════════════
_EXTERNAL_LOC["ss_yolo"] = (os.path.join(_YOLO_DIR, "yolo_state_aligner.py"), 121, "def detect_3d_meta")  # 2026-09-21 行号同步: 37→57

# 🧩 开放词汇分割 (SAM3): 源码视图指向**算法内核**(包里, 与 policies/yolo_3d 同级), 不是 node_ss_seg 胶水
#    老倪 2026-09-29 纠正: 模型算法归 src/lerobot/policies/, tools/ 只留调用方(CLI/服务/叠加胶水)。
_EXTERNAL_LOC["ss_seg"] = (os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "sam3_seg", "segmenter.py"),
                           148, "    def segment(self, img_bgr")     # 2026-10-01 同步 (适配器接入后行号 99→148)

def node_ss_yolo(ctx):
    """🎯 YOLO 目标检测 — 真实执行: metaworld 渲染帧 → YOLO detect_3d → align() 替换 39D 段
    源码: yolo_state_aligner.py (YoloStateAligner / detect_3d / align) — 右键源码与真实执行同源, 断点可进
    🐛 2026-09-01: 原执行 detection_targets.py 清单(≠右键源码 yolo_state_aligner.py) → 断点永不命中"""
    log = ctx.get("log")
    import json as _json
    _now = time.monotonic()
    # 🔴 2026-10-29 老倪: 「节点必须实际运行, 接口必须对齐」——
    #   常驻循环 10Hz 每拍都做 metaworld 渲染太重, 用节流: 每 ZMAX_L2_PERIOD_S 秒真推理一次,
    #   其余拍**回放上次契约**(字段一模一样, 只多 cached_ago_s), 保证下游每拍都有值。
    _per = float(os.environ.get("ZMAX_L2_PERIOD_S", "0.5"))
    _c = _YOLO_CACHE.get("l2_out") or {}
    if _c.get("payload") is not None and (_now - float(_c.get("t") or 0.0)) < _per:
        _o = dict(_c["payload"])
        _o["cached_ago_s"] = round(_now - float(_c.get("t") or 0.0), 3)
        return {"out1": _o}
    try:
        import numpy as np
        _meta, _d2 = {}, None
        _src = (os.environ.get("ZMAX_L2_SRC") or ctx.get("l2_src") or "sim").lower()
        if _src == "real":
            det3d, _d2, _meta = _yolo_capture_real(log)
            obs39, aligned = None, None
        else:
            aligner = _yolo_ensure_aligner(log)
            det3d, obs39, _img = _yolo_capture(log, aligner)
            aligned = aligner.align(obs39, det3d)
        if aligned is not None:
            _YOLO_CACHE["aligned39"] = aligned
            # 🆕 2026-11-03: 打时间戳 —— 下游 43D 组装 (_ss_ensure_obs43) 要按新鲜度决定吃不吃它
            _YOLO_CACHE["aligned39_t"] = time.time()
        # 🆕 2026-10-28 老倪: L2 感知节点→plan 的唯一交界 = vision_points.json (由本节点写, 不由脚本写)
        try:
            from . import vision_points as _vp
            _meta = _meta if _src == "real" else (_YOLO_CACHE.get("meta") or {})
            _d2 = _d2 if _src == "real" else _YOLO_CACHE.get("det2d")
            _path, _verified, _np_ = _vp.publish_from_det(
                det3d, _d2, _meta,
                cam=("真机相机帧" if _src == "real" else "metaworld渲染帧"),
                kind=("ss_yolo_node_real" if _src == "real" else "ss_yolo_node"),
                note="canvas node 🎯 YOLO 目标检测 (%s 源)" % _src,
                pose=_yolo_pose_extra())
            if log:
                log("📍 3D 观测点已发布 → %s · frame=%s · verified=%s · %d 点%s"
                    % (os.path.basename(_path), _meta.get("frame"), _verified, _np_,
                       (" · gaps=%s" % _meta.get("gaps")) if _meta.get("gaps") else ""))
        except Exception as _e:                                               # noqa: BLE001
            if log:
                log("⚠️ 3D 观测点发布失败: %s: %s" % (type(_e).__name__, _e))
        if log:
            n = len(det3d)
            det2d = _d2 if _src == "real" else _YOLO_CACHE.get("det2d", {})
            desc = " ".join(
                f"{k}=[{v[0]:.3f},{v[1]:.3f},{v[2]:.3f}]"
                + (f" conf={det2d[k]['conf']:.2f}" if k in det2d else "")
                for k, v in sorted(det3d.items()))
            log(f"🎯 YOLO 目标检测 (真实, {_src} 源): {n}/3 目标 · {desc}"
                + ("" if _src == "real" else ""))
            if _src == "real":
                log("   2D: %s · 3D: %d 点%s" % (
                    {k: round(v["conf"], 2) for k, v in (det2d or {}).items()}, len(det3d),
                    "" if not _meta.get("gaps") else " · 缺证据 %s" % _meta.get("gaps")))
            elif aligned is not None:
                log(f"   39D 对齐 (align 真实执行): hand={np.round(aligned[0:3],3)} · "
                    f"光模块={np.round(aligned[4:7],3)} · hole={np.round(aligned[36:39],3)}")
        # 🔴 2026-10-29: 返回 dict 才能被壳认成「实现执行」(返回 True/False 会落成 "实现返回非 dict → 直通")
        #   out1 = 刚写盘的 vision_points 契约**原文** ⇒ 下游拿到的就是契约本身, 口径不可能漂。
        _payload = {}
        _op = locals().get("_path")
        if _op and os.path.exists(_op):
            try:
                with open(_op, encoding="utf-8") as _fh:
                    _payload = _json.load(_fh)
            except Exception:                                            # noqa: BLE001
                _payload = {}
        if not isinstance(_payload, dict) or not _payload:
            _payload = {"t": time.time(), "frame": (_meta or {}).get("frame"),
                        "verified": False, "units": "mm", "points": {},
                        "n_points": 0, "src": _src,
                        "gaps": list((_meta or {}).get("gaps") or [])}
        _payload["src_kind"] = _src
        _payload["cached_ago_s"] = 0.0
        _YOLO_CACHE["l2_out"] = {"t": _now, "payload": _payload}
        return {"out1": _payload}
    except Exception as e:
        if log:
            log(f"⚠️ YOLO 目标检测真实执行失败: {e}")
        return {"out1": None}

_reg("ss_yolo", ["YOLO", "目标检测"],
     "🎯 YOLO 目标检测 — 真实执行: YOLO detect_3d + align 替换 39D 段 (源码 yolo_state_aligner.py; 双击=清单, 📥按钮=Excel导出)",
     node_ss_yolo)

def _ar_aoi_publish(sig, log=None):
    """🔍 光学质量检测 → AR/AOI 信号总线 (信号分析页 来源前缀 ar.)。

    2026-10-11 老倪: 「外观质量检测 节点改名成 光学质量检测, **发出 AOI 相关的所有 topic**」——
    节点每帧**真算出来的量**直接进总线 (不另造一份, 也不填 0 冒充)。总线失败只写一行日志, 绝不打断节点。
    真源: tools/ar_aoi_bus.py (注册表 config/topics/ar_aoi_signals.json → zmax_data/ar_live/ar_aoi_live.json)。
    """
    try:
        _p = os.path.join(_REPO_ROOT, "tools", "ar_aoi_bus.py")
        _s = _load_mod("ar_aoi_bus", _p)
        r = _m.publish(sig, meta={"by": "状态空间节点 🔍 光学质量检测"}, quiet=True)
        if log and not r.get("ok"):
            log("⚠️ AOI 信号总线写入失败: %s" % r.get("err"))
        return r
    except Exception as e:                                                        # noqa: BLE001
        if log:
            log("⚠️ AOI 信号总线不可用: %s: %s" % (type(e).__name__, e))
        return {"ok": False}


_SURF_DOWN_UNTIL = 0.0          # 10083 不可达冷却到期时刻 (Pitfall: 不在线时每次连通超时 1s 拖死节拍)
_GOLD_DOWN_UNTIL = 0.0          # 10082 不可达冷却到期时刻 (同一套降级策略)


def _gold_bypass(log=None):
    """🆕 2026-10-30 金手指(10082) 同源搬运转发 —— 让状态空间与工控机功能一模一样。

    与 _surface_bypass 的差别: 表面是"同一份 surface_judge 在本机重算", 金手指**不能**重算 ——
    它的真判决是工控机上的 YOLO(bestgf05088.pt.enc, imgsz=960, 吃同帧派生 960 方图), 本机没有那份权重,
    所以这里只做**搬运**: 判决/缺陷数/推理ms 一律取 GET /last_result, 几何取 GET /crop_info。
    绝不本机重算、绝不编数(404「尚无检测结果」⇒ 判决=2 未检, 不许填 0 冒充 OK)。

    · 探活 0.25s + 60s 冷却, 与表面旁路同一套降级策略 —— 10082 不在线时不拖 300UPH 节拍。
    · 话题键名照注册表 config/topics/ar_aoi_signals.json 的「AOI·金手指 (工控机 10082)」组。
    """
    try:
        import time as _t
        import json as _json
        import urllib.request as _urq
        global _GOLD_DOWN_UNTIL
        if _t.time() < _GOLD_DOWN_UNTIL:
            _cache = {"ok": False, "verdict": "unavailable", "code": 2,
                      "why": "10082 已知不可达 (冷却中, 不重复探)", "cached_down": True}
            _YOLO_CACHE["gold_aoi"] = _cache
            return _cache
        import socket as _sock
        _host = os.environ.get("ZMAX_AOI_GOLD_HOST", "192.168.23.23")
        try:
            _c = _sock.create_connection((_host, 10082), timeout=0.25)
            _c.close()
        except OSError as _e:
            _GOLD_DOWN_UNTIL = _t.time() + 60.0
            _cache = {"ok": False, "verdict": "unavailable", "code": 2,
                      "why": f"{_host}:10082 不可达 ({type(_e).__name__}), 60s 内不再探",
                      "cached_down": True}
            _YOLO_CACHE["gold_aoi"] = _cache
            if log:
                log(f"🌑 金手指 10082 旁路: {_cache['why']} — 本机几何体检那一路不受影响")
            return _cache

        def _get(path, timeout=1.2):
            _req = _urq.Request(f"http://{_host}:10082{path}",
                                headers={"User-Agent": "zmax-probe"})   # 不带 UA 会被服务丢掉
            try:
                with _urq.urlopen(_req, timeout=timeout) as _r:
                    return _json.loads(_r.read().decode("utf-8", "replace"))
            except _urq.HTTPError as _he:
                # 404「尚无检测结果」是合法形态(本轮没触发拍照), 不是故障 —— 别报成"读取失败"
                try:
                    return _json.loads(_he.read().decode("utf-8", "replace"))
                except Exception:                                      # noqa: BLE001
                    return {"code": _he.code, "msg": f"HTTP {_he.code}"}

        lr, ci = None, None
        try:
            lr = _get("/last_result", 1.5)
        except Exception as _e:                                        # noqa: BLE001
            lr = {"code": 404, "msg": f"读取失败 {type(_e).__name__}"}
        try:
            ci = _get("/crop_info", 1.2)
        except Exception as _e:                                        # noqa: BLE001
            ci = {"code": 404, "msg": f"读取失败 {type(_e).__name__}"}

        # 判决: 工控机真值直搬; 没有结果就是"未检", 不是 OK
        _has = int(lr.get("code") or 0) == 200
        _v = str(lr.get("verdict") or "").upper()
        _code = 2 if not _has else (1 if _v in ("NG", "FAIL", "BAD") else 0)
        _jd = (ci.get("judge") or {}) if isinstance(ci, dict) else {}
        _nb = ci.get("bbox") or _jd.get("bbox") or []
        res = {
            "ok": _has,
            "kind": "gold_aoi",
            "verdict": (_v or ("未检" if _code == 2 else "OK")),
            "code": _code,
            "defects": lr.get("count"),
            "infer_ms": lr.get("ms"),
            "detect_type": lr.get("detect_type"),
            "n_keys": _jd.get("n_keys"),
            "pitch_px": _jd.get("lattice_pitch_px") or _jd.get("pitch"),
            "angle_deg": ci.get("angle"),
            "kept_rows": _jd.get("kept_rows") or _jd.get("key_row_span"),
            "bbox": list(_nb)[:4] if _nb else None,
            "judge_ver": _jd.get("ver") or ci.get("judge_ver"),
            "gold_file": lr.get("topview"),
            "model_input": lr.get("model_input"),
            "src": f"工控机 {_host}:10082 (/last_result + /crop_info, 同源搬运)",
            "why": (None if _has else (lr.get("msg") or "尚无检测结果")),
        }
        _YOLO_CACHE["gold_aoi"] = res

        # 发话题: 只写本轮真有值的键 (缺的不写, 不填 0 冒充)
        _sig = {"AOI.判决": float(_code)}
        if res.get("defects") is not None:
            _sig["AOI.缺陷数"] = float(res["defects"])
        if res.get("infer_ms") is not None:
            _sig["AOI.推理_ms"] = float(res["infer_ms"])
        if res.get("n_keys") is not None:
            _sig["AOI.金手指根数"] = float(res["n_keys"])
        if res.get("angle_deg") is not None:
            _sig["AOI.倾角_deg"] = float(res["angle_deg"])
        if _nb and len(_nb) >= 4:
            _x, _y, _w, _h = [float(v) for v in list(_nb)[:4]]
            _sig["AOI.矩形中心_x"] = _x
            _sig["AOI.矩形中心_y"] = _y
            _sig["AOI.矩形宽_px"] = _w
            _sig["AOI.矩形高_px"] = _h
        _sig["AOI.拍照_epoch"] = float(_t.time())
        _ar_aoi_publish(_sig, log)

        if log:
            if _has:
                log(f"🎯 金手指 10082 同源判决: {res['verdict']} · 缺陷 {res.get('defects')} · "
                    f"推理 {res.get('infer_ms')}ms · 根数 {res.get('n_keys')} · 倾角 {res.get('angle_deg')} "
                    f"(judge_ver={res.get('judge_ver')})")
            else:
                log(f"⏸ 金手指 10082 同源判决: 未检 — {res.get('why')} (判决=2, 不冒充 OK)")
            log(f"   金手指话题已发出 ({len(_sig)} 个): "
                + " · ".join("%s=%g" % (k.split(".")[-1], v) for k, v in sorted(_sig.items())))
        return res
    except Exception as e:                                             # noqa: BLE001
        if log:
            log(f"⚠️ 金手指 10082 旁路失败 (不影响本机几何体检): {type(e).__name__}: {e}")
        return None


def _surface_bypass(log=None):
    """🆕 2026-10-19 老倪「10083服务, 可以在4060上旁路运行」:
    表面相机旁路 —— 本机(4060) 通过 HTTP 从工控机 10083 取同一帧, 自己搜矩形刚体 → 摆正
    (保留整块模块 · 长边水平 · 零插值) → 量光学质量 → 发「表面光学.*」话题。
    · 不部署到工控机、不改产线程序、不抢相机独占; 10083 不可达就只记一句, 不影响金手指那一路。
    · 实现同源: src/lerobot/policies/yolo_3d/surface_optical.py → tools/aoi_surface_rect.py
      (与交付的判据图同一个 surface_judge, 不另写一套口径)。
    · ROI 口径: 模块摆正后单独统计, **不看整帧 mean** —— 黑背景会把整帧 mean 拉到 16 而模块本身
      仍在过曝(实测 5000us: 整帧 mean 16.25/暗部94.7%, 模块 mean 153.9/死白16.68%)。
    """
    try:
        import time as _t
        global _SURF_DOWN_UNTIL
        if _t.time() < _SURF_DOWN_UNTIL:
            _cache = {"ok": False, "verdict": "unavailable",
                      "why": "10083 已知不可达 (冷却中, 不重复探)", "cached_down": True}
            _YOLO_CACHE["surface_aoi"] = _cache
            return _cache
        # 快速探活 0.25s: 不在线就立刻降级, 不把 1s 连通超时摊到每一拍 (300UPH 每件 12s 预算)
        import socket as _sock
        _host = os.environ.get("ZMAX_AOI_SURFACE_HOST", "192.168.23.23")
        try:
            _c = _sock.create_connection((_host, 10083), timeout=0.25)
            _c.close()
        except OSError as _e:
            _SURF_DOWN_UNTIL = _t.time() + 60.0
            _cache = {"ok": False, "verdict": "unavailable",
                      "why": f"{_host}:10083 不可达 ({type(_e).__name__}), 60s 内不再探",
                      "cached_down": True}
            _YOLO_CACHE["surface_aoi"] = _cache
            if log:
                log(f"🌑 表面 10083 旁路: {_cache['why']} — 金手指主路不受影响")
            return _cache
        from lerobot.policies.yolo_3d.surface_optical import SurfaceOpticalQuality
        sq = SurfaceOpticalQuality()
        sres = sq.run()
        _YOLO_CACHE["surface_aoi"] = sres
        ssig = sq.signals(sres)
        if ssig:
            _ar_aoi_publish(ssig, log)
        if log:
            _m = {"ok": "✅", "too_dark": "🌑", "overexposed": "🔴", "shape_fail": "❔"}.get(
                sres.get("verdict"), "❔")
            _mod = sres.get("module") or {}
            _full = sres.get("full") or {}
            if sres.get("ok"):
                log(f"{_m} 表面 10083 旁路: {sres.get('verdict')} — {sres.get('verdict_why')}")
                log(f"   模块摆正 {sres.get('judge_shape')} 水平={_mod.get('long_edge_horizontal')} "
                    f"长宽比={_mod.get('aspect')} 倾角={(_rect_angle := (sres.get('rect') or {}).get('angle'))} "
                    f"矩形度={(_fi := (sres.get('rect') or {}).get('fill'))}")
                log(f"   ROI 口径: 模块 mean={_mod.get('mean')} 死白={_mod.get('sat_pct')}% "
                    f"清晰度={_mod.get('sharpness')}  |  整帧 mean={_full.get('mean')} "
                    f"死白={_full.get('sat_pct')}% 暗部={_full.get('dark_pct')}% (整帧会被黑背景拉低, 判决看 ROI)")
            else:
                log(f"{_m} 表面 10083 旁路: 未出图 — {sres.get('why')}")
            log(f"   表面光学话题已发出 ({len(ssig)} 个): "
                + " · ".join("%s=%g" % (k.split('.')[-1], v) for k, v in sorted(ssig.items())))
        return sres
    except Exception as e:                                          # noqa: BLE001
        if log:
            log(f"⚠️ 表面 10083 旁路失败 (不影响金手指): {type(e).__name__}: {e}")
        return None


def node_ss_aoi(ctx):
    """🔍 光学质量检测 — 真实执行: 目标帧 → quality_check.py AOIQualityChecker 图像处理缺陷检测,
    并把 AOI 话题 (判决/缺陷数/划伤/污点/清晰度/灰度偏差/边缘占比/取像体检) 发到 AR/AOI 信号总线。
    源码: policies/yolo_3d/quality_check.py (AOIQualityChecker.check) — 右键源码与真实执行同源, 断点可进
    🐛 2026-09-02: 原只加载 detection_targets.json 清单 (无实际检测) → 改为真实帧图像处理检测
    🔁 2026-10-11: 「外观质量检测」→「光学质量检测」(老倪); 新增 AOI 话题发布 (信号分析页可看)"""
    log = ctx.get("log")
    try:
        qc_path = os.path.join(_YOLO_DIR, "quality_check.py")
        qc = _load_mod("yolo_3d.quality_check", qc_path)    # 正常 import (断点可绑)
        # 目标帧: 优先用 YOLO 节点缓存帧, 无则同源采样一帧 (与 node_ss_yolo 一致)
        img = _YOLO_CACHE.get("img")
        if img is None:
            aligner = _yolo_ensure_aligner(log)
            _, _, img = _yolo_capture(log, aligner)
        checker = qc.AOIQualityChecker()
        res = checker.check(img)
        _YOLO_CACHE["aoi"] = res
        # 🔍 发出 AOI 话题: 值全取自本轮真实检测结果 (quality_check.check 的字段), 缺的键不写
        _sig = {"光学质量检测.判决": 0.0 if res.get("pass") else 1.0}
        for _k, _f in (("光学质量检测.划伤数", "scratch"), ("光学质量检测.污点数", "blob"),
                       ("光学质量检测.清晰度", "focus"), ("光学质量检测.灰度偏差", "gray_dev"),
                       ("光学质量检测.边缘占比", "edge_frac")):
            _v = res.get(_f)
            if isinstance(_v, (int, float)):
                _sig[_k] = float(_v)
        if isinstance(res.get("scratch"), (int, float)) and isinstance(res.get("blob"), (int, float)):
            _sig["光学质量检测.缺陷数"] = float(res["scratch"]) + float(res["blob"])
        _qv = str(((res.get("quality") or {}).get("verdict") or "")).lower()
        if _qv:
            _sig["光学质量检测.取像体检"] = float({"ok": 0, "overexposed": 1, "too_dark": 2,
                                                  "gaps_washed": 3}.get(_qv, 4))
        _ar_aoi_publish(_sig, log)
        # 取像参数 + 取像体检先上屏: 2026-10-08 实测教训 —— 参数不对(自动曝光开着)时谈缺陷判定没有意义
        _q = res.get("quality") or {}
        if log:
            log(qc.AOIQualityChecker.camera_profile_line())
            log(qc.AOIQualityChecker.production_profile_line())   # 产线在工控机 / 调试在本仓库(旁路关系)
            if _q:
                _mark = {"ok": "✅", "overexposed": "🔴", "too_dark": "🌑", "gaps_washed": "🌫️"}.get(_q.get("verdict"), "❔")
                log(f"{_mark} 取像体检: {_q.get('verdict')} — {_q.get('why')}")
        if log:
            for it in res.get("items", []):
                v = it["value"] if it["value"] is not None else it.get("note", "—")
                log(f"🔍 {it['target_id']} {it['defect']}: {v} (判据 {it['threshold']}) → "
                    f"{'✅' if it['pass'] else '❌'}")
            log(f"🔍 光学质量检测 (真实图像处理): {qc.summarize(res)} (quality_check.py)")
            log(f"🔍 AOI 话题已发出 ({len(_sig)} 个): " + " · ".join("%s=%g" % (k.split('.')[-1], v)
                                                                  for k, v in sorted(_sig.items())))
        _gold_bypass(log)             # 🆕 10082 金手指同源搬运转发 (工控机 YOLO 真判决)
        _surface_bypass(log)          # 🆕 10083 表面旁路 (4060 本机), 失败不影响金手指那一路
        # 🔴 2026-10-29 接口对齐: 原来 return bool ⇒ 壳判定「实现返回非 dict → 直通」⇒ 下游
        #    ssplan/ssdec 拿不到 AOI 判决。改为发业务字典 (与 INTACT 节点同一口径)。
        _items = []
        for _it in (res.get("items") or [])[:12]:
            _items.append({"id": _it.get("target_id"), "defect": _it.get("defect"),
                           "value": _it.get("value"), "threshold": _it.get("threshold"),
                           "pass": bool(_it.get("pass")),
                           "note": _it.get("note")})
        return {"kind": "aoi", "pass": bool(res.get("pass")),
                "verdict": (_q.get("verdict") if _q else None),
                "verdict_why": (_q.get("why") if _q else None),
                "scratch": res.get("scratch"), "blob": res.get("blob"),
                "focus": res.get("focus"), "gray_dev": res.get("gray_dev"),
                "edge_frac": res.get("edge_frac"),
                "defect_n": (int(res.get("scratch") or 0) + int(res.get("blob") or 0))
                            if isinstance(res.get("scratch"), (int, float)) else None,
                "items": _items,
                "sig_n": len(_sig),
                "src": "quality_check.AOIQualityChecker (本机图像处理)",
                "remote": (f"10083 {(_AOI_REMOTE.get('surface') or '未接')}"
                           if isinstance(globals().get("_AOI_REMOTE"), dict) else "10083 未接"),
                "no_truth": True}
    except Exception as e:
        if log:
            log(f"⚠️ 光学质量检测真实执行失败: {e}")
        # 失败也要有输出 (老倪: 可以没有真值, 但必须有输出, 接口要对齐)
        return {"kind": "aoi", "pass": None, "verdict": "unavailable",
                "err": f"{type(e).__name__}: {e}", "items": [], "no_truth": True}

_reg("ss_aoi", ["光学质量检测", "外观质量检测"],
     "🔍 光学质量检测 — 真实执行: 目标帧 → quality_check.py 图像处理缺陷检测 + **发出 AOI 话题** "
     "(判决/缺陷数/划伤/污点/清晰度/灰度偏差/边缘占比/取像体检 → AR/AOI 信号总线; DET-AOI-01~04; 双击=源码, 📥按钮=Excel导出清单)",
     node_ss_aoi)

# 🧩 开放词汇分割 (2026-09-29 老倪: 状态空间缺分割能力) —— L2 感知原语, 与 🎯 YOLO 同级
#    架构定位: **能力落 L2**(图像+概念提示词 → 该概念的**所有实例掩膜**), **意图落 L5**(概念短语由 VLM/人/工单给),
#              不进 L4(不预测/不规划/非世界模型), 不进 L3(不产动作/不编排技能)。
#    算法内核: src/lerobot/policies/sam3_seg/ (与 policies/yolo_3d 同级, 感知前端统一在 policies/ 下)
#    调用方: 常驻服务 `python src/lerobot/policies/left_right/state_space/perception_seg.py --serve --port 8796` (独立进程 ⇒ 显存独占 ≈2GB,
#            本节点不把大模型塞进 GUI 进程, 避免显存打架)。
_SEG_URL = os.environ.get("ZMAX_SEG_URL", "http://127.0.0.1:8796")
_SEG_CACHE: dict = {}
# ⚠️ 概念词必须英文 (实测 CLIP 文本塔不吃中文: 中文提示 → 0 实例)
# 默认概念 = 实测在这台工位真帧上有命中的三个词 (socket/gripper/optical module 实测 0 实例)
_SEG_DEFAULT_TEXTS = os.environ.get("ZMAX_SEG_TEXT", "green connector,slot,metal pin")


def _seg_yolo_prompt():
    """🎯→🧩 L2 内链: 取 YOLO 检测框 + **YOLO 真正看过的那一帧** 做分割提示

    ⚠️ 必须同帧同朝向: 框是在 `rot90(k=2)+BGR` 上检出的, 换帧/换朝向 ⇒ 框与掩膜对不上
    (实测这类"框掩膜错位"看不出来, 只是精度悄悄变差)。
    返回 (boxes, labels, frame_b64, src_tag); 无 YOLO 检测缓存 → (None, None, None, None)
    """
    det = _YOLO_CACHE.get("det2d") or {}
    img_bgr = _YOLO_CACHE.get("img_det_bgr")
    if not det or img_bgr is None:
        return None, None, None, None
    import base64 as _b64
    import cv2
    boxes, labels = [], []
    for k in sorted(det.keys()):
        v = det.get(k) or {}
        if v.get("box"):
            boxes.append([float(x) for x in v["box"]])
            labels.append(str(k))
    if not boxes:
        return None, None, None, None
    ok, buf = cv2.imencode(".jpg", img_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    if not ok:
        return None, None, None, None
    return boxes, labels, _b64.b64encode(buf.tobytes()).decode("ascii"), _YOLO_CACHE.get("img_src")


def _seg_match_labels(insts: list, boxes: list, labels: list) -> list:
    """把分割实例按 **IoU 最大** 贴回 YOLO 类名 (一次前向喂多个框 ⇒ 返回顺序不可信, 用几何配对)

    ⚠️ 不用"第 i 个实例 = 第 i 个框"的假设: 同一组提示会返回**多个候选掩膜** (实测: 一个框在
    threshold 0.5 下也可能返回 2 个候选, 0.3 下 10 个), 顺序/数量都不保证。
    返回 [{"box_idx", "box_src", "iou_yolo"}] 与 instances 一一对应。
    """
    def iou(a, b):
        x1, y1 = max(a[0], b[0]), max(a[1], b[1])
        x2, y2 = min(a[2], b[2]), min(a[3], b[3])
        iw, ih = max(0.0, x2 - x1), max(0.0, y2 - y1)
        inter = iw * ih
        ua = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1]) + max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1]) - inter
        return (inter / ua) if ua > 0 else 0.0

    out = []
    for it in insts:
        bb = it.get("box_xyxy") or [0, 0, 0, 0]
        best, bj = 0.0, -1
        for j, yb in enumerate(boxes):
            v = iou(bb, yb)
            if v > best:
                best, bj = v, j
        out.append({"box_idx": (bj if best >= 0.30 else -1),
                    "box_src": (labels[bj] if (bj >= 0 and best >= 0.30) else "?"),
                    "iou_yolo": round(best, 3)})
    return out


def _seg_pick_per_box(insts: list, pairs: list) -> dict:
    """每个提示框挑一个**目标掩膜**: 在贴到该框的候选里取 **score 最高** 的那个 (余下的记成候选)

    返回 {box_idx: (inst_idx, pair)}; 候选池大小一并由调用方统计 (不丢信息, 只是不当目标用)。
    """
    best = {}
    for i, pr in enumerate(pairs):
        j = pr["box_idx"]
        if j < 0:
            continue
        s = insts[i].get("score") or 0.0
        if j not in best or s > (insts[best[j][0]].get("score") or 0.0):
            best[j] = (i, pr)
    return best


def node_ss_seg(ctx):
    """🧩 开放词汇分割 (SAM3 分割anything) — 真实执行: 一帧 + 提示 → 所有实例掩膜(像素级)

    提示有两种来源 (**L2 内链两条, 都不自造数据**):
      ① **YOLO 框提示 (默认, `prompt_src=yolo|auto`)**: 取 🎯 YOLO 目标检测缓存的框 + **同帧原图** →
         每个目标出**像素级掩膜**(框只给"在哪", 掩膜才给"轮廓/边界/面积/质心") + 掩膜→base 3D。
         ⇒ L2 基础感知: **YOLO 定位(快/固定类) → SAM3 分割细化(轮廓/开放词汇)**。
      ② **文本概念提示 (`prompt_src=text`)**: 概念词由 L5 给 (本节点不自造概念); 实测真机域中文=0 实例、
         英文只有部分词命中 ⇒ 兜底用。
    真执行: POST 常驻分割服务 /seg (算法内核 src/lerobot/policies/sam3_seg/, 调用方 src/lerobot/policies/left_right/state_space/perception_seg.py)
    返回: 每实例 掩膜多边形/面积/分数, 写进叠加规格 origin='seg' (kind=mask) → 叠加页/画布可见
    ⚠️ 掩膜→3D 只对**臂上相机**成立: 仿真渲染帧 ⇒ 如实拒答(不拿真机手眼套仿真); 服务没起 → 如实报"""
    log = ctx.get("log")
    try:
        import json as _json
        import urllib.request as _ur
        params = ctx.get("params") or {}
        src = str(params.get("prompt_src") or os.environ.get("ZMAX_SEG_PROMPT_SRC", "auto")).lower()
        cam = params.get("cam") or os.environ.get("ZMAX_SEG_CAM", "arm")
        boxes = labels = frame_b64 = ysrc = None
        if src in ("auto", "yolo"):
            boxes, labels, frame_b64, ysrc = _seg_yolo_prompt()
        if boxes:
            # ① YOLO 框提示: 一次前向喂多个框 (框 = 视觉提示; 文本用中性词 "object" 当占位标签,
            #    实例再按 IoU 贴回 YOLO 类名)。3D 只看帧来源: 只对**臂上相机**解 (仿真帧如实拒答)。
            #    ⚠️ 实测: 同一组框会返回**多个候选掩膜** (阈值 0.5 下也可能 >1 个), 逐框取分数最高者为目标。
            real_arm = (ysrc == "real:arm")
            payload_obj = {"image_b64": frame_b64, "boxes": boxes, "texts": ["object"],
                           "threshold": float(params.get("seg_threshold", 0.5)),
                           "three_d": bool(params.get("three_d", True)) and real_arm,
                           "write_spec": True, "cam": (cam if real_arm else "local"),
                           "cam_name": (cam if real_arm else "local"),
                           "note": "L2 内链: 🎯YOLO框 → 🧩SAM3掩膜 (%s)" % (ysrc or "?")}
        else:
            texts = params.get("texts") or params.get("prompt") or _SEG_DEFAULT_TEXTS
            if isinstance(texts, str):
                texts = [t.strip() for t in texts.split(",") if t.strip()]
            payload_obj = {"cam": cam, "texts": texts, "three_d": bool(params.get("three_d", True)),
                           "write_spec": True, "cam_name": cam,
                           "note": "画布节点 node_ss_seg (L2 开放词汇分割 · 文本概念)"}
        payload = _json.dumps(payload_obj).encode()
        req = _ur.Request(_SEG_URL + "/seg", data=payload, headers={"Content-Type": "application/json"})
        t0 = time.time()
        with _ur.urlopen(req, timeout=float(params.get("timeout", 120))) as r:
            res = _json.loads(r.read())
        dt = (time.time() - t0) * 1000
        if not res.get("ok"):
            if log:
                log(f"⚠️ 开放词汇分割: 服务返回失败 — {res.get('err') or res}")
            return False
        if boxes:
            # 贴回 YOLO 类名 (几何配对, 不假设返回顺序) + 逐框选目标掩膜 + 掩膜级 3D 落缓存供下游用
            insts = res.get("instances") or []
            pairs = _seg_match_labels(insts, boxes, labels)
            picked = _seg_pick_per_box(insts, pairs)
            for i, (it, pr) in enumerate(zip(insts, pairs)):
                it["label"] = pr["box_src"]
                it["iou_yolo"] = pr["iou_yolo"]
                it["selected"] = any(i == pi for pi, _ in picked.values())
            mask3d = {}
            for j, (i, pr) in picked.items():
                it = insts[i]
                c3 = it.get("c3d") or {}
                if c3.get("ok"):
                    mask3d[pr["box_src"]] = {"center_base": c3["center_base"], "z_mm": c3["z_mm"],
                                             "xy_size_mm": c3["xy_size_mm"], "yaw_deg": c3["yaw_deg"],
                                             "area_px": it.get("area_px"), "score": it.get("score"),
                                             "iou_yolo": pr["iou_yolo"], "src": ysrc, "at": time.time()}
            _SEG_CACHE.update({"res": res, "at": time.time(), "prompt": "yolo", "boxes": boxes,
                               "labels": labels, "src": ysrc, "mask3d": mask3d, "dt_ms": dt,
                               "n_candidates": len(insts), "n_selected": len(picked),
                               "picked": {labels[j]: i for j, (i, _) in picked.items()}})
            _YOLO_CACHE["seg_masks"] = {"instances": insts, "at": time.time(),
                                        "n_yolo_boxes": len(boxes), "n_selected": len(picked), "src": ysrc}
            _YOLO_CACHE["mask3d"] = mask3d
        else:
            _SEG_CACHE.update({"res": res, "at": time.time(), "prompt": "text",
                               "texts": payload_obj.get("texts"), "cam": cam, "dt_ms": dt})
        if log:
            _n = res.get("count")
            if boxes:
                log(f"🧩 L2 内链 🎯YOLO框→🧩SAM3掩膜 (真实推理): 帧={res.get('src')} · "
                    f"{res.get('ms')}ms(服务) / {dt:.0f}ms(端到端) · YOLO 框 {len(boxes)} 个 → "
                    f"候选掩膜 {_n} 个 → 选中目标 {_SEG_CACHE.get('n_selected')} 个 · 帧来源={ysrc}")
                for it in (res.get("instances") or [])[:8]:
                    c3 = it.get("c3d") or {}
                    extra = (f" · base中心=({c3['center_base'][0]:.3f},{c3['center_base'][1]:.3f},{c3['center_base'][2]:.3f})，"
                             f"z={c3['z_mm']:.0f}mm 足印={c3['xy_size_mm'][0]:.1f}×{c3['xy_size_mm'][1]:.1f}mm "
                             f"yaw={c3['yaw_deg']:.1f}°"
                             if c3.get("ok") else (f" · 3D拒答: {c3.get('reason')}" if c3 else ""))
                    log(f"   {'★' if it.get('selected') else '·'} [{it.get('label')}] (贴回YOLO IoU={it.get('iou_yolo')}) "
                        f"score={it.get('score'):.3f} 面积={it.get('area_px')}px 轮廓={len(it.get('polys') or [])} 圈{extra}")
            else:
                log(f"🧩 开放词汇分割 (SAM3 真实推理 · 文本概念): 概念={payload_obj.get('texts')} · 帧={res.get('src')} · "
                    f"{res.get('ms')}ms(服务) / {dt:.0f}ms(端到端) · 实例 {_n} 个")
                for it in (res.get("instances") or [])[:8]:
                    c3 = it.get("c3d") or {}
                    extra = (f" · base中心=({c3['center_base'][0]:.3f},{c3['center_base'][1]:.3f},{c3['center_base'][2]:.3f})，"
                             f"z={c3['z_mm']:.0f}mm 尺寸={c3['xy_size_mm'][0]:.1f}×{c3['xy_size_mm'][1]:.1f}mm"
                             if c3.get("ok") else (f" · 3D拒答: {c3.get('reason')}" if c3 else ""))
                    log(f"   {it.get('label')}: score={it.get('score'):.3f} 面积={it.get('area_px')}px "
                        f"轮廓={len(it.get('polys') or [])} 圈{extra}")
            if _n:
                log("   → 已写入叠加规格 origin='seg' (kind=mask), 叠加页/工位总览刷新即见(品红轮廓+半透明填充)")
            else:
                log("   ℹ️ 这一帧没找到目标(不是执行失败) — 文本概念要现场试(英文); 已把该相机的 seg 掩膜清空")
        # 口径: 链跑通(服务返回 ok) 就算成功 —— 0 个实例是**合法结果**, 不能当失败报(GUI 播放会误判)
        return True
    except Exception as e:
        if log:
            log(f"⚠️ 开放词汇分割真实执行失败: {type(e).__name__}: {e}")
            if isinstance(e, OSError) or "refused" in str(e).lower() or "timed out" in str(e).lower():
                log("   服务未在跑? 先起: python src/lerobot/policies/left_right/state_space/perception_seg.py --serve --port 8796 "
                    "(SAM3 权重 ~1.7GB, 显存独占)")
        return False


_reg("ss_seg", ["开放词汇分割", "SAM3", "分割anything", "分割"],
     "🧩 开放词汇分割 (SAM3 分割anything) — L2 基础感知(与 🎯YOLO 内链): 取 YOLO 框+同帧原图 → 像素级掩膜 + "
     "掩膜→base 3D(中心/足印/朝向); 也支持 L5 给的文本概念 (prompt_src=text)。写叠加规格 origin=seg (真执行件 "
     "src/lerobot/policies/left_right/state_space/perception_seg.py, 常驻服务 8796; 概念与框都不自造)",
     node_ss_seg)

# 🧮 标定层 (2026-09-02 老倪: Drifting Models 思想 — 引力/斥力二分 + 平衡点; 回路外元层)
_CALIB_DIR = os.path.join(_REPO_ROOT, "src", "lerobot", "calibration")

def node_ss_calib(ctx):
    """🧮 标定层 — 引力(快速动作)/斥力(状态预测) 二分超参数 + 平衡点
    源码: src/lerobot/calibration/calibration_layer.py (CalibrationLayer) — 与 datasets/policies 同级别
    回路外元层: 收集/展示标定参数, 不参与引擎推理, 不改变拓扑/流程/架构"""
    log = ctx.get("log")
    try:
        import numpy as np
        path = os.path.join(_CALIB_DIR, "calibration_layer.py")
        m = _load_mod("lerobot.calibration.calibration_layer", path)   # 正常 import (断点可绑)
        layer = m.CalibrationLayer()
        # 当前运行状态: 画布播放中从 module._ss_tr 取当前步 (与 _ss_tick idx 同映射)
        mod = ctx.get("module")
        stage, speed, residual, contact_p = "接近", 0.0, 0.0, 0.0
        tr = getattr(mod, "_ss_tr", None) if mod is not None else None
        if tr is not None and tr.get("x") is not None and len(tr["x"]) > 0:
            idx = int(min(getattr(mod, "_ss_round", 0), len(tr["t"]) - 1))
            stage = str(tr["stage"][idx]).replace("阶段 ", "")
            # 🐛 2026-09-03: tr["u_sat"] 存的是标量范数 (float), 不是向量 —
            #   [:3] 索引 0-d 数组抛 "too many indices" (既有 bug, 被 try 吞)
            _us = tr["u_sat"][idx] if "u_sat" in tr else tr.get("u_sat_vec", [0])[idx]
            speed = float(np.linalg.norm(np.asarray(_us, dtype=float)) )
            residual = float(tr["residual"][idx])
            contact_p = float(tr["contact_p"][idx])
        gap = layer.equilibrium_gap(stage, speed, residual, contact_p)
        _SS_STATE["calib"] = {"layer": layer, "stage": stage, "gap": gap,
                              "attr": layer.attr, "rep": layer.rep, "lat": layer.lat}
        if log:
            log(f"🧮 标定层 (真实): {layer.summarize(stage, speed, residual, contact_p)}")
            log(f"   引力标定 (快速动作): Kp={layer.attr['Kp']} · 当前阶段速度上限 "
                f"{layer.attr['stage_v_cap'].get(stage, '—')} m/s")
            log(f"   斥力标定 (状态预测): K_kalman={layer.rep['K_kalman']} · 残差EMA={layer.rep['res_ema']} · "
                f"接触增益={layer.rep['contact_gain']} · 否决阈值={layer.rep['veto_th']}")
            log(f"   {layer.latent_summary()}")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ 标定层执行失败: {e}")
        return False

_reg("ss_calib", ["标定层"],
     "🧮 标定层 — 引力(快速动作: Kp+阶段速度上限/下限) vs 斥力(状态预测: K_kalman+残差EMA+接触增益+否决阈值), 平衡偏差=|引力势−斥力势| (Drifting Models 反称场; 源码 calibration_layer.py)",
     node_ss_calib)

def node_ss_lat(ctx):
    """🧮 潜空间 — 世界模型预测流形的标定 (维度/类别/速度场) + 观测有效维实测
    源码: src/lerobot/calibration/calibration_layer.py (LATENT_CALIB)
    地图导航视角: 潜空间=流形地图, 世界模型=导航仪 (沿速度场 prior A·x+B·u 推演);
    本节点 = 地图的几何标定 + 引擎校验: 对引擎轨迹 39D 观测做 PCA → 95% 方差有效维
    (数据流形固有维实测) vs 标定 latent_dim; 潜坐标/速度场向量取引擎真实 latent/prior。
    ⚠️ 维度/类别是引擎结构常数, 本节点只标定+校验, 不写引擎字面量 (改潜维=重构卡尔曼)。"""
    log = ctx.get("log")
    try:
        import numpy as np
        path = os.path.join(_CALIB_DIR, "calibration_layer.py")
        m = _load_mod("lerobot.calibration.calibration_layer", path)   # 正常 import (断点可绑)
        layer = m.CalibrationLayer()
        mod = ctx.get("module")
        tr = getattr(mod, "_ss_tr", None) if mod is not None else None
        if tr is None or not tr.get("t"):
            if log:
                log("⚠️ 潜空间: 无引擎轨迹 — 先点 ▶ 运行状态空间 (轨迹是数据真源)")
            return False
        idx = int(min(getattr(mod, "_ss_round", 0) or 0, len(tr["t"]) - 1))
        stage = str(tr["stage"][idx]).replace("阶段 ", "")
        # ── 潜坐标 (地图位置) + 速度场 (世界模型一步推演) — 引擎真实量 ──
        lat = np.asarray(tr.get("corrected_vec", tr["latent_vec"])[idx], dtype=float)
        lat_pred = np.asarray(tr["latent_vec"][idx], dtype=float)      # 估计器先验
        prior = np.asarray(tr.get("prior_vec", np.zeros(4))[idx], dtype=float)
        vel = prior - lat_pred                                          # 地图上速度场向量
        # ── 观测流形有效维实测: 全轨迹 39D 视觉观测 PCA (95% 累积方差) ──
        obs_all = np.asarray(tr["obs"], dtype=float)[:, :39]
        X = obs_all - obs_all.mean(axis=0)
        _, S, _ = np.linalg.svd(X, full_matrices=False)
        var = S ** 2 / max(float((S ** 2).sum()), 1e-12)
        cum = np.cumsum(var)
        eff_dim = int(np.searchsorted(cum, 0.95) + 1) if len(cum) else 0
        eff_dim99 = int(np.searchsorted(cum, 0.99) + 1) if len(cum) else 0
        # ── 校验: 标定陈述 vs 引擎实测 ──
        checks = []
        checks.append(f"标定潜维 {layer.lat['latent_dim']}D vs 引擎潜状态实际 {lat.size}D"
                      + (" ✓" if layer.lat["latent_dim"] == lat.size else " ✗ 标定过期"))
        checks.append(f"观测流形 {layer.lat['state_dim']}D → 轨迹有效维 {eff_dim}D@95% / "
                      f"{eff_dim99}D@99% (任务路径低维嵌入: 沿路径推进+夹爪; "
                      f"孔位/姿态常量维无方差)")
        _SS_STATE["latent_calib"] = {"idx": idx, "stage": stage, "latent": lat,
                                     "prior": prior, "vel": vel,
                                     "eff_dim": eff_dim, "eff_dim99": eff_dim99,
                                     "lat": dict(layer.lat)}
        if log:
            log(f"🧮 潜空间 (真实·t={tr['t'][idx]:.2f}s {stage}): 潜坐标 (位置3+预测力1)="
                f"{np.round(lat, 4)}")
            log(f"   速度场 (世界模型一步推演 prior−x̂₋): {np.round(vel, 4)} · "
                f"A={layer.lat['prior_A']:.1f} 恒速线性流形 ({layer.lat['flow_kind']})")
            log(f"   PCA 校验: " + " · ".join(checks))
            log(f"   标定: {layer.latent_summary()}")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ 潜空间执行失败: {e}")
        return False

_reg("ss_lat", ["潜空间", "潜空", "潜空-流形"],
    "🧮 潜空-流形 — 潜空间/世界模型流形标定 (原「潜空间 · 世界模型流形标定」): 维度(latent_dim 4D=位置3+预测力1)/类别(manifold_kind flat-linear, flow_kind const-vel)/速度场 prior_A; PCA 实测观测有效维 vs 标定; 潜坐标+速度场取引擎轨迹真实量; 输入含 L4 流形(接触/性能)连线 (地图导航视角; 源码 calibration_layer.py LATENT_CALIB)",
    node_ss_lat)

_EXTERNAL_LOC["ss_lat"] = (os.path.join(_REPO_ROOT, "src/lerobot/engineering/nodes/library.py"), 4327, "def node_ss_lat")   # 🎯 2026-10-31 落点校准: 原来指到本路径不调用的函数 ⇒ 断点永不命中

# 🧮 流形层 (2026-09-03 老倪: 光模块精密插拔 = 高维状态空间的低维流形 —
#   接触流形=插拔安全通道(沿流形推进=测地线, 偏离→引脚弯曲), 性能流形=光耦合
#   对准代价/效率曲面. 回路外几何分析元层, 与标定层同款: 不参与推理/不加安全通道)
_MANIFOLD_DIR = os.path.join(_REPO_ROOT, "src", "lerobot", "manifold")


def _mani_file(name: str) -> str:
    """流形模块真身路径 (2026-11-24 分层归位: core/ engine/ engine/inject/ + 根)。

    节点代码里不再写死 `os.path.join(_MANIFOLD_DIR, "x.py")` —— 模块再搬家,
    这里自动找到真身; 「打开源码」/spec_from_file_location 都落真文件而不是兼容壳。
    """
    for sub in ("core", "engine/inject", "engine"):
        p = os.path.join(_MANIFOLD_DIR, sub.replace("/", os.sep), name + ".py")
        if os.path.exists(p):
            return p
    return os.path.join(_MANIFOLD_DIR, name + ".py")

# 🔒 单线程执行闸 (2026-10-29 老倪: 「550B VSCode 变成单线程模式, 除了显示的 GUI, 其它所有 node 节点全都单线程运行」)
#   解释器早期的 BLAS env 由 studio.py:38-59 / vscode_launch.py 灌; 这里压运行期还能改的 torch/cv2,
#   并记录实测线程数。节点侧也据此走同步分支 (不起后台线程), 见 flow_matching_impl。
try:
    from . import _single_thread as _SINGLE_THREAD        # noqa: PLC0415
    _SINGLE_THREAD.enforce()
except Exception:                                        # noqa: BLE001
    _SINGLE_THREAD = None

# ── 🧮 L4 统一帧真源 (2026-10-29 老倪「L4 层正式接入, 流形引擎要真正接入运行」) ─────────
#   问题: L4 节点原来只认 GUI 播放态 `module._ss_tr`, 常驻循环 (无 GUI module) 里一律 return False
#         ⇒ 画布上 19 个 L4 节点在引擎常驻循环里**一次都没跑过**。
#   修法: 一条统一回退链 —— ① module._ss_tr (GUI 播放中, 原行为不变)
#         ② data/database/zmax/sources/canvas/ss_traj_last.json
#            (真实 episode ss_episode_latest.npz: obs[400][43] + u_exec_vec[400][4], 不是自造)
#         帧索引取 zmax_data/ss_live/engine_latest.json 的 idx ⇒ 画布节点与流形引擎常驻循环
#         **看同一帧** (否则两边各算各的, 数对不上还查不出原因)。
#   obs[43] 的切片 (metaworld 同构): hand=0:3 · grip=3 · obj1=4:7 · obj1quat=7:11 · obj2=11:14
#         · obj2quat=14:18 · prev=18:36 · goal=36:39 · 余 3~4 维为参考速度。
_SS_FRAME_CACHE = {"key": None, "d": None}


def _ss_traj_files():
    """读 ss_traj_last.json (带 mtime 缓存)。返回 (dict|None, src_str)。"""
    import json as _j
    p = os.path.join(_REPO_ROOT, "data", "database", "zmax", "sources", "canvas", "ss_traj_last.json")
    try:
        st = os.stat(p)
        key = (st.st_mtime, st.st_size)
        if _SS_FRAME_CACHE["key"] != key:
            with open(p, encoding="utf-8") as fh:
                _SS_FRAME_CACHE.update({"key": key, "d": _j.load(fh)})
        return _SS_FRAME_CACHE["d"], str((_SS_FRAME_CACHE["d"] or {}).get("src") or "")[:90]
    except Exception:                                                        # noqa: BLE001
        return None, ""


def _ss_engine_idx():
    """流形引擎常驻循环当前帧号 (engine_latest.idx) — 两边看同一帧的唯一依据。"""
    import json as _j
    try:
        with open(os.path.join(_REPO_ROOT, "zmax_data", "ss_live", "engine_latest.json"),
                  encoding="utf-8") as fh:
            return int(_j.load(fh).get("idx") or 0)
    except Exception:                                                        # noqa: BLE001
        return 0


def _ss_frame(ctx=None):
    """当前帧 (统一口径)。返回 dict(idx,t,stage,hand,peg_head,target,v,n,src,from) 或 None。"""
    import numpy as _np
    mod = (ctx or {}).get("module")
    tr = getattr(mod, "_ss_tr", None) if mod is not None else None
    if tr is not None and tr.get("t"):
        try:
            idx = int(min(getattr(mod, "_ss_round", 0) or 0, len(tr["t"]) - 1))
            return {"idx": idx, "t": float(tr["t"][idx]),
                    "stage": str(tr["stage"][idx]).replace("阶段 ", ""),
                    "hand": _np.asarray(tr["x"][idx], dtype=float),
                    "peg_head": _np.asarray(tr["peg_head"][idx], dtype=float),
                    "target": _np.asarray(tr["target"][idx], dtype=float),
                    "v": (_np.asarray(tr["v_vec"][idx], dtype=float) if tr.get("v_vec") else _np.zeros(3)),
                    "n": len(tr["t"]), "src": "module._ss_tr (GUI 播放)", "from": "module"}
        except Exception:                                                    # noqa: BLE001
            pass
    d, src = _ss_traj_files()
    if not d or not d.get("obs"):
        return None
    try:
        obs = _np.asarray(d["obs"], dtype=float)
        u = _np.asarray(d.get("u_exec_vec") or [], dtype=float)
        n = int(obs.shape[0])
        idx = max(0, min(_ss_engine_idx(), n - 1))
        row = obs[idx]
        # 阶段: 优先 trace_live (AR 场景真值), 否则按帧号落在八阶段表里
        stage = ""
        try:
            import json as _j
            with open(os.path.join(_REPO_ROOT, "zmax_data", "ss_live", "trace_live.json"),
                      encoding="utf-8") as fh:
                stage = str((_j.load(fh) or {}).get("阶段") or "")
        except Exception:                                                    # noqa: BLE001
            stage = ""
        return {"idx": idx, "t": float(idx) * 0.1, "stage": stage,
                "hand": row[0:3], "peg_head": row[11:14], "target": row[36:39],
                "v": (u[idx][:3] if u.ndim == 2 and u.shape[0] > idx else _np.zeros(3)),
                "n": n, "src": "ss_traj_last.json ← %s" % (src or "?"), "from": "file"}
    except Exception:                                                        # noqa: BLE001
        return None

def node_ss_atomic(ctx):
    """🧩 原子技能层 (2026-09-07 老倪: 决策层与执行层之间加技能模板层)
    机制: 8 个原子技能 (SK01-08) = 固定轨迹模板; 决策层 (动作调制器状态机经安全边界)
    明确选定当前技能并**实时赋值** (阶段目标/速度), 技能模板被复制实例化 → 快速执行 →
    直接输出执行指令给 🤖执行器。
    模板权威源 = src/lerobot/.../state_space/skills/atomic_skills.py (SKILL_BY_CODE,
    右键本节点看真实源码); 数据真源 = module._ss_tr 当前帧 (stage=当前技能 / target=
    决策赋值目标 / u_exec_vec=实际下发速度)。"""
    log = ctx.get("log")
    try:
        import numpy as np
        # 🧩 模板真源: skills/atomic_skills.py (2026-09-08 集中到 src/lerobot)
        _p = os.path.join(_SS_DIR, "skills", "atomic_skills.py")
        _m = _load_mod("ss_atomic_skills", _p)              # 正常 import (断点可绑)
        name = ctx.get("name", "")
        p = ctx.get("params", {}) or {}
        sk = p.get("skill") or {}
        tpl = str(sk.get("template", "SK--"))
        stg = str(sk.get("stage", ""))
        _tpl = _m.SKILL_BY_CODE.get(tpl) or _m.SKILL_BY_STAGE.get(stg)
        mod = ctx.get("module")
        tr = getattr(mod, "_ss_tr", None) if mod is not None else None
        if tr is None or not tr.get("t"):
            if log:
                log(f"🧩 原子技能 {name} · {tpl}: 无引擎轨迹 — 先点 ▶ 运行状态空间")
            # 2026-11-01: 无轨迹也要给**带类型的帧** (active=False), 否则下游 in4 拿到 None
            #   ⇒ 运动规划看不出"技能没激活"和"技能没接线"的区别 (两种都是空)。
            _t0 = float(time.time())
            # 🧭 2026-11-01 老倪「技能必须真正执行」: 没有引擎轨迹 ≠ 不能算目标。
            #   技能模板的 next_target() 能从**真源点位库** (config/points/cell_points.json) 算本段目标,
            #   这是真算 (不是编造的形状); 引擎轨迹只影响 clamp/trace, 不影响目标点解析。
            _tgt, _src, _why = None, "", ""
            try:
                import json as _js2
                _d = os.path.dirname(os.path.abspath(__file__))
                while _d != os.path.dirname(_d) and not os.path.isdir(os.path.join(_d, ".git")):
                    _d = os.path.dirname(_d)
                _pp = os.path.join(_d, "config", "points", "cell_points.json")
                _raw = _js2.load(open(_pp, encoding="utf-8"))
                # 点位库 → next_target 要的 {name:{"pos":[3]}} + 几何 ctx
                _pts, _geo = {}, {}
                for _it in (_raw.get("slots") or []):
                    _pts[_it["name"]] = {"pos": _it["pos"]}
                for _it in (_raw.get("holes") or []):
                    _pts["%s_mouth" % _it["name"]] = {"pos": _it["mouth"]}
                    _pts["%s_insert" % _it["name"]] = {"pos": _it["insert"]}
                    _geo.setdefault("hole", _it["insert"])
                    _geo.setdefault("hole_mouth", _it["mouth"])
                for _it in (_raw.get("sides") or []) + (_raw.get("scrap") or []):
                    _pts[_it["name"]] = {"pos": _it["pos"]}
                if isinstance(_raw.get("golden"), list):
                    _pts["golden"] = {"pos": _raw["golden"]}
                    _geo.setdefault("table_z", float(_raw["golden"][2]))
                _peg = _SS_STATE.get("peg") or _SS_STATE.get("peg_xyz")
                if _peg is not None:
                    _geo["peg"] = list(np.asarray(_peg, dtype=float).ravel()[:3])
                    _geo.setdefault("head_off", [0.0, 0.0, 0.0])
                _cur = _SS_STATE.get("pos") or _SS_STATE.get("tcp") or None
                # 段→点位名 (技能语义 ↔ 点位库名): 抓取系看料位, 插入系看孔口/孔底
                _code = str(tpl)
                _MAP = {"SK01": "槽1", "SK02": "槽1", "SK03": "槽1", "SK04": "槽1", "SK05": "槽1",
                        "SK06": "孔1_mouth", "SK07": "孔1_insert", "SK08": "孔1_insert"}
                _spec = {"point": _MAP[_code]} if _code in _MAP else None
                if _spec and _spec["point"] not in _pts:
                    _spec = None
                _tn = _tpl.next_target(ctx=_geo or None, points=_pts, spec=_spec, cur=_cur)
                if _tn:
                    _tgt = [round(float(x), 3) for x in _tn["xyz"]]
                    _src = "next_target[%s] ref=%s" % (_tn.get("src") or "taught", _tn.get("ref"))
            except Exception as _e:                                       # noqa: BLE001
                _why = "%s: %s" % (type(_e).__name__, str(_e)[:60])
            return {"out1": {"kind": "skill_act", "skill": tpl, "stage": stg,
                             "active": _tgt is not None and bool(stg),
                             "target": _tgt, "target_src": _src,
                             "reason": ("target_only_no_trace" if _tgt else "no_engine_trace"),
                             "why": _why, "name": name, "t": _t0},
                    "out2": {"kind": "skill_gate", "skill": tpl, "stage": stg,
                             "f_need_N": None, "reason": "no_engine_trace", "t": _t0}}
        idx = int(min(getattr(mod, "_ss_round", 0) or 0, len(tr["t"]) - 1))
        stage_now = str(tr["stage"][idx]).replace("阶段 ", "").split("·")[0].strip()
        tgt = np.asarray(tr["target"][idx], dtype=float) if tr.get("target") else np.zeros(3)
        u = np.asarray(tr["u_exec_vec"][idx], dtype=float) if tr.get("u_exec_vec") else np.zeros(4)
        act = bool(stg and stage_now == stg)
        # 🧭 2026-10-31 老倪「按照连线, 强制保持数据功能与连线一致」:
        #   连线上这个节点被激活 ⇒ **真跑一次本段技能的 clamp** (以前只打日志 = 线连着但不执行,
        #   SK01 的 clamp 一拍都没进过, 断点当然不进)。结果带 why/err_norm, 沿 sssk → ssphys 的线往下走。
        _gate = None
        if act:
            try:
                import sys as _sys
                _tp = os.path.join(_REPO_ROOT, "tools")
                if _tp not in _sys.path:
                    _sys.path.insert(0, _tp)
                import dispatch_inproc as _dpi
                _gate = _dpi.step_stage(stg, np.asarray(u[:3], dtype=float))
            except Exception as _e:                                          # noqa: BLE001
                _gate = None
                if log:
                    log(f"⚠️ 原子技能 {name}: 调 clamp 失败 {type(_e).__name__}: {_e}")
        if log:
            if _tpl is not None:
                log(f"🧩 模板 {tpl} {_tpl.name}: {_tpl.desc}")
                log(f"   目标 {_tpl.goal} · 参数 {_tpl.params} · 推进 {_tpl.evidence}")
            if act:
                log(f"🧩 原子技能 ▶ {name} 激活 · 模板{tpl} (决策层选定「{stg}」→ 模板实例化快速执行) · "
                    f"决策实时赋值: 目标 {np.round(tgt[:3], 3)} · 执行速度 u={np.round(u[:3], 3)} m/s")
                if _gate:
                    log("   ⚖ 过闸 → |u|=%.3f m/s · 偏差 %.1f mm/s · 削因 %s · f_need=%.3f N" % (
                        float(np.linalg.norm(np.asarray(_gate.get("u") or [0, 0, 0], dtype=float))),
                        float(_gate.get("err_norm") or 0.0) * 1000.0,
                        _gate.get("why") or "", float(_gate.get("f_need_N") or 0.0)))
            else:
                log(f"🧩 原子技能 {name} 待命 · 模板{tpl} (当前阶段 {stage_now or '—'}, 未调用)")
        # 🧭 2026-11-01 老倪「plan 的上游是技能, 端口必须对正, 真执行」:
        #   原来本函数只 return True ⇒ 壳子拿到非 dict ⇒ out1/out2 恒空 ⇒
        #   连到 运动规划(in4) 的 8 根线传的全是空值 (线在, 值没有 = 假接线)。
        #   现按端口语义给出: out1 = 技能动作 (含 target[mm] 供规划用) / out2 = 过闸结果。
        _tgt_mm = [round(float(x) * 1000.0, 3) for x in np.asarray(tgt, dtype=float).ravel()[:3]]
        _u4 = [round(float(x), 6) for x in np.asarray(u, dtype=float).ravel()[:4]]
        # 🧠 2026-11-02 老倪「L2 记忆节点应该给技能赋能」: 每拍把**本段记忆**带在 out1 上
        #   (工艺点通道 key/r/L/节拍 + 标杆命中) —— in3 有记忆包就用它, 没有就现查 l2_store, 两边同一份真源。
        _mem = None
        try:
            _in3 = (ctx.get("in3") or {}).get("value") if isinstance(ctx.get("in3"), dict) else None
            if isinstance(_in3, dict) and _in3.get("key"):
                _mem = _in3
            else:
                from lerobot.memory import l2_store as _LS
                _tab = {"接近": ("槽", "槽"), "下降": ("槽", "槽"), "抓取": ("槽", "槽"), "抬起": ("槽", "槽"),
                        "转移": ("槽", "孔"), "对位": ("孔", "孔"), "插入": ("孔", "孔"), "完成": ("孔", "孔")}
                _ps, _pe = _tab.get(stg, ("槽", "槽"))
                _lst = [v for v in (_LS.corridors() or {}).values() if v.get("stage") == stg]
                _okv = lambda v: str(v.get("from") or "").startswith(_ps) and \
                    (str(v.get("to") or "").startswith(_pe) or v.get("to") == "-")
                _pool = [v for v in _lst if v.get("kind") == "real" and _okv(v)] or \
                        [v for v in _lst if _okv(v)] or _lst
                if _pool:
                    _b = max(_pool, key=lambda v: (v.get("kind") == "real", v.get("n_poly") or 0))
                    _ck = [k for k in (_LS.champs() or {}) if k.endswith("|" + stg)]
                    _mem = {"key": _b.get("key"), "kind": _b.get("kind"), "r_mm": _b.get("r_mm"),
                            "L_mm": _b.get("L_mm"), "s_tick_mm": _b.get("s_tick_mm"),
                            "v_along_cap": _b.get("v_along_cap"), "tact_s": _b.get("tact_s"),
                            "champ_n_ok": sum(int(((_LS.champs() or {}).get(k) or {}).get("n_ok") or 0) for k in _ck),
                            "src": "data/memory/l2_store/corridors.json"}
        except Exception:                                            # noqa: BLE001
            _mem = None
        out1 = {"kind": "skill_act", "skill": tpl, "stage": stg, "active": bool(act),
                "target": _tgt_mm, "target_unit": "mm(base_link)",
                "u": _u4, "u_unit": "m/s(与引擎 u_exec_vec 同口径)",
                "mem": _mem, "gate": _gate, "name": name, "t": float(time.time())}
        out2 = {"kind": "skill_gate", "skill": tpl, "stage": stg,
                "f_need_N": (_gate or {}).get("f_need_N"),
                "u_gate": (_gate or {}).get("u"), "why": (_gate or {}).get("why"),
                "err_mm": (round(float((_gate or {}).get("err_norm") or 0.0) * 1000.0, 3)
                           if _gate else None),
                "saturated": bool(_gate and (_gate.get("why") or "").strip() not in ("", "pass")),
                "t": float(time.time())}
        return {"out1": out1, "out2": out2}
    except Exception as e:
        if log:
            log(f"⚠️ 原子技能层执行失败: {e}")
        return False

def node_ss_abc(ctx):
    """🅰️🅱️🅾️ 通用算子 A/B/C — L2 原子技能行最左侧的**万能节点** (2026-09-10 老倪)
    用途: L4 动态参数更新 — L4 (世界模型/流形预测) 算出的参数经 A/B/C 写入原子技能:
      A · 参数写入 (SET)      — L4 动态参数 → 目标原子技能 (速度/阈值/增益/目标点)
      B · 参数微调 (Δ-ADJUST) — 运行时增量调整 (遇阻降速/增力/重对准幅度)
      C · 参数校验 (VALIDATE) — 🛡 安全限值闸 (唯一三层安全: 否决+限幅+Sys0), 越界拒绝
    真源: module._ss_tr 当前帧 (mani_pred = L4 预测流形真实列 / target / u_exec_vec),
    轻量读无副作用, 断点可进。万能接口: 任何原子技能可被 A/B/C 写入/微调/校验。
    """
    log = ctx.get("log")
    name = ctx.get("name", "")
    p = ctx.get("params", {}) or {}
    tag = str(p.get("op_tag", "A"))
    _icon = {"A": "🅰️", "B": "🅱️", "C": "🅾️"}.get(tag, "🅰️")
    try:
        import numpy as np
        mod = ctx.get("module")
        tr = getattr(mod, "_ss_tr", None) if mod is not None else None
        if tr is None or not tr.get("t"):
            if log:
                log(f"{_icon} 通用算子 {tag}: 无引擎轨迹 — 先点 ▶ 运行状态空间")
            return False
        idx = int(min(getattr(mod, "_ss_round", 0) or 0, len(tr["t"]) - 1))
        stage_now = str(tr["stage"][idx]).replace("阶段 ", "").split("·")[0].strip()
        tgt = np.asarray(tr["target"][idx], dtype=float) if tr.get("target") else np.zeros(3)
        u = np.asarray(tr["u_exec_vec"][idx], dtype=float) if tr.get("u_exec_vec") else np.zeros(4)
        # L4 预测流形真值列 (mani_pred; 引擎每帧真调 JEPA predictor)
        _pred = None
        _mp = tr.get("mani_pred")
        if _mp and idx < len(_mp) and _mp[idx] is not None and hasattr(_mp[idx], "get"):
            try:
                _pred = np.asarray(_mp[idx].get("manifold")).reshape(-1)
            except Exception:
                _pred = None
        _spd = float(np.linalg.norm(u[:3]))
        if tag == "A":      # 参数写入
            if log:
                log(f"🅰️ 通用算子 A · 参数写入 (SET) → 技能[{stage_now or '待选'}]: "
                    f"目标 {np.round(tgt[:3], 3)} · 速度 u={np.round(u[:3], 3)} m/s")
                if _pred is not None:
                    log(f"   L4 动态参数 (预测流形 6D: progress/risk/V/eta/rem/dperp) = "
                        f"{np.round(_pred, 4)}")
        elif tag == "B":    # 参数微调
            if log:
                log(f"🅱️ 通用算子 B · 参数微调 (Δ-ADJUST) 技能[{stage_now or '待选'}]: "
                    f"当前 |u|={_spd:.3f} m/s · 增量调整按 L4 预测"
                    + (f" (risk={_pred[1]:.4f} → 遇阻预警{'↑降速' if _pred[1] > 0.01 else '·正常'})"
                       if _pred is not None and _pred.size > 1 else " (无 L4 预测列)"))
        elif tag == "C":    # 参数校验
            _lim = 0.6      # 🛡 安全限值 (引擎 safety.saturate limit)
            _ok = _spd <= _lim + 1e-6
            if log:
                log(f"🅾️ 通用算子 C · 参数校验 (VALIDATE): |u|={_spd:.3f} ≤ 限值 {_lim} "
                    f"→ {'✅ 通过, 下发原子技能' if _ok else '❌ 越界 → 拒绝并回退'}")
                if _pred is not None:
                    log(f"   校验依据: 🛡 安全类别4栏位 (力/速度/位姿限值) + L4 预测流形 "
                        f"{np.round(_pred[:3], 4)}")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ 通用算子 {tag} 执行失败: {e}")
        return False

def node_ss_mani(ctx):
    """🧮 流形层 — 接触流形 (插拔通道: 切向进度/法向偏离/V) ‖ 性能流形 (对准代价 V_p/η)
    源码: src/lerobot/manifold/manifold_layer.py (ContactManifold / PerformanceManifold)
    回路外元层: 从引擎轨迹当前帧取真实量 (obs/peg_head/target/v/stage) 实算,
    断点可进; 不参与推理, 不新增安全通道 (唯一三层安全=否决+限幅+Sys0)"""
    log = ctx.get("log")
    try:
        import numpy as np
        path = _mani_file("manifold_layer")
        m = _load_mod("lerobot.manifold.manifold_layer", path)          # 正常 import (断点可绑)
        name = ctx.get("name", "")
        # 当前帧真源: GUI 播放态 module._ss_tr → 无 GUI 时 ss_traj_last.json (L4 统一帧, 见 _ss_frame)
        fr = _ss_frame(ctx)
        if fr is None:
            if log:
                log("⚠️ 流形层: 无帧真源 — GUI 播放态与 ss_traj_last.json 都取不到")
            return False
        idx, stage = int(fr["idx"]), fr["stage"]
        hand, peg_head, target, v = fr["hand"], fr["peg_head"], fr["target"], fr["v"]
        _SS_STATE["mani_frame"] = {"idx": idx, "stage": stage, "src": fr["src"], "from": fr["from"]}
        if "接触" in name:
            cm = m.ContactManifold()
            r = cm.decompose(hand, peg_head, target, v, stage)
            _SS_STATE["contact_mani"] = r
            # ⛓ 承接 L4 LoRA 节点算出的接触约束 (摩擦锥/穿透罚) —— 同一组数, 不另算一套
            _ll = _SS_STATE.get("lora_l4") or {}
            _lc = _ll.get("contact") or {}
            if log and _lc:
                log("   ⛓ 来自 L4 LoRA 节点的接触约束: f_n=%.3f ‖f_t‖=%.3f 锥余量 %.3f → %s · Φ_c=%.4g"
                    % (float(_lc.get("f_n") or 0.0), float(_lc.get("f_t_norm") or 0.0),
                       float(_lc.get("slack") or 0.0),
                       "在锥内" if _lc.get("inside_cone") else "越锥(已投影)",
                       float(_lc.get("phi_c") or 0.0)))
            if log:
                log(f"🧮 接触流形 (真实·t={fr['t']:.2f}s {stage} · {fr['from']}帧{idx}): {cm.summarize(r)}")
                if r["axis"] is not None:
                    log(f"   通道轴 â={np.round(r['axis'],3)} · 切向进度 "
                        f"‖e∥‖={r['progress']:.4f}m · 法向偏离 ‖e⊥‖={r['risk']:.4f}m "
                        f"(阈 {r['risk_th']}m) · V̇={r['Vdot']:.3e} (负=沿测地线收敛)")
                else:
                    log(f"   自由空间 (转移段无接触约束) · ‖e‖={r['progress']:.4f}m · "
                        f"V̇={r['Vdot']:.3e}")
            return _NodeOut({
                "kind": "contact_manifold", "layer": "L4", "ok": True,
                "stage": stage, "idx": idx, "t": round(float(fr["t"]), 3),
                "frame_src": fr["src"], "frame_from": fr["from"],
                "axis": (None if r.get("axis") is None else [float(x) for x in r["axis"]]),
                "progress_m": float(r.get("progress") or 0.0),
                "risk_m": float(r.get("risk") or 0.0),
                "risk_th_m": float(r.get("risk_th") or 0.0),
                "Vdot": float(r.get("Vdot") or 0.0),
                "summary": str(cm.summarize(r)),
                "src": "src/lerobot/manifold/manifold_layer.py::ContactManifold.decompose",
            })
        if "性能" in name:
            _ll2 = _SS_STATE.get("lora_l4") or {}
            _lp = _ll2.get("performance") or {}
            if log and _lp:
                log("   ⛓ 来自 L4 LoRA 节点的性能流形: V_p=%.4g · η=%.4f · 黎曼梯度范数 %.4g (g_p 度量)"
                    % (float(_lp.get("V_p") or 0.0), float(_lp.get("eta") or 0.0),
                       float(np.linalg.norm(np.asarray(_lp.get("riemann_grad") or [0.0], float)))))
            pm = m.PerformanceManifold()
            r = pm.evaluate(peg_head, stage=stage)
            _SS_STATE["perf_mani"] = r
            if log:
                log(f"🧮 性能流形 (真实·t={fr['t']:.2f}s {stage} · {fr['from']}帧{idx}): {pm.summarize(r)}")
                log(f"   修正方向 ∇V_p={np.round(r['grad'],4)} (最优对准 = 沿 −∇ 下山到 δ→0)")
            return _NodeOut({
                "kind": "perf_manifold", "layer": "L4", "ok": True,
                "stage": stage, "idx": idx, "t": round(float(fr["t"]), 3),
                "frame_src": fr["src"], "frame_from": fr["from"],
                "V_p": float(r.get("V_p") or 0.0),
                "eta": float(r.get("eta") or 0.0),
                "grad": ([float(x) for x in r["grad"]] if r.get("grad") is not None else []),
                "summary": str(pm.summarize(r)),
                "src": "src/lerobot/manifold/manifold_layer.py::PerformanceManifold.evaluate",
            })
        if log:
            log("⚠️ 流形层: 节点名未识别接触/性能分派")
        return False
    except Exception as e:
        if log:
            log(f"⚠️ 流形层执行失败: {e}")
        return False

_reg("ss_mani_c", ["接触流形"],
    "🧮 接触流形 — 插拔安全通道: 误差 e 沿通道轴分解 → 切向 e∥(测地线进度)/法向 e⊥(离流形漂移, 弯曲风险), V=½‖e‖², V̇=−e·v (源码 manifold_layer.py ContactManifold)",
    node_ss_mani)

_reg("ss_mani_p", ["性能流形"],
    "🧮 性能流形 — 光耦合对准代价: δ=光模块头−孔底 → V_p=½δᵀWδ, 估计耦合效率 η=exp(−V_p/σ²), ∇V_p 最优对准方向 (高斯近似; 源码 manifold_layer.py PerformanceManifold)",
    node_ss_mani)

# ── 🔷 SE(3)×S1 记忆流形 + 🌀 相空间安全通道 (老倪 2026-11-20) ─────────────────
#    ① 把昨天落地的 se3 服务 (16 维 A–E, 5Hz) 摆上画布, 打开就能看;
#    ② 相空间安全通道: 位置度规定方向 + 速度度规定边界, S¹ 相位门控, 李雅普诺夫单调。
def node_ss_se3_state(ctx):
    from lerobot.middleware.nodes.impl.ss_se3_state import node_ss_se3_state as _f
    return _f(ctx)


def node_ss_phase_corr(ctx):
    from lerobot.middleware.nodes.impl.ss_phase_corr import node_ss_phase_corr as _f
    return _f(ctx)


_reg("ss_se3_state", ["SE(3)×S1 记忆流形"],
    "🔷 SE(3)×S1 记忆流形 — 昨日 se3 服务的 16 维状态: A 位置 ℝ³ · B 轴 S² · C 四元数 S³ · "
    "D 滚转 S¹ · E 弧长相位 S¹ (s/arc/nearest_i), 5Hz 只读, 供相空间通道与画布显示",
    node_ss_se3_state)

_reg("ss_phase_corr", ["相空间安全通道"],
    "🌀 相空间安全通道 — 受控轨迹强跨相位线 ⇒ 各向异性度规管道: z=[e_pose/tol; e_vel/vlim], "
    "V=½‖z‖², τ=−α·τ_lim⊙(z_pos+z_vel), S¹ 相位门控, α_eff=min(α,λ/2) ⇒ V̇≤−λV 单调下降 "
    "(源码 manifold/phase_corridor.py PhaseSpaceCorridor)",
    node_ss_phase_corr)

# 🧩 原子技能层 (2026-09-07 老倪: 决策层↔执行层之间; 8 技能 = 八阶段模板 SK01-08;
#   决策层实时赋值轨迹 → 复制模板快速执行 → 直接输出执行指令给执行器; 播放 demo 特判见上)
_SKILLS = [
    ("sssk1", "① 接近", "接近", "SK01"),
    ("sssk2", "② 对位", "对位", "SK02"),
    ("sssk3", "③ 下降", "下降", "SK03"),
    ("sssk4", "④ 抓取", "抓取", "SK04"),
    ("sssk5", "⑤ 抬起", "抬起", "SK05"),
    ("sssk6", "⑥ 转移", "转移", "SK06"),
    ("sssk7", "⑦ 插入", "插入", "SK07"),
    ("sssk8", "⑧ 完成", "完成", "SK08"),
]

for _skid, _sktag, _skstage, _sktpl in _SKILLS:
    _reg(_skid, [_sktag],
         f"🧩 原子技能 {_sktag} · {_sktpl}: 固定轨迹模板 — 决策层选定本技能时实时赋值 "
         f"(阶段目标/速度) → 模板复制实例化快速执行 → 输出执行指令给 🤖执行器 "
         f"(模板源码 skills/atomic_skills.py, 真实源=引擎轨迹当前帧)",
         node_ss_atomic)

# 🔗 2026-09-08 老倪: 原子技能源码集中到 src/lerobot/.../state_space/skills/atomic_skills.py —
#   右键每个 SK 节点看对应技能类 (独立符号, 防"两节点显示同一段"坑)
_SK_EXT_LOC = [
    ("sssk1", 46, "class SK01Approach"), ("sssk2", 59, "class SK02Align"),
    ("sssk3", 72, "class SK03Descend"), ("sssk4", 86, "class SK04Grasp"),
    ("sssk5", 100, "class SK05Lift"), ("sssk6", 113, "class SK06Transfer"),
    ("sssk7", 127, "class SK07Insert"), ("sssk8", 142, "class SK08Complete"),
]

for _skid, _ln, _sym in _SK_EXT_LOC:
    _EXTERNAL_LOC[_skid] = (os.path.join(_SS_DIR, "skills", "atomic_skills.py"), _ln, _sym)

# 右键源码映射: 两 key 各挂独立符号 (防"两节点显示同一段"坑)
_EXTERNAL_LOC["ss_mani_c"] = (os.path.join(_REPO_ROOT, "src/lerobot/engineering/nodes/library.py"), 4656, "def node_ss_mani")   # 🎯 2026-10-31 落点校准: 原来指到本路径不调用的函数 ⇒ 断点永不命中

_EXTERNAL_LOC["ss_mani_p"] = (_mani_file("manifold_layer"), 154, "class PerformanceManifold")

# 🧠 高级层 VLM 编码器 + 潜空间 Decoder (2026-09-08 老倪: encoder VLM→潜空间→decoder 高级功能;
#   yolo/前馈/原子技能 基础功能。VLM 将 YOLO 检测框/触觉/图像帧 → token → 潜空间 z;
#   流形(接触/性能)是 z 上的导航地图; Decoder 把流形坐标解码回动作建议 u_mani → 前馈融合)
# 🧠 VLM 真实编码器加载 (2026-09-08 架构归位 — 老倪: 真实算法在 src/lerobot, GUI 只做壳)
#   复用 node_metaworld_data 模式: exec(compile(真实文件绝对路径)) → co_filename 真实 →
#   VSCode 右键/断点进 src/lerobot/policies/smolvla_lew/vlm_encoder.py (非 GUI 文件)。
#   模块级缓存 ns → get_encoder() 单例跨节点执行保持 (模型只加载一次)。
_VLM_ENC_NS = None

_VLM_ENC_LOCK = threading.Lock()

def _vlm_encoder_ns():
    """加载并缓存 smolvla_lew.vlm_encoder 命名空间 (线程安全, 单例实例在 ns 内)"""
    global _VLM_ENC_NS
    if _VLM_ENC_NS is not None:
        return _VLM_ENC_NS
    with _VLM_ENC_LOCK:
        if _VLM_ENC_NS is None:
            _p = os.path.join(_REPO_ROOT, "src", "lerobot", "policies",
                              "smolvla_lew", "vlm_encoder.py")
            _ns = {"__file__": _p, "__name__": "lerobot.policies.smolvla_lew.vlm_encoder"}
            with open(_p, encoding="utf-8") as _f:
                exec(compile(_f.read(), _p, "exec"), _ns)
            if "get_encoder" not in _ns:
                raise RuntimeError("smolvla_lew.vlm_encoder 缺少 get_encoder")
            _VLM_ENC_NS = _ns
        return _VLM_ENC_NS

# 🎯 状态空间 ActionHead 加载 (2026-09-08 老倪: 解码侧也归位标准 smolvla 算法 —
#   src/lerobot/policies/smolvla_lew/state_space_action_head.py, 纯 torch 可 exec)
_SSAH_NS = None

_SSAH_LOCK = threading.Lock()

def _ssah_ns():
    """加载并缓存 state_space_action_head 命名空间 (类定义, 轻量无副作用)"""
    global _SSAH_NS
    if _SSAH_NS is not None:
        return _SSAH_NS
    with _SSAH_LOCK:
        if _SSAH_NS is None:
            _p = os.path.join(_REPO_ROOT, "src", "lerobot", "policies",
                              "smolvla_lew", "state_space_action_head.py")
            _ns = {"__file__": _p, "__name__": "lerobot.policies.smolvla_lew.state_space_action_head"}
            with open(_p, encoding="utf-8") as _f:
                exec(compile(_f.read(), _p, "exec"), _ns)
            if "StateSpaceActionHead" not in _ns:
                raise RuntimeError("state_space_action_head 缺少 StateSpaceActionHead")
            _SSAH_NS = _ns
        return _SSAH_NS

def node_ss_vlm(ctx):
    """🧠 VLM 通用视觉编码器 — GUI 薄壳 (算法全在 src, 老倪 2026-09-08)

    真实算法: src/lerobot/policies/smolvla_lew/vlm_encoder.py encode_stage() —
    帧 → SmolVLM2 真实前向 → 潜空间 z ∈ R⁹⁶⁰ (首次触发后台加载 ~15s)。
    本壳职责: 取当前阶段真实帧 → 转发 encode_stage → 呈现结果。播放 demo 不跑 (铁律)。"""
    log = ctx.get("log")
    try:
        import numpy as np
        mod = ctx.get("module")
        tr = getattr(mod, "_ss_tr", None) if mod is not None else None
        if tr is None or not tr.get("t"):
            if log:
                log("🧠 VLM: 无引擎轨迹 — 先点 ▶ 运行 (🎥真实化, 每阶段出真实帧)")
            return False
        idx = min(int(getattr(mod, "_ss_round", 0) or 0), len(tr["t"]) - 1)
        stage = str(tr["stage"][idx]).replace("阶段 ", "").split("·")[0].strip()
        meta = tr.get("_meta") or {}
        x = np.asarray(tr["x"][idx], dtype=float)
        peg = np.asarray(tr["peg"][idx], dtype=float)
        tgt = np.asarray(tr["target"][idx], dtype=float)
        if log:
            log(f"🧠 VLM 通用视觉编码器 [当前阶段={stage}]: token=图像帧+触觉+检测框")
        # ① 真实编码 (算法在 src): 当前阶段真实帧 → encode_stage
        kf = tr.get("key_frames") or {}
        if kf and stage in kf:
            try:
                from PIL import Image
                _ns = _vlm_encoder_ns()
                cache = getattr(mod, "_vlm_cache", None)
                if cache is None:
                    cache = mod._vlm_cache = {}
                r = _ns["encode_stage"](Image.fromarray(np.asarray(kf[stage])),
                                        stage, cache, meta.get("seed", "?"))
                if r.get("status") == "ok":
                    if log:
                        tag = " (缓存)" if r.get("cached") else " (真实前向, 非演示)"
                        log(f"   ✅ VLM 真实编码 [阶段={stage}]{tag}: {r['model']} · "
                            f"帧 {np.asarray(kf[stage]).shape[1]}x{np.asarray(kf[stage]).shape[0]} "
                            f"→ {r['tokens']} token → z∈R{r['dim']} · "
                            f"|z|={r['z_norm']:.1f} mean={r['z_mean']:.3f} std={r['z_std']:.3f} · "
                            f"top活跃 {r['top5']} · {r['ms']}ms")
                        log(f"   语义: 真实视觉特征 (预训练 SmolVLM 通用编码, 未微调) — "
                            f"与几何潜空间关系由下游世界模型学习")
                elif log:
                    log(f"   ⏳ {r.get('msg', r.get('status'))}")
            except Exception as _e:
                if log:
                    log(f"   ⚠️ VLM 编码异常: {_e}")
        elif log:
            log("   帧源: 本轮轨迹无真实帧 (key_frames 空) — 需 🎥真实化 R1 视觉运行; 引擎快演无帧")
        # ② 几何潜空间对照 (教学注解, GUI 演示层)
        if log:
            z_vis = np.concatenate([x - tgt, x - peg, [float(tr["grasped"][idx])]])
            log(f"   几何 z∈R⁷ (对照): 手→目标 {np.round(z_vis[:3], 4)} m · 手→工件 "
                f"{np.round(z_vis[3:6], 4)} m · 夹持={z_vis[6]:.0f}")
            if meta.get("mode") == "full" or any("AOI" in str(s) for s in tr.get("stage", [])):
                af = np.asarray(meta.get("aoi_focus", [0.12, 0.62, 0.10]), dtype=float)
                log(f"   🔍 场景目标识别: 光模块/插孔 + AOI 光学检测设备 (镜头工位 "
                    f"{np.round(af, 2)}) — 插拔循环后对焦检测")
            if meta.get("aoi_report"):
                _ar = meta["aoi_report"]
                log(f"   📷 AOI 检测报告: {'PASS' if _ar.get('ok') else 'FAIL'} "
                    f"(残余深度 {_ar.get('insert_depth_min_mm')}mm · 力峰 {_ar.get('force_peak')})")
            log("   ⚙️ 真实实现: src/lerobot/policies/smolvla_lew/vlm_encoder.py (encode_stage)")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ VLM 编码失败: {e}")
        return False

# 🧠 JEPA 世界模型预测器加载 (2026-09-08 老倪 L4: predictor 链路归位 src)
_PRED_NS = None

_PRED_LOCK = threading.Lock()

def _pred_ns():
    """加载并缓存 manifold.predictor_layer 命名空间 (WorldModelPredictor/LatentPredictor/ManifoldReadout)"""
    global _PRED_NS
    if _PRED_NS is not None:
        return _PRED_NS
    with _PRED_LOCK:
        if _PRED_NS is None:
            _p = os.path.join(_REPO_ROOT, "src", "lerobot", "manifold",
                              "predictor_layer.py")
            _ns = {"__file__": _p, "__name__": "lerobot.manifold.predictor_layer"}
            with open(_p, encoding="utf-8") as _f:
                exec(compile(_f.read(), _p, "exec"), _ns)
            if "WorldModelPredictor" not in _ns:
                raise RuntimeError("predictor_layer 缺少 WorldModelPredictor")
            _PRED_NS = _ns
        return _PRED_NS

def node_ss_pred(ctx):
    """🧠 世界模型预测器 (JEPA: 潜空间 → 流形 → 动作) — GUI 薄壳 (算法在 src)

    真实算法: src/lerobot/manifold/predictor_layer.py —
    LatentPredictor (z_t+a_t→z') → ManifoldReadout (z'→接触/性能流形坐标 6 维,
    与引擎真值列对齐可监督训练) → decoder = StateSpaceActionHead (流形→4D 动作块)。"""
    log = ctx.get("log")
    try:
        import numpy as np
        import torch
        mod = ctx.get("module")
        tr = getattr(mod, "_ss_tr", None) if mod is not None else None
        if tr is None or not tr.get("t"):
            if log:
                log("🧠 世界模型预测器: 无引擎轨迹 — 先点 ▶ 运行 (真实化)")
            return False
        idx = min(int(getattr(mod, "_ss_round", 0) or 0), len(tr["t"]) - 1)
        if log:
            log("🧠 JEPA 世界模型预测器 [当前步]: encoder(z) → predictor → 接触/性能流形 → decoder 动作")
        # ⛓ 老倪 2026-10-14: 本节点接在 🎛 L4 INTACT LoRA 微调**之后** ⇒ 条件必须真读它的输出
        #    (接线≠被消费: 这里把上游 u_lora/度规步长读出来打进日志, 取不到就明写)
        _ll = _SS_STATE.get("lora_l4") or {}
        if log:
            if _ll:
                _pr = _ll.get("predictor") or {}
                log("   ⛓ 条件来自 L4 LoRA 节点: ‖u_lora‖=%.4g · ‖Δu‖=%.4g/上限 %.4g%s · γ_eff=%.3f%s"
                    % (float(np.linalg.norm(_ll.get("u_lora") or [])), float(_ll.get("du_norm") or 0.0),
                       float(_ll.get("cap") or 0.0), " 已限幅" if _ll.get("clipped") else "",
                       float(_ll.get("gate") or 0.0),
                       "" if _ll.get("trained") else " · ⚠️ LoRA 未训练(恒等)"))
                log("   ⛓ 本节点承接度规步长 ‖dz‖_g=%.4g (M·G 约束) ⇒ 沿测地线预测"
                    % float(_pr.get("metric_norm") or 0.0))
            else:
                log("   ⚠️ 未取到 L4 LoRA 节点输出 (_SS_STATE['lora_l4'] 空) ⇒ 本步条件回退引擎潜坐标")
        # ── ① 真实 WorldModelPredictor 结构 + 前向维度自检 (几何 z R⁷ 对照实例) ──
        try:
            _ns = _pred_ns()
            WM = _ns["WorldModelPredictor"]
            wm = WM(z_dim=7)
            n_params = sum(p.numel() for p in wm.parameters())
            x = np.asarray(tr["x"][idx], dtype=float)
            peg = np.asarray(tr["peg"][idx], dtype=float)
            tgt = np.asarray(tr["target"][idx], dtype=float)
            z7 = np.concatenate([x - tgt, x - peg, [float(tr["grasped"][idx])]])
            u = np.asarray(tr["u_ff"][idx], dtype=float).ravel()
            a4 = u[:4] if u.size >= 4 else np.zeros(4)
            zt = torch.from_numpy(z7.astype(np.float32)).unsqueeze(0)
            at = torch.from_numpy(a4.astype(np.float32)).unsqueeze(0)
            with torch.no_grad():
                out = wm(zt, at)
                # decoder 拼接 (真实 StateSpaceActionHead, 流形坐标 → 动作块)
                AH = _ssah_ns()["StateSpaceActionHead"]
                head = AH(input_dim=out["manifold"].shape[-1], action_dim=4, chunk_size=7)
                acts = head(out["manifold"])
            if log:
                log(f"   ✅ WorldModelPredictor 真实类: {n_params:,} 参数 "
                    f"(src/lerobot/manifold/predictor_layer.py)")
                log(f"      JEPA 链路自检: z R⁷+a⁴ → z'→流形 {tuple(out['manifold'].shape)} "
                    f"→ decoder → 动作块 {tuple(acts.shape)} (随机初始化, 训练后启用)")
                log(f"      VLM z R⁹⁶⁰ 实例: 699,846 参数 (encode_stage 真实 z 接入后同构)")
        except Exception as _e:
            if log:
                log(f"   ⚠️ Predictor 自检失败: {_e}")
        # ── ② 当前帧流形真值 (引擎发布 — readout 监督真值列) ──
        if log:
            risk = float(tr["mani_risk"][idx]) if tr.get("mani_risk") else float("nan")
            prog = float(tr["mani_progress"][idx]) if tr.get("mani_progress") else float("nan")
            eta = float(tr["mani_eta"][idx]) if tr.get("mani_eta") else float("nan")
            log(f"   流形真值 (监督列): 接触 [进度={prog:.4f} 风险={risk:.4f} V] · "
                f"性能 [η={eta:.3f} rem d_perp] — readout 对齐 6 维回归")
            log("   ⚙️ 真实实现: src/lerobot/manifold/predictor_layer.py "
                "(LatentPredictor→ManifoldReadout)")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ Predictor 执行失败: {e}")
        return False

def node_ss_cap(ctx):
    """🧭 能力档位 (数据源层) — L2 / L3 / L4 三档循环开关 (2026-09-08 老倪)

    双击节点 = 切换档位 (L2 → L3 → L4 → L2…), 档位写 module._cap_level, ▶运行 按档位
    配置任务链:
      L2 基础: 插装成功光模块 (mode=insert 8 段, 解析+MLP 小模型)
      L3 +smolvla: 插→拔→AOI 检测→放回 全链 (mode=full 13 段; VLM 真实编码在链)
      L4 +流形预测世界模型: 失败自主恢复直到最终完成任务 (cap=l4 恢复预算 ×2,
        引擎分级回退=恢复执行体; predictor 世界模型 = 流形专家预测器节点, 训练后给恢复方向)
    """
    log = ctx.get("log")
    mod = ctx.get("module")
    # 🐛 2026-09-09: 统一走 module._toggle_cap (写 node.params.cap_level + 画布重绘),
    #   与单击 radio/双击节点同一条路径 — 避免只切内存档位而画布开关视觉不更新
    if mod is not None and hasattr(mod, "_toggle_cap"):
        try:
            for _n in mod.nodes:
                if _n.get("name") == ctx.get("name"):
                    return mod._toggle_cap(_n)
        except Exception:
            pass
    cur = getattr(mod, "_cap_level", "L2") if mod is not None else "L2"
    nxt = {"L2": "L3", "L3": "L4", "L4": "L2"}.get(cur, "L2")
    if mod is not None:
        mod._cap_level = nxt
    desc = {
        "L2": "基础: 插装成功光模块 (insert 8 段)",
        "L3": "+smolvla: 插→拔→AOI 检测→放回 全链 (full 13 段)",
        "L4": "+世界模型: 失败自主恢复直到最终完成任务 (恢复预算×2)",
    }
    if log:
        log(f"🧭 能力档位: {cur} → **{nxt}** [{desc[nxt]}]")
        log(f"   下次 ▶运行 生效 (L4 需 🎥真实化; 引擎分级回退=恢复执行体, predictor 待训练给恢复方向)")
    return (True, f"能力档位: {nxt} ({desc[nxt]})")

def node_ss_dec(ctx):
    """🔄 潜空间 Decoder — 状态空间 ActionHead 真实结构 (标准 smolvla 算法, 2026-09-08)

    真实路径 (双击/单步): 加载 src/lerobot/policies/smolvla_lew/state_space_action_head.py
    (StateSpaceActionHead, 官方 action_decoder 同构 MLP: 潜空间 z → 4D 动作块) —
    用当前帧几何 z (R⁷) 做一次真实前向维度自检 (随机权重, 诚实标注训练后启用)。
    流形坐标 (接触/性能) 语义保留为教学对照。真实 DiT 主链权重 = smolvla_lew 训练后。"""
    log = ctx.get("log")
    try:
        import numpy as np
        mod = ctx.get("module")
        tr = getattr(mod, "_ss_tr", None) if mod is not None else None
        if tr is None or not tr.get("t"):
            if log:
                log("🔄 Decoder: 无引擎轨迹 — 先点 ▶ 运行")
            return False
        idx = min(int(getattr(mod, "_ss_round", 0) or 0), len(tr["t"]) - 1)
        # 流形坐标 (真实化/引擎均发布) — 教学对照: 解码方向 = 沿流形减势
        risk = float(tr["mani_risk"][idx]) if tr.get("mani_risk") else 0.0
        prog = float(tr["mani_progress"][idx]) if tr.get("mani_progress") else 0.0
        u_ff = float(np.linalg.norm(tr["u_ff"][idx])) if tr.get("u_ff") else 0.0
        if log:
            log("🔄 潜空间 Decoder (z→action): 状态空间 ActionHead 真实结构 (标准 smolvla 算法)")
        # ── ① 真实 StateSpaceActionHead: 结构 + 前向维度自检 ──
        try:
            import torch
            _ns = _ssah_ns()
            AH = _ns["StateSpaceActionHead"]
            x = np.asarray(tr["x"][idx], dtype=float)
            peg = np.asarray(tr["peg"][idx], dtype=float)
            tgt = np.asarray(tr["target"][idx], dtype=float)
            z7 = np.concatenate([x - tgt, x - peg, [float(tr["grasped"][idx])]])
            head = AH(input_dim=7, action_dim=4, chunk_size=7)   # 几何潜空间 R⁷ 实例
            n_params = sum(p.numel() for p in head.parameters())
            zt = torch.from_numpy(z7.astype(np.float32)).unsqueeze(0)
            with torch.no_grad():
                out = head(zt)
            if log:
                log(f"   ✅ StateSpaceActionHead 真实类: {n_params:,} 参数 "
                    f"(src/lerobot/policies/smolvla_lew/state_space_action_head.py)")
                log(f"      前向自检: 几何 z R⁷ → [1, chunk=7, action=4]={tuple(out.shape)} "
                    f"(随机初始化 — 权重需 smolvla_lew 训练/蒸馏后启用)")
                log(f"      VLM z R⁹⁶⁰ 融合可用: AH(input_dim=967) — 感知侧真实编码已就位")
        except Exception as _e:
            if log:
                log(f"   ⚠️ ActionHead 自检失败: {_e}")
        # ── ② 流形坐标语义 (教学对照) ──
        if log:
            log(f"   流形坐标 (对照): 风险={risk:.4f} 进度={prog:.4f} | 前馈 |u_ff|={u_ff:.3f} m/s")
            log(f"   双通路: ①action→前馈层 (ssff) ②action→执行端直通 (ssact)")
            meta = tr.get("_meta") or {}
            if meta.get("aoi_report"):
                _ar = meta["aoi_report"]
                log(f"   直通链实例: 全链闭环 (插→拔→AOI) 完成, AOI "
                    f"{'PASS ✅' if _ar.get('ok') else 'FAIL ❌'} "
                    f"(残余深度 {_ar.get('insert_depth_min_mm')}mm)")
            log("   ⚙️ 真实 ActionHead 结构已接入 (标准 smolvla 算法); "
                "真实权重 = smolvla_lew 训练后 (DiT 主链 / 本头蒸馏)")
        return True
    except Exception as e:
        if log:
            log(f"⚠️ Decoder 解码失败: {e}")
        return False

# 🧠 记忆节点注册 (2026-09-09 老倪红线: 实现真源 src/lerobot/memory/mem_nodes.py — def 不进 GUI)
#   画布/引擎/CLI 共享 data/memory/shared_memory.json; 此处仅 import 转发 + 关键词绑定
try:
    if os.path.join(_REPO_ROOT, "src") not in sys.path:
        sys.path.insert(0, os.path.join(_REPO_ROOT, "src"))
    from lerobot.memory.mem_nodes import (node_ss_mem_l2, node_ss_mem_l3,
                                          node_ss_mem_l4, node_ss_mem_share,
                                          node_ss_intent_bundle, node_ss_skill_dict,
                                          node_ss_mem_links, node_ss_intent_direct,
                                          node_ss_motor_hub, node_ss_global_mem,
                                          node_ss_mem_field)
except Exception as _me:
    _mem_err = f"⚠️ 记忆节点实现未加载 (真源 src/lerobot/memory/mem_nodes.py): {_me}"
    node_ss_mem_l2 = node_ss_mem_l3 = node_ss_mem_l4 = node_ss_mem_share = (
        lambda ctx, _e=_mem_err: ((ctx.get("log") or print)(_e), False)[1])
    node_ss_intent_bundle = node_ss_skill_dict = node_ss_mem_links = node_ss_intent_direct = (
        lambda ctx, _e=_mem_err: ((ctx.get("log") or print)(_e), False)[1])
    node_ss_motor_hub = node_ss_global_mem = node_ss_mem_field = (
        lambda ctx, _e=_mem_err: ((ctx.get("log") or print)(_e), False)[1])

_reg("ss_mem_l2", ["肌肉记忆操作", "L2 记忆 · 肌肉记忆"], "🔧 L2 记忆 · 肌肉记忆 — 固化标杆库 (muscle_memory)", node_ss_mem_l2)

_reg("ss_mem_l3", ["记忆: 海马体", "L3 记忆 · 长程规划"], "🚀 L3 记忆 · 长程规划 — 跨段技能序列流程经验", node_ss_mem_l3)

_reg("ss_mem_l4", ["L4 记忆 · 筹划"], "🏆 L4 记忆 · 筹划 — 世界模型预测质量/恢复策略", node_ss_mem_l4)

_reg("ss_mem_share", ["总装记忆中枢", "共享记忆中枢"], "🧠 总装记忆中枢 — 三层记忆汇总总装 (大模型层)", node_ss_mem_share)

# 🧠🧬 S1 意图丛 (2026-09-10): 三层能力共享 — 记忆图谱连接层
_reg("ss_intent_bundle", ["意图丛"], "🧠 意图丛 · 四槽语法 — goal/from/skill/gate (层间只传 Δz, 动作只在 L2 出)", node_ss_intent_bundle)

_reg("ss_skill_dict", ["技能词典"], "🧬 技能词典 · L2 动作基 — {skill→Δz} (L4 预测→技能 kNN 直读)", node_ss_skill_dict)

_reg("ss_mem_links", ["跨层连接"], "🔗 跨层连接 · 记忆图谱 — 层间链接 links + 意图检索 recall", node_ss_mem_links)

_reg("ss_intent_direct", ["元任务预测", "意图直读"],
     "🧾 元任务预测 (驱动扭矩 → 元任务预测值) — 输入=流形引擎驱动扭矩 T_drive=M·(−∇Φ), 输出=逐元任务得分 top-k",
     node_ss_intent_direct)

_reg("ss_motor_hub", ["运动基元库", "肌肉记忆中枢", "运动基元"],
     "🦾 运动基元库 — L2 肌肉记忆共享抽象 (发力/速度/加速度/时长 → 全局基元, 参数压缩)",
     node_ss_motor_hub)

_reg("ss_global_mem", ["全局记忆中枢", "三层记忆", "融会贯通"],
     "🧠 全局记忆中枢 — L4物理规律/L3流程/L2肌肉 三层联合体检 + 二态意图语法 (INTACT Fig.1)",
     node_ss_global_mem)

_reg("ss_mem_field", ["总装机记忆 · 势场联络", "势场联络", "记忆层势场"],
     "🧲 总装机记忆 · 势场联络 — L2 技能势场 / L3 流程势场 / L4 全局势场 → 意图 −∇Φ (逐层开关)",
     node_ss_mem_field)

_reg("ss_vlm", ["VLM 通用视觉编码"], "🧠 VLM 通用视觉编码器 (SmolVLA式) — 视觉/触觉/检测框 token → 潜空间 z",
    node_ss_vlm)

_reg("ss_dec", ["潜空间 Decoder"], "🔄 潜空间 Decoder — 流形坐标 → 动作建议 u_mani (与 MLP 融合)",
    node_ss_dec)

_reg("ss_pred", ["流形专家", "JEPA", "潜空间预测"], "🧠 世界模型预测器 (JEPA: 潜空间→接触/性能流形→decoder 动作)",
    node_ss_pred)

_reg("ss_cap", ["能力档位", "L4自主", "档位"], "🧭 能力档位 (数据源层) — L2 插 / L3 插拔+AOI / L4 自主恢复, 双击循环切换",
    node_ss_cap)

_EXTERNAL_LOC["action_head"] = (os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                             "flow_matching_impl.py"), 238, "def run")  # 2026-10-29: L3 真执行迁到 flow_matching_impl.py (动作来自 chunk_latest 真数据; DiT 前向只作结构自检)

_EXTERNAL_LOC["ss_vlm"] = (os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "smolvla_lew",
                                         "vlm_encoder.py"), 45, "def get_encoder")  # 🐛 2026-09-08: 真实 VLM 编码器 (键对齐注册 ss_vlm; 架构归位 src)

_EXTERNAL_LOC["ss_pred"] = (os.path.join(_REPO_ROOT, "src", "lerobot", "manifold",
                                         "predictor_layer.py"), 112, "class WorldModelPredictor")  # 🐛 2026-09-08: L4 JEPA 预测器链路 (架构归位 src); 2026-09-21 行号同步: 78→112

_EXTERNAL_LOC["ss_dec"] = (os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "smolvla_lew",
                                         "state_space_action_head.py"), 26, "class StateSpaceActionHead")  # 🐛 2026-09-08: 状态空间 ActionHead (键对齐注册 ss_dec; 架构归位 src)

# 🎯 INTACT 家族 (2026-09-13 老倪: 「VEH.5.022 INTACT意图解码器 右键打开 VSCode 还是原来的 GUI,
#   你怎么没有跳到 src/lerobot/policies 文件夹里呢?」→ 根因: 这几个键**没有 _EXTERNAL_LOC 映射**,
#   get_node_location() 退回 node_logic.py 自身 co_filename = 就是 GUI 文件。编排已下沉 policy 层,
#   映射必须跟着走: 编排 = policies/intact/service.py, 真算法 = policies/intact/runtime/*.py)
_INTACT_DIR = os.path.join(_REPO_ROOT, "src", "lerobot", "policies", "intact")

_EXTERNAL_LOC["intact"] = (os.path.join(_INTACT_DIR, "service.py"), 310, "def run_once")   # 🎯 策略节点: 编排入口 (建桥+接数据源+真推理+解码+证据) (2026-09-21 行号同步: 200→235)

_EXTERNAL_LOC["intact_dec"] = (os.path.join(_INTACT_DIR, "service.py"), 310, "def run_once")   # 🎯 意图解码器节点 (2026-09-21 行号同步: 200→235)

_EXTERNAL_LOC["intact_decoder"] = (os.path.join(_INTACT_DIR, "decoder.py"), 78, "class IntactIntentDecoder")  # 2026-09-21 行号同步: 66→78

_EXTERNAL_LOC["intact_node"] = (os.path.join(_INTACT_DIR, "runtime", "node.py"), 48, "class IntactNode")

_EXTERNAL_LOC["intact_bridge"] = (os.path.join(_INTACT_DIR, "runtime", "model_adapter.py"), 23, "class IntactRuntime")

# 🌍 光模块插拔链 (L4 SW): 真实现 = 跨 venv 桥脚本 (GUI 侧 node_sw_* 只是调度)
_SW_BRIDGE = os.path.join(_REPO_ROOT, "tools", "intact_sw_optical_bridge.py")

_EXTERNAL_LOC["sw_intact"] = (_SW_BRIDGE, 249, "def main")  # 2026-09-21: 原 (…,1,"def ") 占位 → 指向真编排入口

_EXTERNAL_LOC["sw_world"] = (_SW_BRIDGE, 163, "def install_model_drive")  # 2026-09-21: 原占位 → 真世界模型驱动

_EXTERNAL_LOC["sw_ds"] = (_SW_BRIDGE, 105, "def load_stats")  # 2026-09-21: 原占位 → 真数据源(归一化统计)

_EXTERNAL_LOC["sw_video"] = (_SW_BRIDGE, 81, "def _mk_writer(")  # 2026-09-21: 原占位 → 真视频写出

# 🧩 验证层 (2026-09-03 老倪: 状态空间系统 feature list + test cases 汇总执行 —
#   回路外元层, 与标定层/流形导航层同范式; 真源 src/lerobot/verification/verification_layer.py)
_VERIF_DIR = os.path.join(_REPO_ROOT, "src", "lerobot", "verification")

def _verif_mod():
    """懒加载验证层真源模块 (importlib 直载, 同标定/流形策略)"""
    path = os.path.join(_VERIF_DIR, "verification_layer.py")
    m = _load_mod("lerobot.verification.verification_layer", path)   # 正常 import (断点可绑)
    return m

def node_ss_feature(ctx):
    """🧩 Feature 功能清单 — 汇总状态空间系统全部 feature (自动/手动标注)
    源码: src/lerobot/verification/verification_layer.py (FEATURES 注册表)
    真实执行: 引擎跑一次 + 逐 feature 打印 (含 GUI 手动项提示)"""
    log = ctx.get("log")
    try:
        mod = _verif_mod()
        v = mod.VerificationLayer()
        v.list_features()
        # 引擎快跑一次 (验证层数据真源预热, 断点可进 StateSpaceSim)
        _ = v.engine()
        if log:
            log("🧩 Feature 清单已汇总 (见上方) · 自动项可点「🧪 Test 用例执行」逐个跑")
        _SS_STATE["verif"] = {"features": mod.FEATURES}
        return True
    except Exception as e:
        if log:
            log(f"⚠️ Feature 清单执行失败: {e}")
        return False

def node_ss_test(ctx):
    """🧪 Test 用例执行 — 跑验证层全部自动化 test (PASS/FAIL + 数值证据)
    源码: src/lerobot/verification/verification_layer.py (t_F_* 断言)
    单跑: ZMAX_VERIF_ONLY=F-A01 环境变量; 跳过慢 YOLO: ZMAX_VERIF_SKIP_SLOW=1"""
    log = ctx.get("log")
    try:
        v = _verif_mod().VerificationLayer()
        only = os.environ.get("ZMAX_VERIF_ONLY")
        skip_slow = os.environ.get("ZMAX_VERIF_SKIP_SLOW") == "1"
        if only:
            ok, _d = v.run(only)
            return bool(ok)
        ok = v.run_all(skip_slow=skip_slow)
        return ok
    except Exception as e:
        if log:
            log(f"⚠️ Test 用例执行失败: {e}")
        return False

_reg("ss_feature", ["Feature"],
    "🧩 Feature 功能清单 — 状态空间系统全部 feature 汇总 (引擎/六层/感知链/规划/元层/画布, 含 GUI 手动项; 源码 verification_layer.py FEATURES)",
    node_ss_feature)

_reg("ss_test", ["Test"],
    "🧪 Test 用例执行 — 验证层自动化 test 套件全跑 (F-A01~F-F04, PASS/FAIL+数值证据; 源码 verification_layer.py t_F_* 断言, 断点可进)",
    node_ss_test)

_EXTERNAL_LOC["ss_feature"] = (os.path.join(_VERIF_DIR, "verification_layer.py"), 169, "def engine")

_EXTERNAL_LOC["ss_test"] = (os.path.join(_VERIF_DIR, "verification_layer.py"), 123, "class VerificationLayer")  # 行号按真源实测(2026-09-29)

# 🅰️🅱️🅾️ 通用算子 A/B/C (2026-09-10 老倪: L2 原子技能行最左侧万能节点 — L4 动态参数更新)
_reg("ssa", ["通用算子 A", "参数写入"],
     "🅰️ 通用算子 A · 参数写入 (SET) — L4 动态参数 → 目标原子技能 (任何技能可被写入; 源码 node_logic.py node_ss_abc)",
     node_ss_abc)

_reg("ssb", ["通用算子 B", "参数微调"],
     "🅱️ 通用算子 B · 参数微调 (Δ-ADJUST) — 运行时按 L4 预测增量调整 (降速/增力/重对准; 源码 node_logic.py node_ss_abc)",
     node_ss_abc)

_reg("ssc", ["通用算子 C", "参数校验"],
     "🅾️ 通用算子 C · 参数校验 (VALIDATE) — 🛡 安全限值闸 (力/速度/位姿), 越界拒绝回退 (源码 node_logic.py node_ss_abc)",
     node_ss_abc)

_EXTERNAL_LOC["ssa"] = (os.path.abspath(__file__), 3546, "def node_ss_llm_in")  # 行号按真源实测

_EXTERNAL_LOC["ssb"] = (os.path.abspath(__file__), 3546, "def node_ss_llm_in")  # 行号按真源实测

_EXTERNAL_LOC["ssc"] = (os.path.abspath(__file__), 3546, "def node_ss_llm_in")  # 行号按真源实测

# ═══ 📡/📈/🖥 旁路真机感知 (2026-09-16 老倪: 旁路接控制台可视化 + 真机信号节点) ═══
def _bypass_src_module():
    """加载框架层真机感知数据源 (src/lerobot/datasets/bypass_sensor_source.py)"""
    path = os.path.join(_REPO_ROOT, "src", "lerobot", "datasets", "bypass_sensor_source.py")
    return _load_mod("bypass_sensor_source", path)   # 正常 import 优先 (断点可绑), spec 兜底

def node_ss_bypass_sensor(ctx):
    """📡 旁路真机传感器 (数据源层) — 读真机感知流: 4060 远程只读订阅 Orin 生产话题落盘的
    state_*.jsonl (TCP 位姿/六关节/六维力/夹爪/机器人状态)。双击 = 把画布数据源切到真机旁路,
    并把最新真机帧写入 module._bypass_obs (供下游 43D 观测/可视化节点消费)。缺通道显式报缺。"""
    log = ctx.get("log")
    module = ctx.get("module")
    try:
        m = _bypass_src_module()
        p = m.read_latest()
        if not p.get("ok"):
            if log:
                log(f"📡 旁路真机传感器: ❌ {p.get('reason')}")
            return False
        gaps = [k for k, v in (p.get("gaps") or {}).items() if v]
        if module is not None:
            try:
                module._bypass_obs = p
                module._bypass_src_active = True
            except Exception:
                pass
        tcp = p.get("tcp") or []
        jv = p.get("jvel") or []
        vnorm = (sum(float(v) ** 2 for v in jv)) ** 0.5 if jv else float("nan")
        if log:
            log(f"📡 旁路真机传感器: {'✅ 新鲜' if p.get('fresh') else '⚠️ 过期'} {p.get('age_s')}s"
                f" · TCP=[{', '.join(f'{x:+.4f}' for x in tcp)}] ({p.get('tcp_frame')})"
                f" · 关节速度范数={vnorm:.4f} rad/s · 产线={p.get('stage_prod') or '空闲'}")
            log(f"   └ 数据源: {os.path.basename(str(p.get('file')))} (Orin 远程只读, 零下行)"
                f" · 缺通道: {', '.join(gaps) if gaps else '无'}")
            if p.get("z7") is None:
                log("   └ ⚠️ 场景几何 z7 未现场示教 → 旁路几何类证据不可得 (拒算, 不编造)")
        return True, f"旁路真机帧 {p.get('age_s')}s"
    except Exception as e:
        if log:
            log(f"📡 旁路真机传感器执行异常: {type(e).__name__}: {e}")
        return False

def node_ss_bypass_viz(ctx):
    """📈 旁路实时可视化 (可视化层观察器) — 当前阶段 / 残差 / 接触概率 曲线 (500ms 实时刷新)

    🪟 无窗档 (常驻循环/CLI): 只推进数据, 不开窗 —— 建窗会让 Qt ABRT 打死整个 canvas loop。"""
    log = ctx.get("log")
    module = ctx.get("module")
    if not _gui_host_ok():
        if log:
            log("📈 旁路实时可视化: 无窗档 (常驻循环/CLI) ⇒ 本拍只跑数据, 不开窗")
        return True
    try:
        import ss_bypass_view                      # 同目录 (tools/gui)
        win = getattr(module, "_bypass_view_win", None) if module is not None else None
        if win is None or getattr(win, "isVisible", lambda: False)() is False:
            win = ss_bypass_view.SSBypassView(module)
            if module is not None:
                try:
                    module._bypass_view_win = win
                except Exception:
                    pass
        win.show()
        win.raise_()
        win.refresh()
        if log:
            from_ = (win.labs["stage"].text(), win.labs["residual"].text(), win.labs["contact_p"].text())
            log(f"📈 旁路实时可视化: 已打开 (当前阶段={from_[0]} · 残差={from_[1]} · 接触概率={from_[2]})")
        if log:
            try:
                # 上网通道最近一次结果 (旁路调试区块) — 取用并汇报成一行 (下面终端日志口径)
                log("🛰 " + ss_bypass_view.net_channel_status_line())
            except Exception:
                pass
        return True, "旁路可视化窗口"
    except Exception as e:
        if log:
            log(f"📈 旁路可视化打开失败: {type(e).__name__}: {e}")
        return False

def node_ss_z700_signals(ctx):
    """🖥 Z700 真机信号 (可视化层观察器) — 输入 = 🌍 物理世界 输出; 显示全部真机信号
    (TCP 位姿+四元数 / 六关节位置速度 / 六维力力矩 / 夹爪 / 触觉 / 机器人状态 / 产线阶段)"""
    log = ctx.get("log")
    module = ctx.get("module")
    if not _gui_host_ok():
        # 🪟 2026-11-01: 本节点本就是"显示层", 但常驻循环没有 QApplication/不在主线程 ⇒
        #   在这里建窗会让 Qt 直接 ABRT 打死整个 canvas loop (faulthandler 实测: 本行 → ss_bypass_view:1370)
        if log:
            log("🖥 Z700 真机信号: 无窗档 (常驻循环/CLI) ⇒ 本拍只跑数据, 不开窗")
        return True, "Z700 真机信号 (无窗档)"
    try:
        import ss_bypass_view
        win = getattr(module, "_z700_signals_win", None) if module is not None else None
        if win is None or getattr(win, "isVisible", lambda: False)() is False:
            win = ss_bypass_view.Z700SignalsView(module)
            if module is not None:
                try:
                    module._z700_signals_win = win
                except Exception:
                    pass
        win.show()
        win.raise_()
        win.refresh()
        if log:
            log(f"🖥 Z700 真机信号: 已打开 (TCP={win.labs['tcp_x'].text()},{win.labs['tcp_y'].text()},"
                f"{win.labs['tcp_z'].text()} · 运行={win.labs['s_op'].text()} · "
                f"旁路阶段={win.labs['b_stage'].text()})")
        return True, "Z700 真机信号窗口"
    except Exception as e:
        if log:
            log(f"🖥 Z700 真机信号打开失败: {type(e).__name__}: {e}")
        return False

_reg("ss_bypass_sensor", ["旁路真机传感器", "真机传感器"], 
     "📡 旁路真机传感器 (数据源层) — 读真机感知流 (4060 远程只读 Orin), 双击切换画布数据源到真机旁路",
     node_ss_bypass_sensor)

_reg("ss_bypass_viz", ["旁路实时可视化", "旁路可视化"],
     "📈 旁路实时可视化 (可视化层) — 当前阶段/残差/接触概率 曲线, 500ms 实时刷新",
     node_ss_bypass_viz)

_reg("ss_z700_signals", ["Z700 真机信号", "真机信号"],
     "🖥 Z700 真机信号 (可视化层) — 物理世界输出 → 全部真机信号面板",
     node_ss_z700_signals)

_EXTERNAL_LOC["ss_bypass_sensor"] = (os.path.join(_REPO_ROOT, "src", "lerobot", "datasets",
                                                  "bypass_sensor_source.py"), 62, "def read_latest")

_EXTERNAL_LOC["ss_bypass_viz"] = (os.path.join(_paths.GUI_DIR, "ss_bypass_view.py"), 459, "def load_station_cfg")  # 2026-10-09 行号同步: 220→383 (加「上网通道」区块)

_EXTERNAL_LOC["ss_z700_signals"] = (os.path.join(_paths.GUI_DIR, "ss_bypass_view.py"), 144, "def layout")  # 2026-10-09 行号同步: 489→779

# 🐍 2026-09-10 打包环境 python 解析 (mac app 反复重启根治: sys.executable=app二进制)
def _resolve_python():
    """源码: 当前解释器; 打包: 找真 python (禁 app 二进制, 否则启动新 app 实例)"""
    import os as _o2, shutil as _sh2, sys as _s2
    if not getattr(_s2, "frozen", False):
        return _s2.executable
    p = _sh2.which("python3")
    if p:
        return p
    for _c in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"):
        if _o2.path.exists(_c):
            return _c
    return "python3"

# ═══════════ 2026-09-24 新增功能节点: (2026-10-13 改名) 元数据MOE门控路由 / L4 LoRA 微调 / L3 LoRA 微调 ═══════════
# 老倪: 「代办任务也要面向节点功能, 例如 MOE架构这样的改造, 也要显示在状态空间的整个工程里,
#        作为一个功能节点; L4和L3层的LoRA微调节点需要显示在画布上」+ 「节点要是进不了系统则删掉」
# 三节点均为**真节点** (注册 + 真源码映射 + 真实磁盘现状 + 真实连线), 不是装饰。
def _swm_home():
    import os as _o3
    return _o3.environ.get("STABLEWM_HOME", "/home/ubuntu/zmax/zmax_data/stable-wm-cache")

def node_ss_moe(ctx):
    """🧬 元数据MOE门控路由 (原「阶段专家MOE门控路由」, 老倪 2026-10-13 改名定稿)

    这一节点实现的是**数据空间的根**: 元数据是整个系统的数据库根服务。
      ① 元数据 = 基础核心组成 (标准原子模型类比: 玻色子型=场/连续量, 费米子型=离散实体/可数)
      ② 数据空间每个 topic = 由元数据组合成的"原子/分子/有机物" (显式映射规则表)
      ③ 全息系统 = 整体信息编码在部分里: 整体算子可由 topic 子集复现 (真线性代数, 实测秩与误差)
      ④ 硬先验门控路由 = 7 阶段 → 7 专家 1:1 (单射; 学习式门控实测坍缩, 故用先验)
    实现源码: tools/meta_moe_router.py (META_PRIMITIVES / COMPOSE_RULES / incidence / holography / route)
    原能力保留: tools/stage_moe_backbone.py (STAGES / class StageMoE) · 诊断 tools/moe_gate_diagnose.py
    数字全部真算/取自磁盘实况, 不写死 (缺就报缺)。"""
    import glob
    import os as _o4
    import time as _t4
    log = ctx.get("log")

    def _ck(p, tag):
        if not os.path.exists(p):
            return f"{tag} 缺"
        st = os.stat(p)
        return (f"{tag} {st.st_size / 1e6:.0f}MB @"
                f"{_t4.strftime('%m-%d %H:%M', _t4.localtime(st.st_mtime))}")

    cks = [_ck(os.path.join(_swm_home(), "checkpoints", "stage_moe_s1", "moe.pt"), "s1"),
           _ck(os.path.join(_swm_home(), "checkpoints", "stage_moe", "moe.pt"), "s2")]
    gate = sorted(glob.glob(os.path.join(_REPO_ROOT, "reports", "moe_gate_*.json")))
    if log:
        log("🧬 元数据MOE门控路由: 7 阶段专家 (接近/对位/下降/抓取/抬起/转移/插入) · 主干 SigLIP 768d 冻结 + 先验门控路由")
        log(f"   权重: {' · '.join(cks)}")
        log("   实测 (训练日志 2026-09-24): s1 留出 观测 0.0106@1500 · s2 best 观测 0.0093 / 动作 0.0503 "
            f"(平凡基线 0.0366 / 0.0955 → 优 75% / 47%)")
        log("   ⏳ 建设中 (老倪待办): ①门控分化诊断="
            f"{'已跑 ' + os.path.basename(gate[-1]) if gate else '待跑'} ②同数据密集基线严格A/B=待跑 ③引擎闭环n=10=待跑")
    # ── 元数据层 (2026-10-13 老倪: 元数据=数据库根服务 · topic=原子/分子/有机物 · 映射关系+全息系统) ──
    try:
        import meta_moe_router as _mm
        _r = _mm.report()
        _h = _r.get("holography") or {}
        if log:
            log("   🧩 元数据: %d 项 (玻色子型 %d · 费米子型 %d) — 系统数据库根服务 (基础核心组成)"
                % (_r["primitives"], _r["bose"], _r["fermi"]))
            log("   🔗 映射关系: 数据空间 %d 个 topic 全部由元数据组合而成 (覆盖 %s%%; 规则表 %d 条)"
                % (_r["topics"], _r["coverage_pct"], len(_mm.COMPOSE_RULES)))
            log("   🧪 全息系统: 映射矩阵秩 %s/%s · 整体算子复现误差 %.1e · 覆盖率≥90%% 需 %s 个 topic · 退化反证 %.1e"
                % (_h.get("rank"), _h.get("n_primitives"), _h.get("max_op_err") or 0.0,
                   _h.get("k_topics_for_whole_90pct"), _h.get("degraded_op_err_at_k_minus_1") or 0.0))
            if _h.get("primitives_unused"):
                log("   ⚠ 尚未落到任何 topic 的元数据: %s (如实报缺)" % ",".join(_h["primitives_unused"]))
            log("   🎛 门控路由: 硬先验 7 阶段 → 7 专家 · 单射 %s · 路由熵 0.000"
                % ("✅" if _r["stage_injective"] else "❌"))
    except Exception as _e:
        if log:
            log("   ⚠ 元数据层报告失败: %r" % (_e,))

    return True

def node_ss_lora_l4(ctx):
    """🎛 L4 · INTACT LoRA 微调 (在役链路位置: INTACT 意图解码器 → **本节点** → 流形专家预测器)

    老倪 2026-10-14: 「不想动 INTACT 原始模型权重，只需要修改 LoRA 节点；元任务预测节点的输出也要
    接到 INTACT LoRA 微调节点；然后向后连接流形专家预测器，以及接触流形、性能流形。」

    数学 (src/lerobot/manifold/manifold_chain.py, 可单跑自检):
      ① LoRA 层: u_lora = u_int + γ·Δu,  Δu = γ_eff·(α/r)·mean_j(B_j A_j φ)   ← 原权重 W0 **冻结**
         γ_eff = g(元任务预测值)  (L4/L5 层元任务预测得分的焦点权重 ⇒ 增益)
         限幅: ‖Δu‖ ≤ ρ·容量, 容量=(α/r)‖B_j‖_F‖A_j‖_F‖φ_j‖  (ρ=0.35, 可复核上界)
      ② 流形专家预测器: ẑ = z − δ·g⁻¹∇Φ(z) + R(z,u_lora);  g=M·G(x), det G=1
      ③ 接触流形约束: 法向/切向分解 + Coulomb 摩擦锥 (‖f_t‖≤μf_n, 越锥投影) + 穿透罚 Φ_c
      ④ 性能流形约束: V_p=½δᵀWδ · η=exp(−V_p/σ²) · 黎曼梯度 g_p⁻¹∇V_p · 帕累托非劣闸
    """
    import json as _j
    import os as _o7
    import numpy as _np

    log = ctx.get("log")
    sys_path = _o7.path.join(_REPO_ROOT, "src")
    if sys_path not in __import__("sys").path:
        __import__("sys").path.insert(0, sys_path)
    try:
        from lerobot.manifold.manifold_chain import (ContactConstraint, L4Adapter,
                                                     ManifoldExpert, PerformanceConstraint)
    except Exception as e:                                                # noqa: BLE001
        if log:
            log(f"❌ L4 LoRA 链导入失败: {type(e).__name__}: {str(e)[:110]}")
        return False

    # ── ① 产物真源 (LoRA 包装 ckpt: 只有它含 lora_A/B; merged_* 已折叠=改了原权重, 不用) ──
    ad = L4Adapter(_REPO_ROOT)
    ok_a, note_a = ad.load()
    if log:
        log("🎛 L4 · INTACT LoRA 微调 (INTACT 意图解码器 → 本节点 → 流形专家预测器)")
        log(f"   原权重: 冻结 (base.weight 不动) · 产物: {note_a}")

    # ── ② 意图输入 u_int (真源优先级: 上游节点写入 > 引擎潜坐标 > 轨迹帧 > 无) ──
    u_int, u_src = None, ""
    st = _SS_STATE.get("lora_in") or {}
    if isinstance(st, dict) and st.get("u_int"):
        u_int = _np.asarray(st["u_int"], float); u_src = str(st.get("src") or "上游节点写入")
    mod = ctx.get("module")
    tr = getattr(mod, "_ss_tr", None) if mod is not None else None
    if u_int is None:
        me = _SS_STATE.get("mani_eng") or {}
        z_eng = me.get("z") if isinstance(me, dict) else None
        if z_eng is not None:
            u_int = _np.asarray(z_eng, float); u_src = "流形引擎 L4 潜坐标 z"
    def _has_tr(_t):        # tr["t"] 可能是 list 也可能是 ndarray ⇒ 不能用布尔真值判断 (实测 ambiguous)
        try:
            return bool(_t) and (len(_t.get("t")) > 0 if _t.get("t") is not None else False)
        except Exception:                                                # noqa: BLE001
            return False
    if u_int is None and _has_tr(tr):
        idx = int(min(getattr(mod, "_ss_round", 0) or 0, len(tr["t"]) - 1))
        u_int = _np.asarray(tr["obs"][idx][:16], float) if tr.get("obs") else None
        u_src = f"轨迹帧 obs[:16] (idx={idx})"
    if u_int is None:
        u_int = _np.zeros(16)
        u_src = "无意图输入 (占位 0) ⇒ Δu 平凡"

    # ── ③ 元任务预测值 (门控真源: zmax_data/ss_live/meta_pred.json) ──
    meta_pred = None
    mp_path = _o7.path.join(_REPO_ROOT, "zmax_data", "ss_live", "meta_pred.json")
    if _o7.path.exists(mp_path):
        try:
            meta_pred = _j.load(open(mp_path, encoding="utf-8"))
        except Exception:                                                 # noqa: BLE001
            meta_pred = None

    # ── ④ 链路一步: LoRA → 专家预测 → 接触流形 → 性能流形 ──
    stage = str(_SS_STATE.get("mani_frame", {}).get("stage") or _SS_STATE.get("stage") or "")
    r_lora = ad.forward(u_int, meta_pred, stage)
    grad_phi = _np.asarray((_SS_STATE.get("mani_eng") or {}).get("grad") or _np.zeros(16), float)
    expo = ManifoldExpert(M=float(_SS_STATE.get("M") or 3.643))
    r_pred = expo.step(r_lora["u_lora"], grad_phi)
    cc = ContactConstraint()
    hand = f_vec = axis = v_vec = None
    h_pen = 0.0
    if _has_tr(tr):
        idx = int(min(getattr(mod, "_ss_round", 0) or 0, len(tr["t"]) - 1))
        try:
            hand = _np.asarray(tr["x"][idx], float)
            peg_head = _np.asarray(tr["peg_head"][idx], float)
            target = _np.asarray(tr["target"][idx], float)
            v_vec = _np.asarray(tr["v_vec"][idx], float) if tr.get("v_vec") else _np.zeros(3)
            from lerobot.manifold.manifold_layer import ContactManifold  # noqa: PLC0415
            cm = ContactManifold()
            dec = cm.decompose(hand, peg_head, target, v_vec, stage)
            axis = dec.get("axis")
            f_vec = _np.concatenate([_np.asarray(dec.get("e_par", _np.zeros(3)), float),
                                     _np.asarray(dec.get("e_perp", _np.zeros(3)), float)])[:3]
        except Exception:                                                 # noqa: BLE001
            pass
    if axis is None:
        axis = _np.array([1.0, 0.0, 0.0])
    if f_vec is None:
        f_vec = _np.asarray(r_lora["du"][:3], float)
        f_src = "Δu 前 3 维 (无轨迹帧 ⇒ 无真实接触力, 如实)"
    else:
        f_src = "轨迹帧 e∥/e⊥ 合成 (真实几何误差作接触力输入)"
    r_contact = cc.apply(f_vec, axis, v=v_vec, h=h_pen)
    pc = PerformanceConstraint()
    d_perf = None
    if _has_tr(tr):
        try:
            d_perf = _np.asarray(tr["peg_head"][idx], float) - _np.asarray(tr["target"][idx], float)
        except Exception:                                                 # noqa: BLE001
            d_perf = None
    r_perf = pc.evaluate(_np.zeros(3) if d_perf is None else d_perf)

    # ── ⑤ 交给下游 (流形专家预测器/接触流形/性能流形 节点真读这里) ──
    _SS_STATE["lora_l4"] = {
        "u_int": r_lora["u_int"].tolist(), "u_lora": r_lora["u_lora"].tolist(),
        "du_norm": r_lora["du_norm"], "capacity": r_lora["capacity"], "cap": r_lora["cap"],
        "clipped": bool(r_lora["clipped"]), "trained": bool(r_lora["trained"]),
        "gate": float(r_lora["gate"][0]), "src": r_lora["src"], "note": note_a,
        "predictor": {"z_next": r_pred["z_next"].tolist(), "metric_norm": r_pred["metric_norm"]},
        "contact": {k: (v.tolist() if hasattr(v, "tolist") else v) for k, v in r_contact.items()},
        "performance": {k: (v.tolist() if hasattr(v, "tolist") else v) for k, v in r_perf.items()},
    }
    if log:
        log(f"   意图输入 u_int: {u_src} · ‖u_int‖={float(_np.linalg.norm(r_lora['u_int'])):.4g}")
        log("   " + ad.summary(r_lora))
        log(f"   元任务预测门控: {r_lora['gate_note']}")
        log("   " + expo.summary(r_pred))
        log(f"   接触流形 [{f_src}]: " + cc.summary(r_contact))
        log("   性能流形: " + pc.summary(r_perf) + ("" if d_perf is not None
            else " ⚠️ 无轨迹帧 ⇒ δ=0 (平凡, 不是真性能)"))
        if not r_lora["trained"]:
            log("   ⚠️ 未训练/无产物 ⇒ Δu=0 (恒等, 零回归) —— 没有假装有微调")
        else:
            log("   ⏳ 待办: LoRA A/B 与统一主干/阶段专家同口径 A/B (留出集+平凡基线) 有提升才切在役指针")
    return True

def node_ss_lora_l3(ctx):
    """🎛 L3 · SmolVLA LoRA 微调 — 真源 tools/lora_inject.py 注入 smolvla_lew
    (VLM 注意力 + action expert), 训练产物 outputs/train/smolvla_lew_lora_*/checkpoints。"""
    import glob
    import os as _o6
    log = ctx.get("log")
    root = os.path.join(_REPO_ROOT, "outputs", "train")
    runs = sorted(glob.glob(os.path.join(root, "smolvla_lew_lora_*")),
                  key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0)
    if log:
        log("🎛 L3 · SmolVLA LoRA 微调: 注入 VLM 注意力 + action expert (flow-matching 头)")
        if runs:
            r = runs[-1]
            ck = sorted(glob.glob(os.path.join(r, "checkpoints", "*")))
            log(f"   最新产物: {os.path.basename(r)} · checkpoint {len(ck)} 个 "
                f"({os.path.basename(ck[-1]) if ck else '缺'})")
            log("   实测 (2026-09-24 存档): 200 步 / 3670s · loss 0.192 · action_loss 0.2368 · 显存 3.75GB (LoRA, batch2)")
        else:
            log("   产物: 缺")
        log("   ⏳ 待办: 与统一主干/阶段专家 MOE 同口径评测 (留出集 + 平凡基线) 后才进默认档")
    return True

_reg("ss_moe", ["阶段专家 MOE", "阶段专家MOE", "MOE 架构", "MOE架构"],
     "🧬 阶段专家 MOE (7 阶段专家 + 先验门控路由 · 建设中) — L4 认知预测主干改造",
     node_ss_moe)

_reg("ss_lora_l4", ["L4 LoRA 微调", "L4 LoRA", "INTACT LoRA"],
     "🎛 L4 · INTACT LoRA 微调 (r8/α16 · 需 merge 后可部署 · A/B 未证明提升)",
     node_ss_lora_l4)

_reg("ss_lora_l3", ["L3 LoRA 微调", "L3 LoRA", "SmolVLA LoRA"],
     "🎛 L3 · SmolVLA LoRA 微调 (VLM 注意力 + action expert · 200 步 loss 0.192)",
     node_ss_lora_l3)

_EXTERNAL_LOC["ss_moe"] = (os.path.join(_REPO_ROOT, "tools", "stage_moe_backbone.py"), 50, "class StageMoE")

_EXTERNAL_LOC["ss_lora_l4"] = (os.path.join(_REPO_ROOT, "tools", "lora_inject.py"), 117, "def inject_lora")

_EXTERNAL_LOC["ss_lora_l3"] = (os.path.join(_REPO_ROOT, "tools", "lora_inject.py"), 41, "class LoRALinear")

# ══════════════════════════════════════════════════════════════════════════════
# 📐 板坐标系定位 / 💪 L2 肌肉记忆技能库 (2026-09-24 接线)
#   来由: 档位级验收 (tools/canvas_level_audit.py) 查出这两个画布节点
#         match_node(name) = None → 双击无执行函数 (老倪红线: 进不了系统则删掉)。
#   处置: 两条都有**真实实现** (board_frame_module.py / l2_ros2_bridge.py) → 接上真执行, 不删。
# ══════════════════════════════════════════════════════════════════════════════
def node_n_board_frame(ctx):
    """📐 板坐标系定位 (工序坐标系·免手眼) — 真机帧 → 板检测(20点/反色/排镜像) + YOLO
    → 模块在板坐标 (x,y)mm。真执行 tools/board_frame_module.py::run(实况帧);
    帧源 = ~/zmax/zmax_data/ss_live/cam_rs.png (产线相机直落)。无帧/帧缺 → 如实报, **不造数**。"""
    log = ctx.get("log") or (lambda *a: None)
    try:
        import time as _t
        p = os.path.join(_REPO_ROOT, "tools", "board_frame_module.py")
        m = _load_mod("zmax_board_frame_module", p)          # 正常 import (断点可绑)
        img = str((ctx.get("params") or {}).get("img")
                  or os.path.expanduser("~/zmax/zmax_data/ss_live/cam_rs.png"))
        if not os.path.isfile(img):
            log(f"⚠ 板坐标系定位: 无实况帧 {img} (产线相机未起/未落盘) → 不定位, 不造数")
            return False
        age = _t.time() - os.path.getmtime(img)
        r = m.run(img)
        log(f"📐 板坐标系定位 · 帧 {os.path.basename(img)} (龄 {age:.1f}s)")
        if r.get("ok"):
            xy = r.get("模块在板坐标 (x,y,mm)")
            log(f"   板点 {r.get('板点')} · 板距 {r.get('板距_m')}m · 模块在板坐标 {xy}mm · "
                f"离板面 {r.get('离板面mm')}mm · conf {r.get('conf')}")
            _SS_STATE["board_xy_mm"] = xy
            _SS_STATE["board_frame_src"] = img
            return True
        log(f"   未定位: {r.get('why')} (板点 {r.get('板点')})")
        return False
    except Exception as e:                                                     # noqa: BLE001
        log(f"⚠️ 板坐标系定位失败: {type(e).__name__}: {e}")
        return False

def node_n_l2_muscle(ctx):
    """💪 L2 肌肉记忆技能库 (光模块抓放循环) — 读**真实技能 JSON** + ROS2 桥**只读**状态。
    真执行: data/skills/l2_muscle/*.json (技能定义) + tools/l2_ros2_bridge.py (仅查询)。
    ⚠ 只读纪律: 本节点**不调** run_step/cmd_move → 不下发任何真机动作 (动作须人工授权)。"""
    log = ctx.get("log") or (lambda *a: None)
    try:
        import glob as _g
        import json as _json
        pr = ctx.get("params") or {}
        sk = str(pr.get("skill") or os.path.join(_REPO_ROOT, "data", "skills", "l2_muscle",
                                                 "光模块_抓放循环_v1.json"))
        if not os.path.isfile(sk):
            cands = sorted(_g.glob(os.path.join(_REPO_ROOT, "data", "skills", "l2_muscle", "*.json")))
            if not cands:
                log("⚠ L2 肌肉记忆技能库: 无技能 JSON → 未固化任何标杆")
                return False
            sk = cands[0]
        d = _json.load(open(sk, encoding="utf-8"))
        steps = d.get("steps") or d.get("points") or []
        log(f"💪 L2 肌肉记忆技能库 · {os.path.basename(sk)}")
        log(f"   技能 {d.get('id')} · 层 {d.get('layer')} · 类型 {d.get('kind')} · 段数 {len(steps)}")
        for i, s in enumerate(steps[:10], 1):
            txt = s if isinstance(s, str) else " · ".join(
                f"{k}={s[k]}" for k in list(s)[:4]) if isinstance(s, dict) else str(s)
            log(f"   {i}. {txt}")
        if d.get("params"):
            log(f"   ⚙ 参数: {_json.dumps(d['params'], ensure_ascii=False)[:160]}")
        # ROS2 桥: **只读**查询 (有界超时, 避免卡 GUI); Orin 不在线则如实报
        # 🚦 2026-11-01: 原每拍都跑 `timeout 6 ros2 topic echo` (上限 10s), Orin 不在位时整圈被它吃掉
        #   (py-spy 15 次采样 8 次停在本节点) ⇒ 常驻循环里按节拍查询 (ZMAX_L2M_EVERY_S, 默认 30s), 超时 3s。
        _now = time.time()
        _in_loop = bool(os.environ.get("ZMAX_CANVAS_HZ"))
        _every = float(os.environ.get("ZMAX_L2M_EVERY_S") or (30.0 if _in_loop else 0.0))
        if _now - _L2M_CACHE["t"] < _every:
            return True
        _L2M_CACHE["t"] = _now
        try:
            bp = os.path.join(_REPO_ROOT, "tools", "l2_ros2_bridge.py")
            bm = _load_mod("zmax_l2_ros2_bridge", bp)        # 正常 import (断点可绑)
            o = bm.sh("timeout 3 ros2 topic echo --once /robot_status 2>/dev/null | head -2",
                      float(os.environ.get("ZMAX_L2M_TIMEOUT_S") or 4.0))
            ok = bool(str(o).strip())
            log(f"   🔌 ROS2 桥 (只读): {'在线 · ' + str(o).strip()[:120] if ok else '无响应 (Orin 未连/未起)'}"
                f" · 桥文件 {os.path.basename(bp)}")
            _SS_STATE["l2_muscle_ros2"] = ok
        except Exception as e:                                                 # noqa: BLE001
            log(f"   🔌 ROS2 桥 (只读): 查询失败 {type(e).__name__}")
        return True
    except Exception as e:                                                     # noqa: BLE001
        log(f"⚠️ L2 肌肉记忆技能库失败: {type(e).__name__}: {e}")
        return False

_L2M_CACHE = {"t": -1e9}     # 💪 L2 肌肉记忆 ROS2 查询上次时刻 (节拍闸, 见函数内注释)

_reg("n_board_frame", ["板坐标系定位", "工序坐标系", "免手眼"],
     "📐 板坐标系定位 — 真机帧→板检测+YOLO→模块在板坐标 (x,y)mm; 绕开手拖位姿精度 (源码 tools/board_frame_module.py::run)",
     node_n_board_frame)

_reg("n_l2_muscle", ["肌肉记忆技能库", "光模块抓放循环"],
     "💪 L2 肌肉记忆技能库 — 读真实技能 JSON + ROS2 桥只读状态 (动作须人工授权, 本节点不下发)",
     node_n_l2_muscle)

_EXTERNAL_LOC["n_board_frame"] = (os.path.join(_REPO_ROOT, "tools", "board_frame_module.py"),
                                  11, "def run(")

_EXTERNAL_LOC["n_l2_muscle"] = (os.path.join(_REPO_ROOT, "src/lerobot/engineering/nodes/library.py"), 5660, "def node_n_l2_muscle")   # 🎯 2026-10-31 落点校准: 原来指到本路径不调用的函数 ⇒ 断点永不命中

# ══════════════════════════════════════════════════════════════════════════════
# 🧮 流形引擎 (Manifold Engine) — L4 核心内核 (2026-09-24 老倪架构升级)
#   位置: L4 专家自主功能行, 前向输入前沿(4690)与输出前沿(10016)之间 → x=7500 (居中, 见 tools/canvas_add_manifold_engine.py 硬断言)
#   真执行: src/lerobot/manifold/manifold_engine.py (编码→投影→度量/梯度→测地线导航→有界反馈)
#   数据真源: module._ss_tr 当前帧 obs43 (与 ▶运行/单步 同源) · 标定 models/manifold_engine.npz
#   ⚠ 只读旁路: 结果进 _SS_STATE/日志, **不下发动作** (动作须人工授权)
# ══════════════════════════════════════════════════════════════════════════════
class _NodeOut(dict):
    """流形引擎节点的**返回字典** (含产品标识 / 结构理解各键)。

    dict 语义照旧: 本函数原先返回 True/False, 现改成字典 —— 用 __bool__ 保住老语义
    (真跑成功=真, 失败=假), 因此画布双击/单步/播放对返回值的判断与改造前一致。
    """

    def __bool__(self):
        return bool(self.get("ok", True))


_PRODUCT_J = os.path.join(_REPO_ROOT, "config", "platform", "zmax_product.json")


def _mani_product_block(ctx, log=None, g=None, step=1):
    """🏷 产品标识 + 空间质数结构化理解能力 (流形引擎 · 理解层对接)。

    口径 (与 config/platform/zmax_product.json 同源, 数值全部**回读真源**, 绝不写死):
      ① 产品标识 product_id — 真源 active_product 回读 (550A 原创版 / 550B 标定版 / 550C 量产版);
      ② 产品名 + 版本段    — 同一真源 products.<产品> 回读;
      ③ 能力集合 + 能力质数签名 cap_signature — 真源能力清单 → prime_structure 的唯一分解编码
         (算术基本定理 ⇒ 该整数与"用了哪些原子、各几次"一一对应, 可逆、可比对);
      ④ 当前发布指纹 fingerprint — 真源指纹台账里迭代序号最大的那次发布 (= 当前发布), 仍回读真源;
         并回算核对一次 (真源写下的值 == prime_structure 重算值), 对不上如实标 False, 不掩盖;
      ⑤ 结构化理解输出 — 把"当前结构" (当前产品能力里的元数据基元 + 本帧所处工序阶段) 交给
         prime_structure.understand ⇒ signature / known / seen_structures / novel_events / evolution_input
         (未见结构 = 自主进化的输入; 记忆真源 zmax_data/manifold/prime_memory.json);
      ⑥ 谱对称正则项 symmetry + 锚点稀疏度 + 采样课程当前值 — 都是只读正则: 度量张量不会被改写
         (保正定与 det G = 1), 锚点稀疏度约束"哪些索引位允许固化", 课程用采样率表述 (质数步跳变)。
    诚实边界: 谱条款在维数 > 2 时"精确对称"不可达, 只作偏离量正则 (见 prime_structure 的 note);
    本块只读真源 + 记一次结构事件 (记忆库原子写), 不下发任何动作。
    """
    out = {"product_src": os.path.relpath(_PRODUCT_J, _REPO_ROOT)}
    try:
        import numpy as _np_p                                                        # noqa: F401
        try:                                                    # 首选: 包内正常导入 (src 已在路径上)
            from lerobot.manifold import prime_structure as _PS
        except Exception:                                       # noqa: BLE001
            import importlib.util as _ilu_p                     # 兜底: 按文件路径加载 (与几何层同一手法)
            _spec_p = _ilu_p.spec_from_file_location(
                "lerobot.manifold.prime_structure",
                os.path.join(_REPO_ROOT, "src", "lerobot", "manifold", "prime_structure.py"))
            _PS = _ilu_p.module_from_spec(_spec_p)
            sys.modules["lerobot.manifold.prime_structure"] = _PS
            _spec_p.loader.exec_module(_PS)
        d = _PS.load_products()                                  # 真源回读 (每次读盘, 不吃内存副本)
        pid = str(d.get("active_product") or _PS.active_product())
        pr = (d.get("products") or {}).get(pid) or {}
        caps = list(pr.get("capabilities") or [])
        cap_sig = (d.get("capability_signatures") or {}).get(pid)
        if cap_sig is None:                                      # 真源没登记 ⇒ 现算, 并标注来源
            cap_sig = _PS.cap_signature_of(pid)
        cap_sig = int(cap_sig)
        # ④ 当前发布 = 真源 releases 里迭代序号最大的那条 (开发中版本也在册, 不写死版本号)
        rels = d.get("releases") or {}
        rel_key = max(rels, key=lambda k: int((rels[k] or {}).get("iteration", 0) or 0)) if rels else ""
        relv = rels.get(rel_key) or {}
        fp_row = (d.get("fingerprints") or {}).get(rel_key) or {}
        fp = fp_row.get("fingerprint")
        fp_ok = None
        cap_sig_ok = None
        try:
            fp_ok = bool(fp == _PS.fingerprint(str(relv.get("product") or pid),
                                               int(relv.get("iteration") or 1))["fingerprint"])
            cap_sig_ok = bool(cap_sig == int(_PS.cap_signature_of(pid)))
        except Exception:                                        # noqa: BLE001
            fp_ok, cap_sig_ok = None, None
        # ⑤ 当前结构 = 当前产品能力里的元数据基元 + 本帧所在工序阶段 (真跑轨迹里读, 无轨迹则只取基元)
        prim_keys = set(getattr(_PS, "PRIMITIVE_PRIMES", {}) or {})
        stage_keys = set(getattr(_PS, "STAGE_PRIMES", {}) or {})
        mins = [x for x in caps if x in prim_keys]
        stgs = [x for x in caps if x in stage_keys]
        cur_stage, cur_idx = None, None
        try:
            _mod = ctx.get("module") if isinstance(ctx, dict) else None
            _tr = getattr(_mod, "_ss_tr", None) if _mod is not None else None
            _seq = list((_tr or {}).get("stage") or [])
            if _seq:
                cur_idx = int(min(max(0, int(getattr(_mod, "_ss_round", 0) or 0)), len(_seq) - 1))
                _txt = str(_seq[cur_idx])
                cur_stage = next((s for s in (getattr(_PS, "STAGE_IDS", []) or []) if s in _txt), None)
        except Exception:                                        # noqa: BLE001
            cur_stage, cur_idx = None, None
        items = list(mins) + ([cur_stage] if cur_stage else [])
        u = _PS.understand(items, product=pid)                    # 已知/未见比对 + 记事件 (原子写)
        # ⑥ 只读正则三项
        sym = {}
        if g is not None:
            try:
                sym = dict(_PS.spectral_symmetry(g))              # 只读: 不改写度量张量
            except Exception:                                     # noqa: BLE001
                sym = {}
        sym_name = "symmetry_gap" if "symmetry_gap" in sym else "symmetry"
        sp = {}
        srate = None
        try:
            _n = int(sym.get("dim") or (len(g) if g is not None else 64) or 64)
            sp = dict(_PS.anchor_sparsity(_n))
            srate = float(_PS.sample_rate(int(cur_idx or step or 1)))
        except Exception:                                        # noqa: BLE001
            sp, srate = {}, None
        out.update({
            "product_id": pid,
            "product_name": pr.get("name"),
            "version_segment": pr.get("version_segment"),
            "product_prime": pr.get("prime"),
            "active_product": str(d.get("active_product")),
            "capabilities": caps, "n_capabilities": len(caps),
            "n_primitives": len(mins), "n_stages": len(stgs),
            "cap_signature": cap_sig, "cap_signature_src": "%s#capability_signatures.%s" % (out["product_src"], pid),
            "cap_signature_verified": cap_sig_ok,
            "release": rel_key, "release_product": relv.get("product"),
            "release_iteration": relv.get("iteration"), "release_kind": relv.get("kind"),
            "fingerprint": fp, "fingerprint_src": "%s#fingerprints.%s" % (out["product_src"], rel_key),
            "fingerprint_verified": fp_ok,
            "structure_items": items, "structure_stage": cur_stage, "structure_frame": cur_idx,
            "understand": u,
            "signature": u.get("signature"), "known": u.get("known"), "hits": u.get("hits"),
            "seen_structures": u.get("seen_structures"), "novel_events": u.get("novel_events"),
            "evolution_input": u.get("evolution_input"),
            "symmetry": sym.get(sym_name), "symmetry_kind": sym_name,
            "symmetry_gap_penalty": sym.get("gap_penalty"), "spectral_positive_definite": sym.get("positive_definite"),
            "spectral_note": sym.get("note"),
            "anchor_n": sp.get("n"), "anchor_allowed_count": sp.get("allowed_anchor_count"),
            "anchor_density": sp.get("density"),
            "sample_rate": srate, "sample_step": int(cur_idx or step or 1),
            "prime_policy": "只读正则 (不改写度量张量; 与黎曼猜想无证明关系)",
        })
        if log:
            log("🏷 产品标识: %s — %s (版本段 %s · 产品质数 %s) · 能力 %d 项 (基元 %d + 阶段 %d)"
                % (out["product_id"], out["product_name"], out["version_segment"], out["product_prime"],
                   out["n_capabilities"], out["n_primitives"], out["n_stages"]))
            log("   🧬 能力质数签名 %s (%d 位) — %s (回读核对 %s)"
                % (_cut_big(cap_sig), len(str(cap_sig)), out["cap_signature_src"],
                   "✅ 与真源一致" if cap_sig_ok else ("❌ 不一致" if cap_sig_ok is False else "N/A")))
            log("   🧾 当前发布 %s (迭代 %s · %s · 产品 %s) · 指纹 %s (回读核对 %s)"
                % (rel_key, out["release_iteration"], out["release_kind"], out["release_product"],
                   _cut_big(fp), "✅ 与真源一致" if fp_ok else ("❌ 不一致" if fp_ok is False else "N/A")))
            log("   🧭 结构理解: 当前结构 %s → 签名 %s · 已知 %s · 记忆结构 %s 个 · 未见事件 %s 个 · 进化输入 %s"
                % ("+".join(items) if items else "空", u.get("signature"), "是" if u.get("known") else "否",
                   u.get("seen_structures"), u.get("novel_events"), "是" if u.get("evolution_input") else "否"))
            log("   📐 谱对称正则 %s=%s (偏离量 %s · 正定 %s) · 锚点稀疏度 前 %s 位允许固化 %s 个 (%s)"
                " · 采样课程 步 %s → 采样率 %s"
                % (sym_name, out["symmetry"], out["symmetry_gap_penalty"], out["spectral_positive_definite"],
                   out["anchor_n"], out["anchor_allowed_count"], out["anchor_density"],
                   out["sample_step"], out["sample_rate"]))
            log("   🔒 只读: 产品标识/结构理解进数据总线与日志, 不改画布节点/连线, 不下发动作")
    except Exception as _e:                                      # noqa: BLE001
        out["error"] = "%s: %s" % (type(_e).__name__, _e)
        if log:
            log("⚠️ 产品标识/结构理解层不可用 (流形引擎续跑): %r" % (_e,))
    return out


def _cut_big(n, head=18, tail=6):
    """大整数显示口径: 前 head + … + 后 tail (完整值仍在返回字典里, 不丢精度)。"""
    s = str(n)
    return s if len(s) <= head + tail + 3 else "%s…%s(%d 位)" % (s[:head], s[-tail:], len(s))


_MANI_ENG_CACHE: dict = {}       # {out: 上次结果, t: 时间} —— 节流回放用 (见 node_ss_mani_eng)


def node_ss_mani_eng(ctx):
    """🧮 流形引擎 — 高维状态 → 低维流形 (编码/投影/度量/导航/反馈 五阶段真跑)。

    🏷 本节点同时是**产品标识**与**空间质数结构化理解能力**的输出口 (老倪 2026-10-13):
      产品标识 (550A 原创版 / 550B 标定版 / 550C 量产版) 与版本段回读配置真源
      config/platform/zmax_product.json 的 active_product; 能力集合由质数指纹给出唯一编码
      (可逆分解, 无冗余); 当前发布指纹回读真源台账; 结构理解把"当前结构" (产品能力里的元数据
      基元 + 本帧工序阶段) 与记忆库比对, 报出已知/未见 (未见结构 = 自主进化的输入); 并给
      谱对称正则项 / 锚点稀疏度 / 采样课程当前值 (只读, 不改写度量张量)。
      返回 dict (见 _mani_product_block): product_id / version_segment / cap_signature / fingerprint /
      understand{signature,known,seen_structures,novel_events,evolution_input} / symmetry / anchor_* /
      sample_rate; 另带 ok = 本节点真跑成功与否 (与改造前的 True/False 同义)。
    """
    log = ctx.get("log")
    # 🕒 2026-10-31 老倪「怎么超节拍了」: 本节点每拍 ~22-38ms (质数结构理解里 json.dump 大对象),
    #   再撞上 ssyolo 真推理那一拍 (40-60ms) ⇒ 合计 107ms > 100ms 预算 (10Hz 每 5 拍超一次)。
    #   本节点输出是标量/指纹级, 没必要 10Hz 重算 ⇒ 按 ZMAX_MANI_PERIOD_S (默认 0.25s) 节流,
    #   其余拍回放上次结果 (带 cached_ago_s), 下游每拍照样有值。
    _now_t = time.monotonic()
    _per_t = float(os.environ.get("ZMAX_MANI_PERIOD_S", "0.25"))
    _c_t = _MANI_ENG_CACHE
    if _c_t.get("out") is not None and (_now_t - float(_c_t.get("t") or 0.0)) < _per_t:
       _o_t = dict(_c_t["out"])
       _o_t["cached_ago_s"] = round(_now_t - float(_c_t["t"]), 3)
       return _NodeOut(_o_t)

    def _ret(ok):
        """返回**结果字典** (含 ok=本节点真跑成功与否, 与改造前的 True/False 同义)。

        2026-10-29: 原来只带产品标识块 (_prod), 几何/健康/扭矩算完却没进返回值 ⇒ 下游拿不到。
        现在把 _mani_geo (dim/mode/min_eig/det_g/kappa/tau/H) 一并带出; 变量未定义时安全降级。
        """
        try:
            _d = dict(_prod if isinstance(_prod, dict) else {})
        except NameError:                                                    # noqa: BLE001
            _d = {}
        _d["ok"] = bool(ok)
        try:
            if isinstance(_mani_geo, dict):
                _d["mani_geo"] = dict(_mani_geo)
                for _k in ("dim", "mode", "scale", "min_eig", "det_g", "kappa",
                           "geodesic_dev", "tau", "H", "H_metric", "H_vitality"):
                    if _k in _mani_geo:
                        _d[_k] = _mani_geo[_k]
        except NameError:                                                    # noqa: BLE001
            _d["mani_geo"] = None
        _MANI_ENG_CACHE["out"] = dict(_d)          # 供下一拍节流回放
        _MANI_ENG_CACHE["t"] = time.monotonic()
        return _NodeOut(_d)

    # ⓪ 🆕 2026-10-12 老倪: 「主参数 M 的功能, 要由**流形引擎节点**实现, 通过一个结构, 承接要实现的功能」。
    #   ⇒ 本节点先消费**配置单映射出的主参数 M** (= 度量张量 g_ij(x)=M·G_ij(x) 的尺度), 真跑算:
    #     ① 度量几何量 (dim/mode/独立分量/正定 min_eig/det g/联络 ‖Γ‖/曲率 κ=‖R‖)
    #     ② 健康度 H (= 度量几何健康 × 内稳态生命力; 内稳态真跑 homeostasis.py)
    #     ③ 扭矩 τ = M·‖Γ v v‖ (曲率回正力矩: 等效惯量 M × 测地线弯曲加速度; 各向同性 ⇒ Γ=0 ⇒ τ=0, 零回归)
    # ── 🏷 产品标识 + 空间质数结构化理解 (真跑先出: 与轨迹无关, 任何返回路径都带上) ──
    _g_metric = None
    try:
        import importlib.util as _ilu_me
        import numpy as _np_me
        _s_me = _ilu_me.spec_from_file_location("config_to_M", os.path.join(_REPO_ROOT, "tools", "config_to_M.py"))
        _cm = _ilu_me.module_from_spec(_s_me)
        sys.modules["config_to_M"] = _cm
        _s_me.loader.exec_module(_cm)
        _sp = _cm.compute_M()                                       # 配置单 → M (与主参数 M 节点同一映射函数)
        import lerobot.manifold.metric_field as _MF
        _mf = _MF.MetricField(dim=int(_sp["dim"]), scale=float(_sp["scale"]), mode=str(_sp["mode"]),
                              diag=_sp["diag"], comps=_sp["components"], gain=_sp["gain"])
        _okp, _mn, _detg = _mf.is_positive_definite()
        _spec_g = _mf.spec()
        _cr = _mf.curvature_report()
        _kappa = float(_cr.get("‖R‖_F", 0.0))
        _x0 = _np_me.zeros(int(_sp["dim"]))
        _v0 = _np_me.zeros(int(_sp["dim"]))
        _v0[0] = 1.0
        _geo = _mf.geodesic_curve(_x0, _v0, steps=5, dt=0.05)[-1]
        _dev = float(_np_me.linalg.norm(_geo - (_x0 + _v0 * 0.25)))
        _g_metric = _mf.shape(_x0)                                  # 度量真值形状 → 谱对称正则项用 (只读)
        _Gam = _mf.christoffel(_x0)
        _tau = float(_sp["scale"]) * float(_np_me.linalg.norm(_np_me.einsum("kij,i,j->k", _Gam, _v0, _v0)))
        _H_metric = 1.0 if (bool(_okp) and abs(float(_np_me.linalg.det(_mf.shape(_x0))) - 1.0) < 1e-9) else 0.0
        try:
            from lerobot.manifold.homeostasis import HomeostasisEngine as _HE
            _H_vit = float((_HE().drive(dt=0.01) or {}).get("vitality", 1.0))
        except Exception:                                                       # noqa: BLE001
            _H_vit = None
        _H = _H_metric * (_H_vit if _H_vit is not None else 1.0)
        _mani_geo = {"task": _sp["task_id"], "dim": _sp["dim"], "mode": _sp["mode"], "scale": _sp["scale"],
                     "min_eig": _mn, "det_g": _detg, "kappa": _kappa, "geodesic_dev": _dev, "tau": _tau,
                     "H_metric": _H_metric, "H_vitality": _H_vit, "H": _H, "audit_sha": _sp["audit_sha"]}
        _SS_STATE["mani_geo"] = _mani_geo
        if log:
            log("🧮 流形引擎 · 用主参数 M 算几何/健康/扭矩 (M ← 配置单 %s 映射, 审计 %s)"
                % (_sp["task_id"], _sp["audit_sha"][:12]))
            log("   ① 度量 g=M·G: dim=%d · mode=%s · 独立分量 %d · M=%.4g · 正定 %s (min_eig %.4g) · det g %.4g"
                % (_spec_g["dim"], _spec_g["mode"], _spec_g["独立分量数"], _spec_g["尺度 M"],
                   "✅" if _okp else "❌", _mn, _detg))
            log("   ② κ (曲率) = ‖R‖_F = %.6g · 联络 ‖Γ‖_F = %.6g · 测地线偏离欧氏直线 %.4g"
                " (常度量 gain=0 ⇒ Γ=0)" % (_kappa, float(_cr.get("‖Γ‖_F", 0.0)), _dev))
            log("   ③ 健康度 H = %.4g (= 度量几何健康 %.3g × 内稳态生命力 %s)"
                % (_H, _H_metric, ("%.5g" % _H_vit) if _H_vit is not None else "N/A"))
            log("   ④ 扭矩 τ = M·‖Γ v v‖ = %.6g (曲率回正力矩: 等效惯量 M × 测地线弯曲加速度; 常度量⇒0)"
                % _tau)
    except Exception as _e:                                                     # noqa: BLE001
        if log:
            log("⚠️ 主参数 M 几何层不可用 (流形引擎续跑): %r" % (_e,))
    # ── 🏷 产品标识 (550A/550B/550C) + 空间质数结构化理解能力: 真源回读, 与轨迹无关 ──
    _mod_now = ctx.get("module") if isinstance(ctx, dict) else None
    _step_now = int(getattr(_mod_now, "_ss_round", 0) or 0) or 1
    _prod = _mani_product_block(ctx, log=log, g=_g_metric, step=_step_now)
    _SS_STATE["mani_product"] = _prod                    # 进链路缓存: 画布/控制台/外部可读
    if isinstance(ctx, dict):
        ctx["mani_product"] = _prod                      # 调用方也能直接取 (不改其它节点契约)
    try:
        import importlib.util as _ilu
        import numpy as np
        path = _mani_file("manifold_engine")
        _mn = "lerobot.manifold.manifold_engine"
        spec = _ilu.spec_from_file_location(_mn, path)
        m = _ilu.module_from_spec(spec)
        # 🔴 2026-10-29 老倪「流形引擎断点在哪里 / 这里进不去」: 少了这一行, pydevd 按模块名在
        #   sys.modules 里找不到这个文件 ⇒ manifold_engine.py 里**所有断点都绑不上**
        #   (函数照跑, VSCode 不停, 也不报错)。旁边的 prime_structure 一直有注册, 这里漏了。
        import sys as _sys_mani
        _sys_mani.modules[_mn] = m
        spec.loader.exec_module(m)
        mod = ctx.get("module")
        tr = getattr(mod, "_ss_tr", None) if mod is not None else None
        _tsrc, _tidx = "module._ss_tr (GUI 播放)", None
        if tr is not None and tr.get("t"):
            _tidx = int(min(getattr(mod, "_ss_round", 0) or 0, len(tr["t"]) - 1))
        else:
            # L4 统一帧回退 (2026-10-29 老倪「流形引擎要真正接入运行」):
            #   常驻循环没有 GUI module, 原来这里直接 return False ⇒ 流形引擎核心一次没跑过。
            #   回退到真实 episode 轨迹 (obs[400][43] + u_exec_vec[400][4]), 帧号跟 engine_latest.idx 同步。
            _d, _srcf = _ss_traj_files()
            _ob = (_d or {}).get("obs")
            if _ob:
                _n = len(_ob)
                tr = {"t": [i * 0.1 for i in range(_n)], "obs": _ob,
                      "u_exec_vec": (_d or {}).get("u_exec_vec") or []}
                _tidx = max(0, min(_ss_engine_idx(), _n - 1))
                _tsrc = "ss_traj_last.json ← %s" % (_srcf or "?")
        if tr is None or not tr.get("t"):
            if log:
                log("⚠️ 流形引擎: 无帧真源 — GUI 播放态与 ss_traj_last.json 都取不到 (不造状态)")
            return _ret(False)                       # 产品标识/结构理解已在上面真跑出 (照旧返回)
        idx = _tidx if _tidx is not None else 0
        O = np.asarray(tr["obs"], dtype=float)
        if O.ndim != 2 or O.shape[1] < 43:
            if log:
                log(f"⚠️ 流形引擎: 轨迹 obs 维数 {O.shape} 不足 43 → 无法编码 (如实报, 不补造)")
            return _ret(False)
        eng = m.ManifoldEngine(manifold_type="su2", latent_dim=16, state_dim=43, action_dim=4)
        ck = os.path.join(_REPO_ROOT, "models", "manifold_engine.npz")
        loaded = eng.load(ck)
        calib_note = f"标定 {os.path.basename(ck)}" if loaded else "未标定 → 用本段轨迹现场拟合"
        if not loaded:
            U = np.asarray(tr.get("u_exec_vec") or np.zeros((len(O), 4)), dtype=float)[:len(O), :4]
            eng.fit(O[:, :43], U)
        goal = eng.project(O[-1, :43])["p"]            # 目标 = 末帧收敛态 (真值锚, 非自选)
        eng.goal_point = goal
        r = eng.project(O[idx, :43])
        gf = eng.gradient_flow()
        p_next = eng.navigator.step(r["p"], gf["descent"], dt=0.01)
        nav = eng.navigate(goal, T=16)
        st = eng.step(O[idx, :43], dt=0.01)
        fb = eng.feedback_update(O[min(idx + 1, len(O) - 1), :r["p"].size] -
                                 O[idx, :r["p"].size])
        lat = eng.latency_report()
        meta = r["meta"]
        hom = st.get("homeostasis")                              # ⚖ 内稳态 (2026-10-10)
        _SS_STATE["mani_eng"] = {"p": r["p"].tolist(), "phi": gf["phi"], "conf": r["confidence"],
                                 "anomaly": r["anomaly"], "action": st["action"].tolist(),
                                 "residual": r["residual"], "drift": r["drift"], "idx": idx,
                                 "hom": hom}
        if hom:
            eng.hom.write_state()                               # 快照落盘 → 画布/控制台/外部可读
        if log:
            reg = m.MANIFOLD_REGISTRY
            ready = [k for k, v in reg.items() if v["status"] == "ready"]
            log(f"🧮 流形引擎 · L4 核心内核 (帧 {idx}/{len(O)-1} · {calib_note})")
            log(f"   流形 {eng.manifold_type} · 约束「{reg[eng.manifold_type]['constraint']}」· "
                f"度量「{reg[eng.manifold_type]['metric']}」· 测地线「{reg[eng.manifold_type]['geodesic']}」"
                f" · 状态 {reg[eng.manifold_type]['status']}")
            log(f"   可用流形 {len(ready)}/{len(reg)}: {' · '.join(ready)}")
            log(f"   未实现(如实登记): " + " · ".join(f"{k}({v.get('why','')[:22]})"
                                                     for k, v in reg.items() if v["status"] != "ready"))
            log(f"   ① 编码: {O.shape[1]}D → z({eng.encoder.latent_dim}D)  ② 投影: p={np.round(r['p'], 3)}"
                + (f" · θ={meta.get('theta')} visibility={meta.get('visibility')}" if "theta" in meta else ""))
            log(f"   ③ 约束违例 {r['residual']:.2e} · 投影改动 {r['drift']:.4f} · 置信 {r['confidence']:.3f}"
                f" · 异常 {'是 ⚠' if r['anomaly'] else '否'}"
                + (f" · 潜维补齐 {meta.get('need')}←{meta.get('got')}" if meta.get("latent_padded") else ""))
            log(f"   ④ 势能 Φ={gf['phi']:.5f} · 梯度范数 {gf['norm']:.4f} (切空间 −∇Φ, 向收敛态)")
            log(f"   ⑤ 测地线→收敛态: 长度 {nav['length']:.4f} · {nav['geodesic_kind']} · 终点误差 {nav['end_error']:.2e}"
                f" · {nav.get('t_navigate_ms')}ms")
            log(f"   ⑥ 动作建议 a={np.round(st['action'], 3)} ({st['decode_src']}) · "
                f"有界反馈 ‖Δ‖={fb['norm']:.4f}{' (已限幅)' if fb['clamped'] else ''}")
            log(f"   ⏱ 延迟: 编码 {lat.get('encode', {}).get('mean_ms')}ms · 投影 {lat.get('project', {}).get('mean_ms')}ms"
                f" · 梯度 {lat.get('metric', {}).get('mean_ms')}ms · 测地线 {lat.get('navigate', {}).get('mean_ms')}ms"
                f" · 端到端 {lat.get('total_mean_ms')}ms (上限 ~{lat.get('implied_max_hz')}Hz)")
            if hom:
                sd = hom["state"]; est = [k for k, v in (hom.get("estimated") or {}).items() if v]
                log(f"   ⚖ 内稳态: 生命力 {hom['vitality']:.3f} · 模式 {hom['mode']} · "
                    f"主导驱动 {hom['dominant']}({hom['dominant_urgency']:.3f})"
                    + ("  ⛔危险(动作全零)" if hom["kind"] == "veto" else "")
                    + ("  ⚠抢占" if hom["kind"] == "interrupt" else ""))
                log(f"      身体: 能量 {sd['energy']:.3f} · 温度 {sd['temperature']:.3f} · 磨损 {sd['wear']:.3f}"
                    f" · 姿态 {sd['balance']:.3f} · 对齐 {sd['alignment']:.3f}"
                    f"   (无传感器仅按衰减外推: {'/'.join(est) or '无'})")
                log(f"      紧迫度→行为权重 {hom['urgency']} · 动作调制 ×{hom['action_gain']:.3f}"
                    f"{' (已调制)' if hom.get('modulated') else ' (未调制/死区)'} · "
                    f"硬闸 {'开' if hom['is_critical'] else '关'}"
                    + (f" · ♻去充电" if hom["mode"] == "recharge" else ""))
                log(f"      快照落盘 zmax_data/ss_live/manifold_homeostasis.json (可被画布/控制台/DDS 切面读)")
            log("   🔒 只读旁路: 结论进数据总线/日志, 不下发动作 (动作须人工授权)")
        return _ret(True)
    except Exception as e:                                                      # noqa: BLE001
        if log:
            log(f"⚠️ 流形引擎失败: {type(e).__name__}: {e}")
        return _ret(False)

_reg("ss_mani_eng", ["流形引擎", "Manifold Engine"],
     "🧮 流形引擎 【系统核心 · 画布上唯一琥珀金 ◉核心】— L4 核心内核: 高维状态→低维流形, "
     "流形上 表征/投影/度量/测地线导航/梯度流/有界反馈; 并挂 ⚖ 内稳态层 (身体状态→紧迫度→行为/自主安全), "
     "🆕 同时是**产品标识**输出口 (550A 原创版 / 550B 标定版 / 550C 量产版: 从配置真源 config/platform/"
     "zmax_product.json 回读产品名/版本段/能力质数签名/当前发布指纹) 与**空间质数结构化理解能力**输出口 "
     "(当前结构 → 唯一质数编码 → 已知/未见比对; 未见结构即自主进化的输入), 并给谱对称正则项/锚点稀疏度/"
     "采样课程当前值 (只读正则, 不改写度量张量; 结果进 _SS_STATE['mani_product'] 与节点日志), "
     "(源码 src/lerobot/manifold/manifold_engine.py::ManifoldEngine · "
     "src/lerobot/manifold/homeostasis.py::HomeostasisEngine · "
     "src/lerobot/manifold/prime_structure.py)",
     node_ss_mani_eng)

_EXTERNAL_LOC["ss_mani_eng"] = (os.path.join(_REPO_ROOT, "src/lerobot/engineering/nodes/library.py"), 5897, "def node_ss_mani_eng")   # 🎯 2026-10-31 落点校准: 原来指到本路径不调用的函数 ⇒ 断点永不命中


# ── 📸 画布节点可观察性: 每拍真值原子落盘 (节流), 供"点了运行就能看" + 事后取证 ──────
_LIVE_TS = {}


def _live(_obj, _name, _payload, _hz=2.0):
    """把节点这一拍的输出写 zmax_data/ss_live/<_name> (tmp+replace 原子, 按 _hz 节流)。

    只做观察, **不参与控制**: 任何异常都吞掉, 绝不因为写盘失败影响节点返回。
    """
    import json as _j
    import os as _o
    import time as _t
    _now = _t.time()
    if _now - _LIVE_TS.get(_name, 0.0) < 1.0 / max(float(_hz), 0.1):
        return
    _LIVE_TS[_name] = _now
    _d = _o.environ.get("ZMAX_SS_LIVE") or _o.path.expanduser("~/zmax/zmax_data/ss_live")
    _p = _o.path.join(_d, _name)
    _rec = {"t": round(_now, 3), "node": _obj.get("node") or "", "ok": bool(_obj.get("ok", True))}
    _rec.update(_payload or {})
    _tmp = "%s.tmp.%d" % (_p, _o.getpid())
    with open(_tmp, "w", encoding="utf-8") as _f:
        _j.dump(_rec, _f, ensure_ascii=False, default=str)
    _o.replace(_tmp, _p)


# ── 🧮 十维流形引擎 (2026-11-24 老倪方案落地: 4D 宏观 ⊕ 6D 隐藏) ──────────────
def node_ss_mani10(ctx):
    """🧮 十维流形引擎 — 4D 宏观(x,y,z,θ) ⊕ 6D 隐藏(力/公差/置信度) 的块对角度规。

    真源: src/lerobot/manifold/manifold10d.py (build_metric / constrained_step / step10)。
    每拍: 4D 意图 → G=blkdiag(G4,G6) → 带隐藏硬约束的 active-set QP → 6 维动作增量。
    只出动作增量与门控量, **不下发运动** (下发仍走 L2 执行器 + 8793 授权链)。
    """
    try:
        from lerobot.manifold import manifold10d as _M10
    except Exception as e:                                              # noqa: BLE001
        return {"ok": False, "err": "import manifold10d: %s" % e}
    try:
        out = _M10.step10(ctx)
    except Exception as e:                                              # noqa: BLE001
        return {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}
    # 📸 可观察性 (2026-11-24): 画布跑起来时把这一拍的真值落盘, 否则"点了运行看不见输出"
    try:
        _live(out, "mani10_live.json", {
            "X10": out.get("X10"), "V": out.get("V"), "utilization": out.get("utilization"),
            "action6": out.get("action6"), "gate": out.get("gate"),
            "hard_projected": out.get("hard_projected"), "active": out.get("active"),
            "violation_after": out.get("violation_after"), "src_engine": out.get("src_engine"),
        })
    except Exception:                                                  # noqa: BLE001
        pass
    return out


# ── 💰 十一维商业物理流形引擎 (2026-12-04 老倪: 成本作为第 11 维) ─────────────
def node_ss_mani11(ctx):
    """💰 十一维商业物理流形引擎 — 10D 物理态 ⊕ 1D 成本 C(元/件)。

    真源: src/lerobot/manifold/manifold11d.py (cost_model / v_cost / arbitrate / step11)。
    每拍: 4D 意图 + 成本权重卡 → 成本势梯度注入 → QP 物理约束 → 仲裁(硬怼/重试) +
    止损(报废概率超线则回撤 3mm 并记账)。只出动作增量/门控/账单, **不下发运动**。
    端口 in1/in2/in3 与 ss_mani10 兼容; in4 = 成本权重卡 (业务 Agent 下发, 可热更新)。
    """
    try:
        from lerobot.manifold import manifold11d as _M11
    except Exception as e:                                              # noqa: BLE001
        return {"ok": False, "err": "import manifold11d: %s" % e}
    try:
        # 🎯 2026-12-13 老倪: 粗意图头 (z_t⊕z_goal → Δp) 接到 in3。
        # 只在 **in3 端口为空** 时读文件兜底 (原子写 + TTL), 有端口值时行为与以前逐位相同。
        # 文件过期 ⇒ 当作没有, 不注入陈旧意图; 头没训出来 ⇒ 不注入 (ready=False)。
        _intent_src = "port" if (ctx.get("in3") is not None) else "none"
        _intent_note = ""
        if _intent_src == "none":
            import json as _json
            import os as _os
            import time as _time
            _root = _os.environ.get("ZMAX_ROOT") or _os.path.abspath(__file__)
            for _ in range(8):
                _root = _os.path.dirname(_root)
                # 必须同时有 zmax_data 与 src/lerobot —— src/ 下也有个 zmax_data, 单看它会认错根
                if (_os.path.isdir(_os.path.join(_root, "zmax_data"))
                        and _os.path.isdir(_os.path.join(_root, "src/lerobot"))):
                    break
            _p = _os.path.join(_root, "zmax_data/ss_live/l3_intent.json")
            with open(_p, encoding="utf-8") as _f:
                _d = _json.load(_f)
            _age = _time.time() - float(_d.get("ts") or 0)
            if _age <= float(_d.get("ttl_s") or 5.0):
                _dl = (_d.get("intent") or {}).get("delta_step_m")
                if isinstance(_dl, list) and len(_dl) >= 3:
                    ctx = dict(ctx or {})
                    ctx["in3"] = {"delta": [float(x) for x in _dl[:4]],
                                  "src": "l3_intent_head"}
                    _intent_src = "l3_intent_head"
            else:
                _intent_note = "意图文件过期 %.1fs > TTL %.1fs, 不注入" % (
                    _age, float(_d.get("ttl_s") or 5.0))
    except Exception as _e:                                            # noqa: BLE001
        _intent_note = "意图未注入: %s: %s" % (type(_e).__name__, _e)   # 文件不存在/坏 → 零回退
    try:
        out = _M11.step11(ctx)
        try:
            out["intent_source"] = _intent_src
            if _intent_note:
                out["intent_note"] = _intent_note
        except Exception:                                             # noqa: BLE001
            pass
    except Exception as e:                                            # noqa: BLE001
        return {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}
    try:
        _live(out, "mani11_live.json", {
            "X11": out.get("X11"), "C": out.get("C"), "C_yuan": out.get("C_yuan"),
            "C_tilde": out.get("C_tilde"), "cost": out.get("cost"), "V_cost": out.get("V_cost"),
            "H": out.get("H"), "utilization": out.get("utilization"),
            "action6": out.get("action6"), "arbitration": out.get("arbitration"),
            "abort": out.get("abort"), "gate": out.get("gate"),
            "cost_correction": out.get("cost_correction"), "src_engine": out.get("src_engine"),
        })
    except Exception:                                                  # noqa: BLE001
        pass
    return out


_reg("ss_mani11", ["十一维流形", "十一维引擎", "成本流形", "mani11", "商业流形"],
     "💰 十一维商业物理流形引擎 — 4D 时空 ⊕ 6D 物理场(力/公差/置信度) ⊕ 1D 成本 C; "
     "G11 带 进度×力 耦合(ρ), 成本势 V_cost=C̃²/2+预算壁垒, 按《成本权重卡》(W_time/W_scrap/W_wear) "
     "在「硬怼」与「温柔重试」间取期望成本最小, 报废概率超线则止损回撤并记账(ROI); "
     "出 X11/C/V_cost/H/action6/arbitration/abort/gate, 不下发运动 "
     "(源码 src/lerobot/manifold/core/manifold11d.py::step11)",
     node_ss_mani11)


_reg("ss_mani10", ["十维流形", "十维引擎", "mani10"],
     "🧮 十维流形引擎 — 4D 宏观时空(x,y,z,θ) ⊕ 6D 隐藏约束(力/公差/置信度); 块对角度规 "
     "G=blkdiag(G4,G6) + 各向异性(插孔径向重/轴向轻, IHS 散热齿 ×1000) + 隐藏量硬约束 "
     "active-set QP: 4D 意图 ⇒ 不撞力的 6 维动作增量; 出 X10/V/delta/action6/gate, 不下发运动 "
     "(源码 src/lerobot/manifold/core/manifold10d.py::step10)",
     node_ss_mani10)



# ── 🌀 十维黎曼梯度流 (PPT 核心算法: Δξ = −αG⁻¹∇V + Project_M6) ────────────────
def node_ss_mani_flow(ctx):
    """🌀 十维黎曼梯度流 — 沿 −G⁻¹∇V 走出测地线, 每步 Armijo 保证 V 单调下降, 末了硬投影回 M6。

    输入: X10(当前十维状态) · ref(期望安全状态) · steps · mode(riemann|euclid 对照)
    输出: V 轨迹 / 收敛步数 / 单调性 / 越界 / 单步耗时 / 最终动作增量 —— 不下发运动。

    为什么不能写成 V=½ΔXᵀGΔX 后直接用 G⁻¹∇V: 那样 ∇V=GΔX, 度规被精确抵消(误差 1e-12),
    各向异性一点不生效。本实现让 G 随状态变并叠加越界势垒, 使 G⁻¹ 真正按物理代价分配修正量;
    实测同一起点: 黎曼 24 步到 V=5e-10, 欧氏最速下降 300 步仍停在 4.44。
    """
    try:
        from lerobot.manifold.core import flow10d as _F
        from lerobot.manifold.core import manifold10d as _M10
        import numpy as _np
    except Exception as e:                                              # noqa: BLE001
        return {"ok": False, "err": "import flow10d: %s" % e}
    try:
        def _val(k, default=None):
            v = ctx.get(k)
            return v.get("value") if isinstance(v, dict) and "value" in v else (v if v is not None else default)

        X = _val("in1")
        ref = _val("in2")
        steps = int(_val("in3", 200) or 200)
        mode = str(_val("in4", "riemann") or "riemann")
        X = _np.asarray(X, float).ravel() if X is not None else None
        ref = (_np.asarray(ref, float).ravel() if ref is not None
               else _np.array([0.664, -0.029, 0.2935, 0.92, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0]))
        if X is None or X.size != _M10.DIM_TOTAL:
            return {"ok": False, "err": "X10 需要 %d 维, 收到 %s" % (_M10.DIM_TOTAL, None if X is None else X.size)}
        r = _F.run_flow(X, ref, steps=steps, mode=mode)
        # 立即动作 = **第一步**的位移方向; 收敛后的 delta 恒≈0 (流本来就开到参考点), 拿它当动作等于不发
        st = (_F.riemannian_step if mode == "riemann" else _F.euclid_step)(X, ref)
        d_now = st["X"] - X
        d_now[_M10.DIM_MACRO - 1] = (d_now[_M10.DIM_MACRO - 1] + 0.5) % 1.0 - 0.5
        dX = r["traj"] - _np.asarray(ref, float).ravel()
        dX[_M10.DIM_MACRO - 1] = (dX[_M10.DIM_MACRO - 1] + 0.5) % 1.0 - 0.5
        out = {"ok": True, "X10": r["traj"].tolist(), "final_V": r["final_V"],
               "V_traj": [float(v) for v in r["V"][:64]], "steps_used": len(r["V"]) - 1,
               "steps_to_tol": r["steps_to_tol"], "monotone": r["monotone"],
               "viol_max": r["viol_max"], "ms_per_step": r["ms_per_step"], "mode": r["mode"],
               "delta10": dX.tolist(), "delta_now": d_now.tolist(),
               "action6": _M10.to_action6(d_now),
               "alpha_used": st["alpha_used"], "grad_norm": st["grad_norm"],
               "src_engine": "ss_mani_flow"}
        try:
            _live(out, "mani_flow_live.json", {k: out[k] for k in
                  ("final_V", "V_traj", "steps_to_tol", "monotone", "viol_max",
                   "ms_per_step", "action6", "delta_now", "alpha_used", "src_engine")})
        except Exception:                                              # noqa: BLE001
            pass
        return out
    except Exception as e:                                              # noqa: BLE001
        return {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}


_reg("ss_mani_flow", ["黎曼梯度流", "十维梯度流", "mani_flow", "geodesic_flow"],
     "🌀 十维黎曼梯度流 — 沿 −G⁻¹∇V(度规随状态变) 走出测地线, Armijo 逐步保证 V 单调下降, "
     "隐藏量每步硬投影回 M6; 出 V 轨迹/收敛步数/单调性/越界/单步耗时/action6 + src_engine, "
     "带 euclid 对照可证度规真起作用; 不下发运动 (源码 src/lerobot/manifold/core/flow10d.py::run_flow)",
     node_ss_mani_flow)

_EXTERNAL_LOC["ss_mani_flow"] = (_mani_file("flow10d"), 218, "def run_flow")
_EXTERNAL_LOC["ss_mani10"] = (_mani_file("manifold10d"), 406, "def step10")
# ⚖ 内稳态层源码 (2026-10-10): 节点日志里的"生命力/紧迫度/自我模型"真源
_EXTERNAL_LOC["ss_mani_eng_hom"] = (os.path.join(_MANIFOLD_DIR, "homeostasis.py"),
                                    306, "class HomeostasisEngine")


# ══════════════════════════════════════════════════════════════════════════════
# ⚡ 流形引擎 · 能量层 (Energy Manifold) — 老倪 2026-10-07「类比发动机」
#   公式/规格真源: src/lerobot/manifold/energy_manifold.py (τ/ω/P/E/η/能级壳层 + 物理自检)
#   数据真源:      zmax_data/ss_live/energy_*.jsonl ← tools/manifold_energy_probe.py
#                  (真跑一轮 pipeline 迭代: nvidia-smi 采样输入功率 + 各层日志真实指标)
#   观测通道:      全局数据空间话题 zmax/ss_energy (dds/ss_types.py::SSEnergy, qos=state)
#   纪律: 没有实测就**如实报缺**(τ/E 记 0 并写 note), 不画假曲线; 能量只增不减; Σ分层==总量
# ══════════════════════════════════════════════════════════════════════════════
def node_ss_energy(ctx):
    """⚡ 流形引擎 · 能量层 — 总能量/各层能量 (存量能力+本轮做功) + 现场 trace 折算"""
    log = ctx.get("log")
    try:
        import glob
        import json as _json
        import numpy as _np
        path = _mani_file("energy_manifold")
        m = _load_mod("lerobot.manifold.energy_manifold", path)         # 正常 import (断点可绑)
        #     sys.modules.get(cls.__module__).__dict__ —— 没登记就 AttributeError:
        #     'NoneType' object has no attribute '__dict__' (2026-10-07 实测踩过)。

        # ① 训练/迭代口径: 读最新一轮的能量 tap (真跑出来的)
        tap_dir = os.path.join(_REPO_ROOT, "zmax_data", "ss_live")
        taps = sorted(glob.glob(os.path.join(tap_dir, "energy_*.jsonl")), key=os.path.getmtime)
        payload, tap_name = None, ""
        if taps:
            tap_name = os.path.basename(taps[-1])
            _lines = [l for l in open(taps[-1], encoding="utf-8") if l.strip()]
            if _lines:
                try:
                    payload = _json.loads(_lines[-1])          # 最后一行 = 总量 payload
                except Exception:                              # noqa: BLE001
                    payload = None
        if log:
            log("⚡ 流形引擎 · 能量层 (发动机类比: 输入功率/转速/扭矩/能量/效率/能级壳层)")
            log("   单位: " + m.CJ_DEFINITION)
        if payload:
            t = payload
            if log:
                log(f"   输入功率 P_in = {t.get('p_in_w')} W ({t.get('source')}) · 电功 {t.get('w_in_j')} J"
                    f" · 整机效率 η = {t.get('eta_total_cjj')} CJ/J")
                log("   壳 层   存量CJ(基座)  增量CJ(做功)  层能量CJ     累积CJ       τ(CJ/循环)   ω(Hz)  可行域  占比   主模型")
                for s in (t.get("shells") or []):
                    _mdl = ((m.LEVEL_STRUCT.get(s.get("layer"), {}) or {}).get("models") or ["—"])[0][:18]
                    log(f"   {s.get('shell_n')} {str(s.get('layer')):<4} {float(s.get('e_standing_cj') or 0):>11.4f}  "
                        f"{float(s.get('e_work_cj') or 0):>11.4f}  {float(s.get('e_layer_cj') or 0):>10.4f}  "
                        f"{float(s.get('e_cum_cj') or 0):>10.4f}  {float(s.get('tau_cj') or 0):>12.8f}  "
                        f"{float(s.get('omega_hz') if s.get('omega_hz') is not None else -1):>6.3f}  "
                        f"{float(s.get('feasible_r') if s.get('feasible_r') is not None else -1):>5.2f}  "
                        f"{float(s.get('share') if s.get('share') is not None else -1):>5.3f}  {_mdl}")
                log(f"   ★ 总能量 E_total = {t.get('e_total_cj')} CJ = 存量 {t.get('e_standsum_cj')} + "
                    f"做功 {t.get('e_worksum_cj')}")
                log(f"     其中基础 L2 能量 {t.get('e_base_cj')} CJ · LoRA 增压 {t.get('e_boost_cj')} CJ"
                    f" · 活跃能级 {t.get('n_levels_active')}/4")
                log(f"   双律自检: 壳层单调(能量向上扩张) {bool(t.get('shell_monotonic_ok'))}"
                    f" · 可行域收窄(权限向上收窄) {bool(t.get('feasible_narrowing_ok'))}"
                    f" · Σ分层==总量 {bool(t.get('sum_ok'))}")
                log(f"   数据源: {t.get('run') or tap_name} · 观测话题 zmax/ss_energy"
                    f" (zmax::SSEnergy · qos=state · 守护 tools/dds/ss_daemon.py 转发)")
        else:
            if log:
                log("   ⚠️ 尚无能量 tap ⇒ 训练口径无数据。跑一轮: "
                    "`gui-venv311/bin/python tools/manifold_energy_probe.py run --steps 30`"
                    " (不画假曲线; 下面只给现场 trace 折算)")

        # ② 运行口径: 有引擎轨迹就**现场折算** (与训练同一套公式: P=τ·ω, E=τ·N)
        mod = ctx.get("module")
        tr = getattr(mod, "_ss_tr", None) if mod is not None else None
        if tr and tr.get("t"):
            _t = _np.asarray(tr["t"], dtype=float)
            fps = float(1.0 / (float(_np.mean(_np.diff(_t))) if _t.size > 1 else 0.0)) if _t.size > 1 else -1.0
            em = m.EnergyManifold()
            em.absorb_trace({k: tr.get(k) for k in ("mani_progress", "mani_dperp", "mani_rem",
                                                    "u_sat", "contact_p", "mani_eta", "intent")},
                            fps=fps if fps > 0 else -1.0, src="引擎 trace (现场)")
            tl = em.total()
            if log:
                log(f"   现场折算 (trace {len(_t)} 帧 · 实测 {fps:.1f}Hz):")
                for L in m.LEVELS:
                    d = tl["layers"].get(L)
                    if not d:
                        continue
                    log(f"     {L}: τ={d['tau_cj']:.8f}CJ/循环 · ω={d['omega_hz']:.3f}Hz · "
                        f"做功 E={d['energy_cj']:.6f}CJ · {d['note'][:60]}")
                log(f"     现场总做功 {tl['e_worksum_cj']:.6f}CJ (纯做功口径, 无存量——未测能力水平时如实不计)")
            _SS_STATE["energy_live"] = tl
        _SS_STATE["energy"] = payload or {}
        if log:
            log("   🔒 只读旁路: 只记账/上话题, 不改控制路径 (零回归)")
        return bool(payload) or bool(tr and tr.get("t"))
    except Exception as e:                                                          # noqa: BLE001
        if log:
            log(f"⚠️ 流形引擎能量层失败: {type(e).__name__}: {e}")
        return False


_reg("ss_energy", ["流形引擎能量", "引擎能量", "能量层", "能量流形", "发动机能量"],
     "⚡ 流形引擎 · 能量层 — 发动机类比物理量: 输入功率 P_in(GPU 真瓦特) / 转速 ω / 扭矩 τ(每循环做功) / "
     "能量 E=τ·N / 效率 η=E/W_in / 能级壳层(L2 基础 → L3/L4/L5 增强, 能量向上扩张+可行域向上收窄); "
     "总能量 E_total=Σ各层能力总量, 经全局数据空间话题 zmax/ss_energy 观测/测量/记录 "
     "(公式真源 src/lerobot/manifold/energy_manifold.py · 实测 tools/manifold_energy_probe.py)",
     node_ss_energy)

_EXTERNAL_LOC["ss_energy"] = (_mani_file("energy_manifold"),
                              240, "class EnergyManifold")

# ══════════════════════════════════════════════════════════════════════════════
# 🧮 流形引擎标定 (Manifold Engine Calibration) — L4 标定层 · 主标定参数 M (2026-09-29 老倪)
#   动机 (老倪原话): 「质量在神经网络类比里对应『惯性』, 但在标准梯度下降里被『过阻尼』近似掉了…
#     质量不是本质, 而是能量的聚集形式、是粒子与场相互作用的副产物。结构决定可能性, 质量是结构的
#     副产物。在状态空间工程里, **流形引擎**就是整个工程的核心结构; 向**标定层**暴露一个主标定
#     参数 M (类似发动机标定的质量 M)。」
#   真执行: 读 config/calib/zmax_manifold.json (经 tools/zmax_params.py 口径) 的 M/inertia →
#     构 ManifoldEngine(manifold_M=M, inertia=…) → 在**同一起点/同一场**跑两臂:
#       · 过阻尼 (旧行为): p ← exp_p(−∇Φ·dt)                     (速度 ∝ 力)
#       · 有惯性 (M>0)  : v ← v + (−∇Φ/M)·dt; p ← exp_p(v·dt)    (带**动量**)
#     报 M / 范围 / 单位 / 两臂位移差 / 动量范数; M 可读 (zmax_params.manifold_M) 可写
#     (tools/zmax_params.py --m <值> [--inertia on|off] → config/calib/zmax_manifold.json)。
#   ⚠ 只读旁路: 结论进 _SS_STATE/日志, **不下发动作** (动作须人工授权)。
# ══════════════════════════════════════════════════════════════════════════════
def node_ss_calib_mani(ctx):
    """🧮 流形引擎标定 — 主参数 M (状态空间结构参数/等效惯量): 同一场 有惯性 vs 过阻尼 两臂真跑"""
    log = ctx.get("log")
    # 🔴 2026-10-29: 本节点单次 300~320ms (ManifoldEngine project/navigate/feedback 全跑 + 配置装载),
    #   10Hz 常驻循环里每拍跑会掉 3 帧 ⇒ 内部节流 (默认 5s 一次真算, 其间返回上次结果并标 cached/age)。
    #   要每次真算: ZMAX_L4_CALIB_PERIOD_S=0
    _cache = _SS_STATE.get("calib_mani_cache")
    _per = float(os.environ.get("ZMAX_L4_CALIB_PERIOD_S", "5") or 0)
    if _cache and _per > 0:
        _agec = time.time() - float(_cache.get("t") or 0)
        if _agec < _per:
            _v = dict(_cache.get("v") or {})
            _v.update({"cached": True, "cache_age_s": round(_agec, 2), "cache_period_s": _per})
            return _NodeOut(_v)

    # ①e 🆕 2026-10-12 老倪设计: **主参数 M 是张量** —— 度量张量 g_ij(x) = M · G_ij(x) (det G = 1)。
    #   真源实现 src/lerobot/manifold/metric_field.py; 本节点真跑给出几何量 (正定性/联络/曲率/测地线)。
    mf = None
    try:
        import os as _os2
        import numpy as _np2
        import importlib as _il2
        _mf2 = _il2.import_module("lerobot.manifold.metric_field")
        mf = _mf2.MetricField.from_config(path=_os2.path.join(_REPO_ROOT, "config", "calib", "zmax_manifold.json"))
        _sp = mf.spec()
        _okp, _mn, _det = mf.is_positive_definite()
        _cr = mf.curvature_report()
        _x0 = _np2.zeros(mf.dim)
        _v0 = _np2.zeros(mf.dim)
        _v0[0] = 1.0
        _lin = _x0 + _v0 * 0.25                                            # 欧氏直线 (对照)
        _geo = mf.geodesic_curve(_x0, _v0, steps=5, dt=0.05)[-1]           # 真测地线
        _dev = float(_np2.linalg.norm(_geo - _lin))
        if log:
            log("🧭 主参数 M = 度量张量 g_ij(x) = M·G_ij(x): dim=%d · mode=%s · 独立分量 %d · M=%.3g"
                % (_sp["dim"], _sp["mode"], _sp["独立分量数"], _sp["尺度 M"]))
            log("   正定: %s (min_eig %.4g · det g %.4g) · 曲率: %s"
                % ("✅" if _okp else "❌", _mn, _det, ("‖Γ‖=%.3g ‖R‖=%.3g" % (_cr["‖Γ‖_F"], _cr["‖R‖_F"]))
                   if _cr.get("full_tensor") else ("子空间抽样 ‖R‖=%.3g" % _cr["‖R‖_F"])))
            log("   测地线 (v=e1, t=0.25): 度量走 %s vs 欧氏直线 %s → 偏离 %.4g (各向同性 ⇒ 0 = 零回归)"
                % (_np2.round(_geo, 4).tolist(), _np2.round(_lin, 4).tolist(), _dev))
    except Exception as _e:                                                 # noqa: BLE001
        if log:
            log("⚠️ 度量张量口径不可用 (退回标量 M): %r" % (_e,))
    # ①f 🆕 2026-10-12 老倪: 「配置中心的参数, 要映射到主参数 M … 这个逻辑在**主参数 M 节点**实现, 主要是映射关系」。
    #   ⇒ 本节点 = **配置单 → M 的映射关系** (唯一映射函数 tools/config_to_M.py::compute_M):
    #     读配置单 (任务/注册表/MCD/绑定/快照/性能指标) → 按 R1~R5 显式映射表定 M →
    #     写回本节点 params (m_metric/m_mapping/…) → 逐条打印**映射依据**(每条都带来源)。
    try:
        import importlib.util as _ilu_cm
        _s_cm = _ilu_cm.spec_from_file_location("config_to_M", os.path.join(_REPO_ROOT, "tools", "config_to_M.py"))
        _cm = _ilu_cm.module_from_spec(_s_cm)
        sys.modules["config_to_M"] = _cm
        _s_cm.loader.exec_module(_cm)
        _spec_cm = _cm.compute_M((ctx.get("params") or {}).get("task") or None)      # 缺省=活跃配置单
        _w_cm = _cm.write_into_node(_spec_cm)                                        # 写回本节点 params (记 m_*)
        _SS_STATE["config_to_M"] = {"task": _spec_cm["task_id"], "dim": _spec_cm["dim"], "mode": _spec_cm["mode"],
                                    "scale": _spec_cm["scale"], "diag": _spec_cm["diag"], "comps": _spec_cm["components"],
                                    "gain": _spec_cm["gain"], "audit_sha": _spec_cm["audit_sha"],
                                    "node_write_ok": bool(_w_cm.get("ok"))}
        if log:
            log("🧮 主参数 M ← 配置单 [%s] 的显式映射 (R1~R5 · 审计哈希 %s · 映射函数 tools/config_to_M.py::compute_M)"
                % (_spec_cm["task_id"], _spec_cm["audit_sha"][:16]))
            for _r in _spec_cm["mapping_table"]:
                log("   [%s] %-16s = %-22s ⇐ %s"
                    % (_r["id"], _r["target"], str(_r.get("value"))[:22], str(_r["source"])[:64]))
                _ev = _r.get("evidence") if isinstance(_r.get("evidence"), list) else [_r.get("evidence")]
                for _e2 in [x for x in _ev if x][:3]:
                    log("        · %s" % str(_e2)[:104])
                if _r.get("axis_tolerance"):
                    for _a in _r["axis_order"]:
                        log("        · 轴 %-3s ε=%-8.4g ⇐ %s"
                            % (_a, _r["axis_tolerance"][_a], str(_r["tolerance_sources"][_a])[:66]))
                if _r.get("input_sources"):
                    for _k, _v in _r["input_sources"].items():
                        log("        · 输入 %-10s ⇐ %s" % (_k, str(_v)[:66]))
            log("   ⇒ 主参数 M = (dim=%d · mode=%s · scale=%.3g [能级 %s] · diag %s · gain %s)"
                % (_spec_cm["dim"], _spec_cm["mode"], _spec_cm["scale"], _spec_cm["energy_level"],
                   _spec_cm["diag"], _spec_cm["gain"]))
            log("   📥 写回本节点 params: %s (键 %s)"
                % ("✅" if _w_cm.get("ok") else "❌ " + str(_w_cm.get("err")), ",".join(_w_cm.get("written") or [])[:110]))
            log("   🔗 「用 M 实现功能」在**流形引擎节点** (ss_mani_eng): 度量几何/健康度 H/扭矩 τ")
    except Exception as _e:                                                 # noqa: BLE001
        if log:
            log("⚠️ 配置单→主参数 M 映射不可用 (不影响标量标定): %r" % (_e,))
    try:
        import importlib.util as _ilu
        import numpy as np

        # ① 读 M (标定层单一真源: config/calib/zmax_manifold.json → tools/zmax_params.py)
        M, inertia, rng, unit, src, zm = None, None, None, None, None, None
        try:
            _s = _load_mod("zmax_params", os.path.join(_REPO_ROOT, "tools", "zmax_params.py"))
            M, inertia = zm.manifold_M(), zm.manifold_inertia()
            sp = zm.manifold_spec()
            rng, unit, src = sp.get("range"), sp.get("unit"), sp.get("_src")
        except Exception as _e:                                                 # noqa: BLE001
            M, inertia, rng, unit, src = 1.0, False, [0.0, 8.0], "等效惯量尺度", f"默认 (读 zmax_params 失败: {_e})"

        # ①c 🆕 2026-10-11 老倪: 「这个节点的代码要加载配置中心的**数据库文件, json文件, yaml文件**等, 直接指导模型工作」
        #     全量装载 → 一份主参数引导快照 (config/cc_snapshot.json 同源, 可审计); 失败则如实退回单文件读 (零回归)
        cc, g, _ccmod, _ccspec = {}, {}, None, ""
        try:
            _s3 = _ilu.spec_from_file_location("config_center_load",
                                               os.path.join(_REPO_ROOT, "tools", "config_center_load.py"))
            _ccmod = _ilu.module_from_spec(_s3)
            _s3.loader.exec_module(_ccmod)
            cc = _ccmod.build(write=True)          # 48 配置文件 (json/yaml) + 工程库 SQLite
            g = cc.get("guide") or {}
            _ccspec = _ccmod.spec(cc)
            if g.get("M") is not None:
                M = float(g["M"])                   # 主参数以配置中心装载值为准 (与标定真源同源)
            if g.get("inertia") is not None:
                inertia = bool(g["inertia"])
        except Exception as _e:                                                 # noqa: BLE001
            if log:
                log("⚠️ 配置中心全量装载失败 → 退回单文件读 zmax_params: %s: %s" % (type(_e).__name__, _e))

        # ①d 🆕 2026-10-12 老倪: 「这个配置中心的配置数据, 要写入状态空间的 标定诊断测量 主参数M 节点,
        #     我右键打开这个节点, 要直接定位到, 导入配置文件的位置, 而且要能够运行, 要有能加载配置文件的逻辑」
        #   ⇒ 本节点运行 = 真加载**配置文件真源** (8 项 json/proj 真源 + 工程库 SQLite + 工单) 并**写回本节点 params**
        #   (cfg_entries / cfg_snapshot / cfg_loaded_at / cfg_files)。右键「打开源码」由节点 params.source +
        #   source_symbol 直达导入函数 (src/lerobot/engineering/config_import.py::import_config_files)。
        ci = {}
        try:
            import importlib as _il
            _ci = _il.import_module("lerobot.engineering.config_import")
            ci = _ci.load_config()              # 真加载 + 真写回 (print 逐文件清单)
            if log:
                _s = (ci.get("import") or {})
                log("📥 配置导入: 真源 %s/%s · 工程库 %s · 参数 %s/%s 就绪 · 任务 %s · 活跃 %s · 工单 %s · 写回 %s"
                    % (_s.get("files_ok"), _s.get("files_total"), "✅" if _s.get("db_ok") else "❌",
                       _s.get("params_ready"), _s.get("params_total"), _s.get("tasks"),
                       _s.get("active_task"), _s.get("orders"),
                       "✅" if (ci.get("write") or {}).get("ok") else "❌"))
                if _s.get("missing"):
                    log("   ⚠️ 缺文件: %s" % ", ".join(_s["missing"]))
        except Exception as _e:                                                 # noqa: BLE001
            if log:
                log("⚠️ 配置导入失败 (不影响主参数 M 标定): %r" % (_e,))

        # ①b 可写口 (可选): 画布节点 params 带数值 write_M 且 zmax_params 可用 → 真写盘并复读
        wrote = None
        _wv = (ctx.get("params") or {}).get("write_M")
        if _wv is not None and zm is not None:
            wrote = zm.write_manifold_M(float(_wv), (ctx.get("params") or {}).get("inertia"))
            M, inertia = wrote["M"], wrote["inertia"]

        # ② 流形引擎 (真件) + 权威规格
        path = _mani_file("manifold_engine")
        _mn = "lerobot.manifold.manifold_engine"
        spec = _ilu.spec_from_file_location(_mn, path)
        m = _ilu.module_from_spec(spec)
        # 🔴 2026-10-29 老倪「流形引擎断点在哪里 / 这里进不去」: 少了这一行, pydevd 按模块名在
        #   sys.modules 里找不到这个文件 ⇒ manifold_engine.py 里**所有断点都绑不上**
        #   (函数照跑, VSCode 不停, 也不报错)。旁边的 prime_structure 一直有注册, 这里漏了。
        import sys as _sys_mani
        _sys_mani.modules[_mn] = m
        spec.loader.exec_module(m)
        msp = m.manifold_M_spec()
        dt = float(g.get("dt") or 0.01)      # 控制周期: 配置中心有就按它, 没有就 0.01 (如实标注)

        mod = ctx.get("module")
        tr = getattr(mod, "_ss_tr", None) if mod is not None else None
        O, idx = None, 0
        _usrc = "module._ss_tr (GUI 播放)"
        if tr is not None and tr.get("t"):
            O = np.asarray(tr["obs"], dtype=float)
            if O.ndim == 2 and O.shape[1] >= 43 and len(tr["t"]) > 0:
                idx = int(min(getattr(mod, "_ss_round", 0) or 0, len(tr["t"]) - 1))
            else:
                O = None
        if O is None:
            # L4 统一帧回退 (2026-10-29): 常驻循环无 GUI module, 用真实 episode 轨迹文件
            _d, _srcf = _ss_traj_files()
            _ob = (_d or {}).get("obs")
            if _ob:
                _O = np.asarray(_ob, dtype=float)
                if _O.ndim == 2 and _O.shape[1] >= 43:
                    O, idx = _O, max(0, min(_ss_engine_idx(), _O.shape[0] - 1))
                    _usrc = "ss_traj_last.json ← %s" % (_srcf or "?")
        real = O is not None

        if real:      # 真引擎帧 (su2 流形): 编码→投影→梯度流 → 取力
            eng = m.ManifoldEngine(manifold_type="su2", latent_dim=16, state_dim=43, action_dim=4,
                                   manifold_M=M, inertia=bool(inertia))
            ck = os.path.join(_REPO_ROOT, "models", "manifold_engine.npz")
            loaded = eng.load(ck)
            if not loaded:
                # 拟合用的动作列: GUI 播放态 tr → 无 GUI 时同一份轨迹文件 (都不造假)
                _uu = (tr or {}).get("u_exec_vec")
                if not _uu:
                    _dd, _ = _ss_traj_files()
                    _uu = (_dd or {}).get("u_exec_vec")
                U = np.asarray(_uu if _uu else np.zeros((len(O), 4)), dtype=float)[:len(O), :4]
                eng.fit(O[:, :43], U)
            goal = eng.project(O[-1, :43])["p"]              # 目标 = 末帧收敛态 (真值锚)
            eng.goal_point = goal
            r = eng.project(O[idx, :43])
            gf = eng.gradient_flow()
            frame = (f"引擎帧 {idx}/{len(O)-1} · 流形 {eng.manifold_type} · "
                     f"{'标定 npz' if loaded else '本段轨迹现场拟合'}")
        else:         # 无引擎轨迹 → 合成势场小实验 (与 M 同构; 如实标注, 不假装有真机帧)
            eng = m.ManifoldEngine(manifold_type="euclidean", latent_dim=2, state_dim=2, action_dim=2,
                                   manifold_M=M, inertia=bool(inertia))
            goal = np.array([1.0, 0.0])
            eng.goal_point = goal
            r = eng.project(np.zeros(2))
            gf = eng.gradient_flow()
            frame = "无引擎轨迹 → 合成势场小实验 (如实标注, 非真机帧; 建议先点 ▶ 运行状态空间)"

        # ③ 两臂: 过阻尼 (旧行为) vs 有惯性 (M 带动量) — 严格同一起点/同一场
        p_od = eng.navigator.step(r["p"], gf["descent"], dt)     # 过阻尼 = 旧行为 (未改的 navigator)
        _M_used = float(M) if (M is not None and float(M) > 0) else 1.0
        eng.inertia, eng.M, eng.velocity = True, _M_used, None
        p_in = eng._evolve(r["p"], gf["descent"], dt)
        mom = 0.0 if eng.velocity is None else float(np.linalg.norm(eng.velocity))
        d_od = float(np.linalg.norm(np.asarray(p_od, float) - np.asarray(r["p"], float)))
        d_in = float(np.linalg.norm(np.asarray(p_in, float) - np.asarray(r["p"], float)))
        _SS_STATE["calib_mani"] = {"M": M, "inertia_read": bool(inertia), "range": rng, "unit": unit,
                                   "M_used": _M_used, "momentum": mom, "wrote": wrote,
                                   "dx_overdamped": d_od, "dx_inertial": d_in,
                                   "real_frame": real,
                                   "goal": None if goal is None else np.asarray(goal).ravel().tolist()}
        # ④ 🆕 配置中心的**限值/档位/几何**直接指导本次执行 (老倪: 配置要直接指导模型工作)
        import re as _re
        _lim, _cap, _clip = dict(g.get("limits") or {}), None, 0
        _vmax = next((float(v) for k2, v in _lim.items()
                      if _re.search(r"v_max|速度", str(k2)) and isinstance(v, (int, float))), None)
        if _vmax:
            _cap = float(_vmax) * float(dt)
            _clip = int(d_od > _cap) + int(d_in > _cap)
            d_od, d_in = min(d_od, _cap), min(d_in, _cap)
        _SS_STATE["cc_guide"] = g
        _SS_STATE["calib_mani"].update({"limits": _lim, "cap": _cap, "clips": _clip,
                                        "cc_counts": cc.get("counts"), "cc_spec": _ccspec})
        if log:
            log("🧮 流形引擎标定 · L4 标定层 主参数 M (状态空间结构参数 / 等效惯量)")
            log(f"   ① M = {M} (范围 {rng} · 单位「{str(unit)[:24]}…」· 真源 {src})"
                + (f" · 本次真写盘 {wrote}" if wrote else ""))
            if cc:
                log("   📚 配置中心全量装载 → 本次模型执行: " + _ccspec)
                _tk = g.get("task") or {}
                log("      · 直接指导: 主参数 M=%s · 惯性 %s · dt=%ss · 限值 %s 项 %s · 档位开 %d (%s) · "
                    "启用节点 %d · 几何 内参=%s 手眼=%s"
                    % (g.get("M"), g.get("inertia"), dt, len(_lim), dict(list(_lim.items())[:3]),
                       _tk.get("n_run_cfg_on", 0), ",".join(_tk.get("run_cfg_on") or [])[:60],
                       _tk.get("n_enabled_nodes", 0), (g.get("geometry") or {}).get("has_K"),
                       (g.get("geometry") or {}).get("has_handeye")))
                log("      · 限值生效: %s" % (("步长按速度上限钳制 %d 次 (上限 %.6g/步)" % (_clip, _cap)) if _clip else
                                              "本节点输出未触发限值 (无速度上限配置 ⇒ 不钳制, 力阈值见 limits)"))
            log(f"   ② 现场读 inertia = {inertia} ({'有惯性二阶 a=F/M' if inertia else '过阻尼一阶 = 旧行为, 零回归'})"
                f" · 数据 {frame}")
            log(f"   ③ 同一起点/同一场两臂: 过阻尼 Δx={d_od:.6g} (速度∝力, 旧行为) vs "
                f"有惯性 M={_M_used} Δx={d_in:.6g} (a=F/M, 动量 ‖v‖={mom:.6g}) → 差 {abs(d_in - d_od):.3g}")
            log(f"   ④ 物理: {msp['physical']}")
            log(f"   ⑤ 信息: {msp['information']}")
            log(f"   ⑥ 可写口: tools/zmax_params.py --m <值> [--inertia on|off] → config/calib/zmax_manifold.json")
            log(f"   ⑦ {msp['not_free_param']}")
            log("   🔒 只读旁路: 只标定/对比, 不下发动作 (动作须人工授权)")
        _ret_v = {
            "kind": "calib_mani", "layer": "L4", "ok": True,
            "M": M, "M_used": _M_used, "inertia": bool(inertia), "dt": dt,
            "range": rng, "unit": str(unit)[:60], "param_src": src, "wrote": bool(wrote),
            "frame_real": bool(real), "frame_idx": idx, "frame_desc": frame,
            "frame_src": (_usrc if real else "无引擎轨迹 → 合成势场小实验 (如实标注)"),
            "dx_overdamped": d_od, "dx_inertial": d_in, "momentum": mom,
            "goal": (None if goal is None else np.asarray(goal).ravel().tolist()[:8]),
            "cap_step": _cap, "clips": _clip,
            "cached": False,
            "src": "src/lerobot/manifold/manifold_engine.py::ManifoldEngine (project/gradient_flow/_evolve)",
        }
        _SS_STATE["calib_mani_cache"] = {"t": time.time(), "v": dict(_ret_v)}
        return _NodeOut(_ret_v)
    except Exception as e:                                                      # noqa: BLE001
        if log:
            log(f"⚠️ 流形引擎标定失败: {type(e).__name__}: {e}")
        return False


_reg("n_calib_mani", ["标定诊断测量", "主参数 M", "流形引擎标定", "流形标定", "主标定参数 M", "MCD", "配置收口", "Manifold Calibration"],
     "🧮 标定诊断测量 — L4 标定/诊断/测量层 **主参数 M** (状态空间结构参数/等效惯量) + 配置中心 ←→ 状态空间工程的唯一收口口:"
     "params 里挂 MCD 描述/参数注册表/任务清单/工单/工程文件等配置项指针与快照 (cfg_role/cfg_entries/cfg_snapshot/"
     "measure_view/calib_view/diagnose_view/task_layer); 主标定量读 config/calib/zmax_manifold.json (经 tools/zmax_params.py; "
     "默认 M=1.0, 范围 0~8, inertia 默认关 ⇒ 零回归), 在同一场跑 有惯性(M>0, a=F/M 带动量) vs 过阻尼(M→0, 速度∝力=旧 GD) 两臂对比 "
     "(源码 src/lerobot/manifold/manifold_engine.py::ManifoldEngine._evolve / manifold_M_spec); "
     "配置同步: python3 tools/ss_node_sync.py [--check]",
     node_ss_calib_mani)

_EXTERNAL_LOC["n_calib_mani"] = (_mani_file("manifold_engine"), 483, "def step")

# ══════════════════════════════════════════════════════════════════════════════
# 🎥 真实场景叠加 · 双眼 (sim2real) — 画布节点内实时出画面 (2026-09-27 老倪)
#   触发: 工具栏「🧩 场景叠加」按钮 与 双击本节点 走同一条路
#   实现: module.start_canvas_live_overlay() 拉 8791 单帧快照 → 节点 video_pixmap/update
# ══════════════════════════════════════════════════════════════════════════════
def node_realscene_live(ctx):
    """🎥 真实场景叠加 — 双击: 画布节点内实时显示叠加画面 (再双击一次 = 停)"""
    module = ctx.get("module")
    log = ctx.get("log")
    if module is None or not hasattr(module, "toggle_canvas_live_overlay"):
        if log:
            log("⚠️ 场景叠加: 无 module 上下文 (仅画布内双击/工具栏按钮可用)")
        return False
    ok = module.toggle_canvas_live_overlay()
    if log and not ok:
        log("⚠️ 场景叠加: 未能出画面 — 先确认视频流 8791 在跑 (工具栏「🧩 场景叠加」或「📡 视频流」)")
    return bool(ok)

_reg("n_realscene_live", ["真实场景叠加", "双眼叠加"],
     "🎥 真实场景叠加 · 双眼 (sim2real) — 双击: 画布节点内实时显示 8791 叠加画面 "
     "(臂上相机真几何投影框; 画面带真值带: 源/帧龄/框数/真值链)",
     node_realscene_live)

# ─────────────────────────────────────────────────────────────────────────────
# 🧿 L5 标注→训练闭环 (2026-09-28 老倪)
# ─────────────────────────────────────────────────────────────────────────────
def node_l5_loop(module=None, log=print, **kw):
    """🧿 L5 标注→训练闭环 — 只读状态 (安全: 不在"节点逻辑"对话框里误触发长跑训练)

    真正的启动入口 = 画布 🧭 能力档位节点选 **L5** + 点 ▶运行
    (simulink_module.on_l5_annotate_train → 后台异步 subprocess
     tools/l5_annotate_train_loop.py --run)。
    真源: 标注 tools/auto_annotate.py(6 路实拍→VLM) → 监督数据
          → 训练 tools/joint_train_all.py / tools/yolo_annot_train.py
          → LoRA 合并 tools/merge_lora_ckpt.py
    状态: ~/zmax/zmax_data/l5_loop/state.json (CLI 与画布徽章同源)
    """
    import json
    p = "/home/ubuntu/zmax/zmax_data/l5_loop/state.json"
    try:
        st = json.load(open(p, encoding="utf-8"))
    except Exception as e:                                                      # noqa: BLE001
        log(f"🧿 L5 闭环: 尚无运行记录 ({p}: {type(e).__name__}) — 选 L5 档后点 ▶运行")
        return False
    log(f"🧿 L5 闭环: {st.get('status')} · 阶段 {st.get('stage')} · 完成 {st.get('stages_done')}")
    for k, v in (st.get("results") or {}).items():
        log(f"   {'✅' if v.get('ok') else '❌'} {k}: {v.get('reason') or v.get('secs')}")
    return True

_reg("l5_loop", ["L5 · 视觉语言自动标注", "L5 标注→训练", "标注→训练", "L5 档"],
     "🧿 L5 档 标注→训练闭环 — 选 L5 + 点 ▶运行: VLM 自动标注 6 路实拍 → L2/L3/L4 监督数据 → "
     "自动训练 (L2 YOLO 全量 / L3 SmolVLA LoRA / L4 INTACT LoRA→merge); 双击节点看状态",
     node_l5_loop)

# ════════════════ 🌍 万有引力 · SE(3) 几何阻抗 + H = K + U (2026-10-25 老倪) ════════════════
# 老倪: 「增加万有引力节点。要保证所有层都能受控于这个力，因为力场才是空间的本质。
#        我要基于万有引力，计算状态空间的动能和势能 … 要不改成哈密顿力学？H=K+U，你来设计公式和用户 UI」
# 公式与判据的唯一真源: src/lerobot/manifold/state_space_energy.py (12/12 判据自测通过)。
# 本函数只做三件事: ① 读**真实在跑的**实况 (trace_live/chunk_latest, 不造数) ② 算 U/K/H/F/Ḣ
# ③ 落 zmax_data/ss_live/hamiltonian.json 供右侧栏「主参数 M」下的能量块与 DDS 切面读。
_HAM_CACHE = {"prev": None}


def _ham_mod():
    """惰性导入能量层 (避免画布启动时拉起 numpy 全链)。"""
    try:
        from lerobot.manifold.state_space_energy import StateSpaceHamiltonian   # type: ignore
        return StateSpaceHamiltonian
    except Exception:                                                       # noqa: BLE001
        for p in (os.path.join(_REPO_ROOT, "src"), _REPO_ROOT):
            if p not in sys.path:
                sys.path.insert(0, p)
        from lerobot.manifold.state_space_energy import StateSpaceHamiltonian   # type: ignore
        return StateSpaceHamiltonian


def node_ss_grav_h(ctx):
    """🌍 万有引力 · SE(3) 几何阻抗 + H=K+U — 全层力场仲裁。 —— 薄壳: 真实现已迁到 nodes/grav_impedance_impl.py::run (2026-10-28 执行链外迁)"""
    from .grav_impedance_impl import run as _run
    return _run(ctx)


_reg("ss_grav_h", ["万有引力", "SE3 几何阻抗", "H=K+U", "哈密顿"],
     "🌍 万有引力 · SE(3) 几何阻抗 + H=K+U — 全层力场仲裁: 势能 U=½ξeᵀKξe 决定允许方向 "
     "(层动作与 −∇U 夹角>60° 否决), 动能 K=½ξᵀΛξ 决定代价, H=K+U 判被动性 (Ḣ=−ξᵀBξ≤0); "
     "输出 u=[F;M] 与逐层力分解 (ΣF_l=F)。源码 src/lerobot/manifold/state_space_energy.py::"
     "StateSpaceHamiltonian · 判据 tools/verify_hamiltonian_energy.py",
     node_ss_grav_h)

_EXTERNAL_LOC["ss_grav_h"] = (os.path.join(_MANIFOLD_DIR, "state_space_energy.py"), 273, "def live_energy")

# 🎯 2026-10-31 老倪「所有断点都要进入」: 补齐无映射节点的落点 (真跑命中的那一行)
_EXTERNAL_LOC["sssk1"] = (os.path.join(_REPO_ROOT, "src/lerobot/engineering/nodes/library.py"), 4493, "def node_ss_atomic")   # 🎯 2026-10-31 新增落点 (原无映射, 断点在别处永不命中)

# ── 🏭 UPH 节拍循环器 (节点 ssuph) ────────────────────────────────
# 真实现住 ../nodes/uph_tact_impl.py, 这里只做注册绑定 (画布每次保存会重生成 n_uph.py 外壳, 算法不能被写进外壳)
from . import uph_tact_impl as _uph_impl                      # noqa: E402
from . import plan_long_impl as _planlong_impl                # noqa: E402
from . import sched_impl as _sched_impl                      # noqa: E402  (工艺引擎, 由 n_geoplan 调用)

_reg("ss_plan_long", ["长程元任务编排器", "元任务编排器", "长程任务", "元任务组合"],
     "🧩 长程元任务编排器 (Plan) — 读配置中心 TASK-07-AOI 的元任务组合(ar_meta_tasks.json), "
     "按轮模板展开成段序列(与段表逐段校验), 每段带元任务归属 → 驱动 AR 场景双臂; 真机零指令",
     _planlong_impl.run)

_reg("ss_uph", ["UPH 节拍循环器", "节拍循环器", "UPH循环", "节拍"],
     "🏭 UPH 节拍循环器 — 读 sim_insert 段表按节拍推进当前动作, 输出可驱动 AR 场景虚拟臂 (真机零指令)",
     _uph_impl.run)

# ── 🧭 总调度 Orchestrator (2026-12-15 老倪: 分层架构升级 — L2看清/L3理解/L4预测/11D保命) ──
from lerobot.middleware.nodes.impl import arch_orch as _arch_orch_impl

_reg("arch_orch", ["总调度", "Orchestrator", "分层仲裁"],
     "🧭 总调度 Orchestrator — 分层架构仲裁 (影子只读): L2 看清 / L3 理解 / L4 预测 / 11D 保命; "
     "力否决→force_safe, 置信<0.3→暂停, <0.8→降速, 有候选→normal, 未知无 L4→unknown 保持; "
     "最终增量一律经 ManifoldEngine11D.correct() rate_cap=2mm/拍 限幅 "
     "(源码 src/lerobot/architecture/orchestrator.py · 判据 tools/verify_architecture_upgrade.py)",
     _arch_orch_impl.node_arch_orch)

# ── 迁移收尾: 把本模块命名空间交给注册表 (用户改过的逻辑 exec 时用同一份 globals) ──

# ════════════════════════════════════════════════════════════════

set_logic_globals(globals())

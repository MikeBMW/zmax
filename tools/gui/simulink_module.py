#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Z-MAX Simulink 模式 · GUI 控制台引擎
对标 Simulink 交互: 0帧起手 → 模块库拖拽 → 连线 → 双击参数 → 运行/单步/停止
与 Web comfyui.html 共用 simulink-spec.md v1.0 节点规范 (JSON 完全一致)
"""
import json, math, random, re, time, os, sys, glob, tempfile


def _proc_cmdlines():
    """扫描 /proc 里的命令行(纯 Python, 无子进程, 约 1~3ms)。

    UI 线程禁止 spawn 子进程做"检测类"工作: `pgrep`/`du` 这类调用一旦卡住,
    整个 Qt 事件循环就冻住(2026-11-14 实测: 点一下节点菜单整窗卡死, 元凶是同步 subprocess)。
    """
    out = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % d, "rb") as fh:
                cl = fh.read().replace(b"\x00", b" ").decode("utf8", "ignore")
        except OSError:
            continue
        if cl:
            out.append((int(d), cl))
    return out


_PROC_CACHE = {}


def _has_proc(keyword, ttl=5.0):
    """进程存在性查询 —— **永不阻塞 UI**: 命中缓存直接返回, 过期则由后台线程刷新。

    实测: 全 /proc 扫 287 进程 ≈ 17ms, 放在点击路径上仍是可感的卡顿; 所以这里只做缓存读,
    真正的扫描交给 daemon 线程(每 ttl 秒最多一轮, 同一关键词不排队)。
    """
    now = time.time()
    ent = _PROC_CACHE.get(keyword)
    stale = (ent is None) or (now - ent[0] > ttl)
    if stale and not _PROC_CACHE.get("_busy_" + keyword):
        _PROC_CACHE["_busy_" + keyword] = True

        def _refresh():
            try:
                _me = os.getpid()
                _v = any(keyword in c for _p, c in _proc_cmdlines() if _p != _me)
                _PROC_CACHE[keyword] = (time.time(), _v)
            except Exception:                                              # noqa: BLE001
                pass
            finally:
                _PROC_CACHE["_busy_" + keyword] = False
        try:
            import threading as _th
            _th.Thread(target=_refresh, name="procscan", daemon=True).start()
        except Exception:                                                  # noqa: BLE001
            _refresh()
    return bool(ent[1]) if ent else False
from PyQt5.QtCore import (Qt, QRectF, QPointF, QTimer, pyqtSignal, QLineF, QThread,
                        QMimeData, QByteArray, QObject, QEvent)   # 📚 模块库拖拽 (2026-10-09)
from PyQt5.QtGui import QDrag                     # 📚 模块库拖拽
from PyQt5.QtGui import (QPainter, QPainterPath, QPainterPathStroker, QColor, QPen, QBrush, QFont,
                         QPixmap, QTransform,  # 🐛 2026-08-18: 画布内嵌视频帧需要 (原只在 play_mlp_rollout 局部 import → _mlp_show NameError 静默)
                         QPolygonF, QLinearGradient, QRadialGradient, QKeySequence,
                         QFontMetrics)  # 🎨 2026-09-29: "短显示名" 度量用 (模块级, 不再每处局部 import)
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QGraphicsView,
                             QGraphicsScene, QGraphicsItem, QGraphicsObject,
                             QLabel, QPushButton, QToolButton, QFrame, QSpinBox,
                             QDoubleSpinBox, QComboBox, QLineEdit, QDialog,
                             QFormLayout, QTextEdit, QPlainTextEdit, QScrollArea, QMenu,
                             QMessageBox, QSplitter, QDialogButtonBox, QCheckBox,
                             QMdiArea, QMdiSubWindow)

# 🆕 节点逻辑库 (node_logic.py — 每个节点背后的可编辑逻辑, ✏️ 可修改区)
_GUI_DIR = os.path.dirname(os.path.abspath(__file__))
if _GUI_DIR not in sys.path:
    sys.path.insert(0, _GUI_DIR)
import node_logic
from data_locate import data_dir as _data_dir   # data/ 分区定位 (2026-10-09)
from node_logic_dialog import NodeLogicDialog


def _zmax_sane_env():
    """给"控制台自己拉起的子进程"(浏览器等)一份**能跑 snap 的环境**。

    🔴 2026-09-27 定因(实测复现, 不是猜): 本机 chromium 是 **snap**, 它必须能通过会话 D-Bus 找 snapd。
       控制台若带着 `DBUS_SESSION_BUS_ADDRESS=disabled:` 起(从终端/服务里启动时常见),
       chromium 会打印 "<...scope> is not a snap cgroup for tag snap.chromium.chromium" 然后
       **静默退出(exit 1, 一个窗口都没有)** —— 老倪看到的"点了场景叠加什么都没打开"就是它。
    同机同 profile 对照:
       DBUS=disabled:                    → 退出码 1, 窗口 0 个
       DBUS=unix:path=/run/user/1000/bus → 浏览器在跑(超时未退出), 窗口正常
    """
    env = dict(os.environ)
    uid = os.getuid()
    cur = env.get("DBUS_SESSION_BUS_ADDRESS", "")
    if (not cur) or cur.startswith("disabled"):
        _bus = "/run/user/%d/bus" % uid
        if os.path.exists(_bus):
            env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + _bus
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % uid)
    env.setdefault("DISPLAY", ":0")
    if not env.get("XAUTHORITY"):
        for _c in ("/run/user/%d/gdm/Xauthority" % uid,
                   os.path.join(os.path.expanduser("~"), ".Xauthority")):
            if os.path.exists(_c):
                env["XAUTHORITY"] = _c
                break
    return env


import os as _os_mod
import nowin  # noqa: F401  全局静默守卫: 画布节点起 cmd 时不许闪黑窗
import time
import concurrent.futures as _cfutures   # 🐛 2026-09-09: 真实化单线程池 (env 渲染线程亲和)
_ECS_PW_SM = _os_mod.environ.get("ZMAX_ECS_PW", "")  # ECS 密码 (不入库)


def _ecs_pw_from_secrets():
    """保障: 从 zmax_data/secrets/zmax.env 读 ZMAX_ECS_PW。
    2026-10-10: 仓库为 public, 代码内不再保留任何明文口令 (原保障明文已删)。"""
    try:
        _root = _os_mod.path.dirname(_os_mod.path.dirname(_os_mod.path.dirname(_os_mod.path.abspath(__file__))))
        _f = _os_mod.path.join(_root, "zmax_data", "secrets", "zmax.env")
        if _os_mod.path.isfile(_f):
            for _l in open(_f, encoding="utf-8", errors="ignore"):
                _l = _l.strip()
                if _l.startswith("ZMAX_ECS_PW"):
                    return _l.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return ""

# 🐛 2026-09-09: 真实化引擎单线程池 — mujoco renderer 绑定创建线程 (metaworld env 进程级
#   单例 _ENV 跨轮复用): 每轮新建 worker 线程渲染 → 黑帧 → YOLO 0% 检出实锤 (probe 复现:
#   thread-A 100% → thread-B 复用同 env 0%; glfw/egl 同)。单线程池 = env 首建线程 = 永久渲染线程。
_REAL_SIM_EXECUTOR = _cfutures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="real-sim")

# ── R1 真实视觉的能力闸 (2026-10-08) ────────────────────────────────────────────
# 症状: Windows/macOS 桌面包点 ▶运行 (真实化) → `⚠️ 真实化运行失败: No module named
#   'ultralytics' ← 底层: ModuleNotFoundError` (整轮不出结果)。
# 根因: 桌面包**按设计**不内置 ultralytics (它拖 torch, 包体积会到 GB 级 —
#   `pyqt5-distribution` 的打包口径), 而 L2/L3 档默认开 R1 视觉 (SS_L2_YOLO≠0) ⇒
#   构造 RealStateSpaceSim(vision=True) 时 import 失败, 整轮挂掉。
# 修法: 开跑前探一次能力 — 缺 ultralytics/torch 就把 R1 自动关掉 (退回 R0 真值 +
#   解析前馈, 与显式 SS_L2_YOLO=0 同一条路径), 并把原因打给用户, **不整轮失败**。
# 口径: 只"降级并说明", 绝不假装 R1 跑过 (诚实红线)。
_R1_VISION_CAP = None


def r1_vision_capability():
    """当前解释器能否真跑 R1 视觉检测 (ultralytics + torch)。返回 (ok: bool, why: str)。

    用 find_spec 探测 (不触发 import — ultralytics 首次 import 要数秒); 结果进程内缓存。
    PyInstaller 冻结包同样适用 (frozen importer 支持 find_spec): 没打进包 = None。
    """
    global _R1_VISION_CAP
    if _R1_VISION_CAP is None:
        import importlib.util as _ilu
        _miss = []
        for _m in ("ultralytics", "torch"):
            try:
                if _ilu.find_spec(_m) is None:
                    _miss.append(_m)
            except Exception:                                    # noqa: BLE001
                _miss.append(_m)
        if _miss:
            _R1_VISION_CAP = (False, "当前 Python 环境缺 " + "/".join(_miss) +
                              " (Windows/macOS 桌面包按设计不内置: ultralytics 会拖 "
                              "torch, 包体积到 GB 级)")
        else:
            _R1_VISION_CAP = (True, "ultralytics + torch 就位")
    return _R1_VISION_CAP


def resolve_r1_vision(want: bool, cap_ok: bool):
    """能力闸 adjudication (纯函数, 可单测)。返回 (vision: bool, note: str|None)。

    want=False  → 本来就没开, 无话可说 (note=None, 零噪音)
    want=True ∧ cap_ok  → 照开 (note=None)
    want=True ∧ ¬cap_ok → 关掉 + 给出可读说明 (调用方负责打日志)
    """
    if not want:
        return False, None
    if cap_ok:
        return True, None
    return False, ("⚠️ R1 真实视觉 (每步 metaworld 渲染 → YOLO detect_3d) 在本环境不可用 "
                   "→ 本轮自动退回 R0 真值 + 解析前馈 (与 SS_L2_YOLO=0 同一路径)。")


# ════════════════════════════════════════════════════════════════
# 规范常量 (与 simulink-spec.md / web comfyui.html 完全一致)
# ════════════════════════════════════════════════════════════════
NODE_TYPES = {
    "condition": {"cn": "条件", "color": "#a371f7"},
    "data":      {"cn": "数据", "color": "#58a6ff"},  # 📊 数据节点 (2026-08-09: 数据集/采集/回传)
    "model":     {"cn": "模型", "color": "#58a6ff"},
    "action":    {"cn": "动作", "color": "#00d4aa"},
    "system":    {"cn": "系统", "color": "#d4a800"},
    "hardware":  {"cn": "硬件", "color": "#ff4444"},
    "switch":    {"cn": "路由", "color": "#f0a030"},  # Simulink Switch 块: 数据源选择
    "train_gate": {"cn": "训练开关", "color": "#3fb950"},  # ☑ 训练使能开关 (2026-08-05 老倪: checkbox 打勾=训练)
    "mode_switch": {"cn": "模式开关", "color": "#3fb950"},  # 🔀 训练/推理模式开关 (2026-08-19 老倪: 数据层运行模式)
    "yolo_gate":  {"cn": "YOLO开关", "color": "#d4a800"},  # 🎯 YOLO 感知开关 (2026-08-06 老倪: state 输入 switch, 默认开=39D)
    "coord_overlay": {"cn": "坐标叠加", "color": "#58a6ff"},  # 🧩 结构条件 (2026-08-08 老倪: 坐标逻辑主线, 图像背景)
    "row_bg":    {"cn": "背景行", "color": "#3a3f4b"},   # 🎨 Model Zoo: 整行彩色背景 + 左侧大字模型名 (可编辑/改名/改色)
    "pdf_report": {"cn": "PDF报告", "color": "#1f6feb"}, # 📄 Model Zoo技术选型报告生成 (2026-08-05 老倪)
    "skill":     {"cn": "原子技能", "color": "#00d4aa"},  # 🧩 原子技能 (2026-08-09 老倪: W²-VLA Token — 拖入画布→连结构条件→SYS1→action)
    "scene":     {"cn": "场景", "color": "#ff9f43"},     # 🏭 场景 (2026-08-09 老倪: 插拔/搬运/光学检测 — 点击打开 ECS 链接 + 建场景节点链)
    # 🤖 2026-09-12 老倪: INTACT 标准机器人 (数据源层) + 机器人切换节点
    "intact_robot": {"cn": "INTACT机器人", "color": "#00b4d8"},
    "robot_switch": {"cn": "机器人切换", "color": "#f0a030"},
}
COLORS = {t: v["color"] for t, v in NODE_TYPES.items()}
# 🔀 运行模式 (数据层, 2026-09-18 老倪三态): 📷 推理 rollout / 🚀 训练(仿真 metaworld) /
#    🎯 真机数据 L2 训练 (边干边学闭环: 真机帧采集+自动标注 → 训练 → 同口径对照 → 有提升才上在役)
MODE_ORDER = ("infer", "train", "real_l2")
MODE_LABEL = {"infer": "📷 推理", "train": "🚀 训练", "real_l2": "🎯 真机数据 L2 训练"}
MODE_COLOR = {"infer": "#58a6ff", "train": "#3fb950", "real_l2": "#d29922"}
MODE_TRAIN_FAMILY = ("train", "real_l2")          # 这两个模式下训练类节点激活 / 推理类节点灰显
# 🔍 2026-08-25 老倪: "画布的方框有些小, 方框里面的字太挤, 重新排布一下"
#   实测 (tools/probe_canvas_nodes.py): 状态空间 22 节点全是 240x84, 最长名字需要 204px
#   而可用宽只有 204px (w-36) → 零余量, 两行硬塞; 横向已有节点紧贴 (间隙 0px),
#   纵向行距 190~280px 却只放 84px 高的框 (大量浪费) →
#   放大到 280x110 + 每行按新宽度自动重排拉开间距 (_relayout_row_gaps)。
DH = 110  # 节点高度 (84→110: 标题最多三行 + 上下留白)
DW = 280  # 节点默认宽度 (240→280: 可用宽 204→228, 字不再贴徽章)
# 🎨 2026-09-12 老倪: 「整个状态空间的节点 UI 统一优化 (字号/字数/不挤不裁)」——
#   实测根因: 所有节点文字都写 QFont("Arial", ...), 而本机 Arial **不存在** → Qt 解析成
#   Liberation Sans (只有西文字形) → 中文逐字回退到别的字体 ⇒ 同一行里中西文粗细/行高不一致,
#   加上标题 9→8→7 逐节点自适应降字号 ⇒ 观感"大小不一/挤/显示不全"。
#   统一规格 (全画布一致, 不再逐节点变): 统一字体族 + 固定字号 + 固定行数 + 超出省略号(+悬停显示全名)
NODE_FONT = "Noto Sans CJK SC"   # 统一字体族 (实测本机可用, 中英度量一致; 缺则 Qt 回退系统默认)
# 🔴🔴 2026-09-29 老倪「这些框里面的字体，还是没有显示完全，只能看到一半」的**真根因**:
#   本机桌面 Xft.dpi = **192** (2x), 而画布节点的排版常量是按"1x 字形"设计的
#   (标题行 20px、副行 16px、能力档位 radio 格 48px、状态行 16/18px 步进…)。
#   `QFont(族, pt)` 是按**屏幕 DPI** 渲染的 ⇒ 现场字形是设计值的 ~1.93 倍 ⇒ 行与行互相叠住、
#   末字被框边切掉 = 用户看到的"只有一半"。
#   而我的离屏取证跑在 offscreen 平台 (不读 Xft.dpi → 默认 96dpi, 1x) ⇒ 每次都"全部通过" ——
#   这正是前两版改了文字仍然"看不清"的原因 (审计口径 ≠ 现场口径)。
#   修法: 节点文字一律用 **像素字号** `setPixelSize` (与 DPI 无关, 任何桌面/打包版一致),
#   排版常量按 13px/12px (≈10pt/9pt @96dpi) 设计 —— 现场 = 离屏 = 审计口径。
NODE_TITLE_PX = 13               # 标题字号 (像素) — 由 NODE_PX_SCALE 统一缩放
NODE_SUB_PX = 12                 # 次要文字字号 (像素)
NODE_PX_SCALE = float(os.environ.get("ZMAX_NODE_PX_SCALE", "1.15") or 1.15)   # 全局倍率 (审计试算用)
#   1.15 = 实测"最大且仍然放得下"的倍率 (1.30 起出现文字互压, 1.45 起越框) —— 用审计脚本扫出来的, 不是拍的
NODE_MONO_FONT = "DejaVu Sans Mono"    # 参数值等宽字体 (本机 Arial/Consolas 都不存在 → 原写法会回退)
NODE_TITLE_PT = 10               # 🎨 2026-09-29: 标题固定 10pt Bold (9→10; 配合下方"短显示名"后
                                 #   单行放得下, 比原来"9pt 挤两行"更清楚 — 老倪: 字少+完整+不遮挡)
NODE_SUB_PT = 9                  # 次要文字固定 9pt (8→9)
NODE_PAD_L = 14                  # 标题左内边距
NODE_PAD_R = 56                  # 标题右内边距 (给状态徽章留位)
NODE_TITLE_LINES = 2             # 标题最多两行 (超出 → 最后一行省略号, 悬停看全名)
# 🎨 2026-09-29 (v5.16.6) 老倪: 「VEH.5.031 怎么只是剩下 L4, 其它的描述呢? 不要这么简化, 要完整表达
#   这个节点的核心功能, 控制在 10 个字以内, 5~10 个字。全局优化一下节点信息表达的文字」——
#   上一版按分隔符**从前往后取前缀** ⇒ 遇到「🏆 L4 · 工作安全 + 物理世界导航 (记忆: 前额叶)」就砍成
#   「L4」(只剩层号; 层号是分类不是功能) = 过度简化。本版改成**有字数预算的表达**:
#     · 预算 = **10 字**, 计法: 每个中文字算 1 字, 每个西文/数字词(Transformer/ACT/43D)算 1 字
#       (技术名词不该按字母数罚 → "Transformer Encoder" 算 2 字, 保留原样最完整);
#     · 优先级 (信息量从多到少): 原名 ≤10 字 ⇒ **原样保留(连括号一起)** → 去括号补充 ⇒ 保留 →
#       人工短名表 NODE_CORE_LABELS (权威: 5~10 字说清核心功能) → 按词裁剪 (≥5 字, 绝不停在 1 个层号上);
#     · 图标(emoji/①②/... )不算字数, 自动接在标签前面;
#     · 数据里 node["name"] 一个字都不改 (节点 id/连线/引擎映射/审计零回归), 全名进 tooltip;
#     · 框宽按**最终标签**自适应 (autofit_node_size) ⇒ 短标签单行放得下, 不再折两行挤在一起。
NODE_LABEL_MAX_CHARS = 10        # 节点标签字数预算 (中文字 1 字 + 西文词 1 字)
NODE_LABEL_MIN_CHARS = 5         # 裁剪时的下限 (低于此值继续补词, 避免"只剩 L4")
NODE_LABEL_MAX_PX = 340          # 单行标签像素上限 (仅作最终的省略号保障) — 2026-09-29 随字号倍率
                                 #   1.15 同步放大 (300→340): 像素字号长大 15%, 预算不同步就会误判"超宽"
# 人工短名表: (命中正则, 短标签) —— 只在"原名/去括号名都超预算"时才用, 越具体的排前面。
# 标签里**不写图标** (图标由原名字自动带过来), 长度按上面的算法都 ≤10 字。
NODE_CORE_LABELS = (
    (r"视觉语言自动标注", "L5 视觉自动标注"),
    (r"(阶段专家|元数据)\s*MOE", "元数据MOE门控路由"),
    (r"环境渲染图像源", "插拔环境渲染图像源"),
    (r"INTACT\s*插拔策略", "INTACT 插拔策略"),
    (r"INTACT.*(工作安全|物理世界导航)", "INTACT 安全导航"),
    (r"(工作安全|物理世界导航).*记忆|前额叶", "L4 工作安全导航"),
    (r"工作安全.*物理世界导航|物理世界导航", "L4 工作安全导航"),
    (r"Z-MAX\s*引擎.*真物理|光模块插拔真物理", "光模块插拔真物理"),
    (r"视觉语言大模型|场景理解.*Qwen", "视觉大模型场景理解"),
    (r"DeepSeek-V4-Flash", "L5 DeepSeek 视觉"),
    (r"DeepSeek-VL", "大模型场景理解"),
    (r"SU\(2\)", "SU(2) 状态空间"),
    (r"能力档位", "能力档位 L2/L3/L4"),
    (r"流形引擎\s*标定|主参数\s*M", "流形引擎标定"),
    (r"流形引擎", "流形引擎 编码导航"),
    (r"总装机记忆|势场联络", "势场联络 意图生成"),
    (r"总装记忆中枢", "总装记忆中枢"),
    (r"旁路实时可视化", "旁路实时可视化"),
    (r"Z700\s*真机信号", "Z700 真机信号"),
    (r"板坐标系定位", "板坐标系定位"),
    (r"工程记忆", "工程记忆库"),
    (r"Web\s*智能体桥", "Web 智能体桥"),
    (r"HIL\s*人机在环", "HIL 人机在环"),
    (r"MoveIt\s*运动规划", "MoveIt 运动规划"),
    (r"真实场景叠加", "真实场景叠加"),
    (r"插拔渲染视频", "插拔渲染视频"),
    (r"意图丛", "意图丛 四槽语法"),
    (r"跨层连接", "跨层记忆图谱"),
    (r"意图直读", "意图直读"),
    (r"技能词典", "技能词典 动作基"),
    (r"肌肉记忆技能库", "L2 肌肉记忆库"),
    (r"肌肉记忆操作", "L2 肌肉记忆操作"),
    (r"长程序列规划器", "L3 长程规划器"),
    (r"长程序列规划", "L3 长程序列规划"),
    (r"技能序列编排", "L3 技能序列编排"),
    (r"接触流形", "接触流形 导航"),
    (r"性能流形", "性能流形 代价"),
    (r"标定层\s*·\s*引力", "标定层 力场动作"),
    (r"流形专家预测器", "流形专家预测器"),
    (r"流形专家层", "流形专家层"),
    (r"Feature\s*功能清单", "能力功能清单"),
    (r"前馈激活直方图", "前馈激活直方图"),
    (r"异常推理器", "异常推理器"),
    (r"INTACT\s*LoRA", "L4 LoRA 微调"),
    (r"SmolVLA\s*LoRA", "L3 LoRA 微调"),
)
# 🟡🟢🔴 画布顶部通栏状态横幅 (L5 闭环进度) — 2026-09-28 老倪: 节点小字读不出来 ⇒ 通栏大字
BANNER_FONT_FAMILY = "Noto Sans CJK SC"
BANNER_FONT_PT = 15              # 15pt Bold (比状态栏 11pt 大一档, 画布顶部一眼可读)

# 🎨 2026-09-29 老倪「没有横向拖动的拖动条」: 画布 view 的横/纵滚动条加粗 (16px) + 高对比 (蓝),
#   一眼看得见、鼠标抓得住 (原来 8px 暗灰手柄几乎看不出是能拖的条)。
CANVAS_SCROLLBAR_QSS = """
QScrollBar:vertical { background:#161b22; width:16px; margin:0; border:none; }
QScrollBar::handle:vertical { background:#4d8fdb; border-radius:6px; min-height:30px; }
QScrollBar::handle:vertical:hover { background:#58a6ff; }
QScrollBar:horizontal { background:#161b22; height:16px; margin:0; border:none; }
QScrollBar::handle:horizontal { background:#4d8fdb; border-radius:6px; min-width:30px; }
QScrollBar::handle:horizontal:hover { background:#58a6ff; }
QScrollBar::add-line, QScrollBar::sub-line { width:0; height:0; background:transparent; }
QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
"""


def _node_font(pt, bold=False):
    """统一节点字体: 族名固定 + **像素字号** (与屏幕 DPI 无关 — 修 "现场字比框大一倍" 的根因)。

    `pt` 是"设计点值" (10=标题 / 9=次要), 内部换算成像素 (×4/3) 再乘 NODE_PX_SCALE;
    用 setPixelSize 后, Xft.dpi=192 的桌面与离屏审计渲染出的字形**完全一致**。
    """
    f = QFont(NODE_FONT)
    f.setPixelSize(max(8, int(round(float(pt) * 4.0 / 3.0 * NODE_PX_SCALE))))
    f.setBold(bool(bold))
    return f



_CODE_CACHE = {"mtime": None, "map": {}}


def _node_code(name):
    """节点名 → VEH.5.xx 编号 (唯一依据 = 画布 exec.order/names; 带 mtime 缓存)"""
    try:
        _p = os.path.join(_repo_root_path(),
                          "data/database/zmax/sources/canvas/state_space_obs.json")
        _m = os.path.getmtime(_p)
        if _CODE_CACHE.get("mtime") != _m:
            _d = json.load(open(_p, encoding="utf-8"))
            _ex = _d.get("exec") or {}
            _ids = _ex.get("order") or []
            _nms = _ex.get("names") or []
            _CODE_CACHE["map"] = {nm: i for i, nm in zip(_ids, _nms)}
            _CODE_CACHE["mtime"] = _m
        return _CODE_CACHE["map"].get(name, "")
    except Exception:
        return ""

def _node_mono(pt, bold=False):
    """参数值/日志用的等宽字体 (同样用像素字号; 本机没有 Arial/Consolas, 用 DejaVu Sans Mono)。"""
    f = QFont(NODE_MONO_FONT)
    f.setStyleHint(QFont.Monospace)
    f.setPixelSize(max(8, int(round(float(pt) * 4.0 / 3.0 * NODE_PX_SCALE))))
    f.setBold(bool(bold))
    return f


def _fit_text(painter, rect, text, flags):
    """🎨 2026-09-29 老倪「VEH.5.006 / 能力档位 框里字体只能看到一半」的通用收口:

    **动态文本** (运行状态行、参数值、路径、日志行…) 一律先按目标矩形宽度做省略, 再画。
    病根: `drawText(QRectF(...), flags, tx)` 的矩形只决定对齐/折行, **不裁剪** —— 运行期
    状态串 (最多 64 字 ≈ 850px) 塞进 406px 的框里时会直接画到框外/压到邻居上, 现场就是
    "字只显示了一半"。字面量文本由 `node_text_audit.py` 静态兜住, 动态文本走这里。
    返回实际画上去的字符串 (便于测试断言)。
    """
    try:
        _t = str(text)
        # 🐛 宽度必须 int: PyQt 的 QFontMetrics.elidedText(float) 会抛 TypeError,
        #   被 except 吞掉 → 静默退回"不省略"(=原样画到框外)。本文件 356 行记过同一个坑。
        _w = int(max(24, float(rect.width()) - 2))
        _t = painter.fontMetrics().elidedText(_t, Qt.ElideRight, _w)
    except Exception:
        _t = str(text)
    painter.drawText(rect, flags, _t)
    return _t


_BRACKET_RE = re.compile(r"(?<![A-Za-z0-9])[（(【\[〔][^（()）【】\[\]〔〕]{0,80}[）)】\]〕]")
_LABEL_SEPS = ("·", "→", "|", "：", ":")


def _strip_brackets(text, rounds=4):
    """去掉括号里的补充说明 (（…）(…)【…】[…]〔…〕) — 反复删到稳定 (含多组/嵌套)。"""
    s = str(text or "")
    for _ in range(rounds):
        new = _BRACKET_RE.sub("", s)
        if new == s:
            break
        s = new
    return re.sub(r"\s{2,}", " ", s).strip().strip("·-—、,， ").strip()


_ICON_RE = re.compile(r"^([\U0001F000-\U0001FAFF\u2190-\u2BFF\u2460-\u24FF\u2600-\u27BF]+)\s*")
_TOKEN_SEP_RE = re.compile(r"\s*(?:·|→|←|\||｜|/|：|:|,|，|、|;|；|&|\+|\-|—|–)\s*")


def _split_icon(name):
    """拆出名字开头的图标 (emoji / ① / ◉ / ⚙ …) —— 图标不计入字数预算, 原样保留。"""
    s = re.sub(r"[\uFE0F\u200d]", "", str(name or "")).strip()
    m = _ICON_RE.match(s)
    if m:
        return m.group(1), s[m.end():].strip()
    return "", s


def _label_cost(s):
    """字数成本: 每个中文字 1 字 · 每个西文/数字词 1 字 (Transformer/ACT/43D 各算 1 字)。"""
    s = str(s or "")
    cjk = len(re.findall(r"[\u3400-\u9fff]", s))
    words = len(re.findall(r"[A-Za-z0-9][A-Za-z0-9\.\-\+_/]*", s))
    return cjk + words


def _label_segments(s):
    """按分隔符 + 中西文边界切词 —— 裁剪时以"词"为单位, 不切半个技术名词。"""
    s = _TOKEN_SEP_RE.sub(" ", str(s or ""))
    s = re.sub(r"(?<=[A-Za-z0-9])(?=[\u3400-\u9fff])", " ", s)
    s = re.sub(r"(?<=[\u3400-\u9fff])(?=[A-Za-z0-9])", " ", s)
    return [t for t in re.split(r"\s+", s.strip()) if t]


def _trim_label(s, budget=NODE_LABEL_MAX_CHARS, floor=NODE_LABEL_MIN_CHARS):
    """按词裁剪到 ≤budget 字; 达不到 floor 就继续补词 (绝不只剩 "L4" 这种层号)。
    单个词就超预算时按字符保障裁 (中文长词), 至少 floor 字。"""
    segs = _label_segments(s)
    out = ""
    for seg in segs:
        trial = (out + " " + seg).strip()
        if _label_cost(trial) > budget and _label_cost(out) >= floor:
            break
        out = trial
        if _label_cost(out) >= budget:
            break
    if not out or _label_cost(out) > budget:
        out = ""
        for ch in str(s):
            if _label_cost(out + ch) > budget and _label_cost(out) >= floor:
                break
            out += ch
    out = re.sub(r"\s{2,}", " ", out).strip().strip("·-—、,，+/| ")
    # 保障: 结果只剩层号 (L1~L5) 或 1 个字 ⇒ 从剩余词里再补 (宁可 2 行也不给无意义标签)
    if _label_cost(out) <= 2 and segs:
        for seg in segs:
            if seg not in out and _label_cost(out + " " + seg) <= budget:
                out = (out + " " + seg).strip()
                if _label_cost(out) >= floor:
                    break
    return out or str(s)


def node_display_name(name, max_px=None):
    """🎨 2026-09-29 v5.16.6: 画进节点框里的**标签** —— 5~10 字, 说清核心功能, 不退化。

    预算 = NODE_LABEL_MAX_CHARS(10) 字 (中文字 1 字 · 西文词 1 字); 图标不计字数。
    取值优先级 (信息量从多到少, 一旦命中就返回):
      ① 原名 ≤10 字  ⇒ **原样保留**(连括号补充一起, 最完整)
      ② 去括号补充 ≤10 字 ⇒ 保留
      ③ 人工短名表 NODE_CORE_LABELS (5~10 字, 说清核心功能)
      ④ 按词裁剪 (≥5 字, 绝不只剩层号 L2/L3/L4)
    max_px=None (状态空间**色带**调用) ⇒ 只去括号, 不压字数 —— 色带名字区很宽, 老倪要它完整。
    """
    s = str(name or "").strip()
    if not s:
        return s
    icon, body = _split_icon(s)
    if not body:
        return icon or s

    def _join(t):
        return (icon + " " + t).strip() if icon else t

    if max_px is None:                     # 色带: 保完整
        return _join(_strip_brackets(body) or body)
    # 单行像素预算: 标签宽 ≤ max_px 才能保证 autofit 后**一行放得下**(不折行/不遮挡)
    try:
        fm = QFontMetrics(_node_font(NODE_TITLE_PT, True))
        px_cap = int(max_px)
    except Exception:
        fm, px_cap = None, 0

    def _fit(t):
        if not t:
            return False
        if fm is not None and fm.horizontalAdvance(t) > px_cap:
            return False
        return True
    # ① 原样 (连括号) —— 字数够少 且 一行放得下
    if _label_cost(body) <= NODE_LABEL_MAX_CHARS and _fit(body):
        return _join(body)
    # ② 去括号补充 (要求 ≥5 字 —— 太短说明"功能"被括号带走了, 就走下面的表/裁剪)
    stripped = _strip_brackets(body)
    if (stripped and NODE_LABEL_MIN_CHARS <= _label_cost(stripped) <= NODE_LABEL_MAX_CHARS
            and _fit(stripped)):
        return _join(stripped)
    # ③ 人工短名表 (有表就用表; 表项都按 5~10 字设计过)
    for pat, lab in NODE_CORE_LABELS:
        if re.search(pat, body):
            return _join(lab)
    # ④ 按词裁剪 (从信息更多的那个版本裁)
    src = stripped if (stripped and _label_cost(stripped) >= NODE_LABEL_MIN_CHARS) else body
    return _join(_trim_label(src))


def _wrap_title(text, fm, avail, max_lines=NODE_TITLE_LINES):
    """标题统一折行: 先按空格/·/()/符号断词, 再按字符填; 超出 max_lines →
    返回 (lines, True) 由调用方给最后一行加省略号 (不再静默裁掉尾部字)。
    返回值: (lines: list[str], truncated: bool)
    """
    text = str(text or "")
    # 🐛 2026-09-13 崩溃修复: QFontMetrics.elidedText 宽度**必须 int** —
    #   背景行 paint 里 avail_w 是 float (max(80.0, float(...))) → 标题需要省略号时
    #   抛 TypeError: argument 3 has unexpected type 'float' → paint() 内异常 → Qt
    #   Fatal Python error: Aborted 整个 GUI 直接崩 (实测: 新增长标题 L4 背景行触发)
    avail = int(avail)
    if avail <= 20 or not text:
        return [text], False
    if fm.horizontalAdvance(text) <= avail:
        return [text], False
    parts = (text.replace("·", " · ").replace("(", " ( ").replace(")", " ) ")
                 .replace("+", " + ").replace("-", " - ").replace("/", " / ")
                 .replace("：", " ： ").replace("，", " ， ")).split()
    lines, cur = [], ""
    for pt in (parts or [text]):
        trial = (cur + " " + pt).strip()
        if fm.horizontalAdvance(trial) <= avail or not cur:
            cur = trial
            continue
        lines.append(cur)
        cur = pt
        if len(lines) >= max_lines:
            break
    if cur:
        lines.append(cur)
    if len(lines) <= max_lines and all(fm.horizontalAdvance(x) <= avail for x in lines):
        return lines, False
    # 按字符重排 (中文无空格) — 仍然只保留 max_lines 行
    lines, cur = [], ""
    for ch in text:
        if fm.horizontalAdvance(cur + ch) <= avail or not cur:
            cur += ch
        else:
            lines.append(cur)
            cur = ch
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    truncated = "".join(lines) != text
    if truncated:
        last = fm.elidedText(text[len("".join(lines[:-1])):], Qt.ElideRight,
                             avail) if lines else fm.elidedText(text, Qt.ElideRight, avail)
        lines = lines[:-1] + [last] if lines else [last]
    return lines[:max_lines], truncated

def autofit_node_size(node, max_w=380):
    """🎨 2026-09-12 / 2026-09-29 老倪「不裁字 · 不挤 · 不遮挡」: 按**短显示名**把方框自适应到"放得下"。

    规则 (与绘制同一套度量 + 同一条短名规则, 所以撑过的框一定装得下):
      · 宽度: 短标签单行放得下 ⇒ 撑到单行宽 (上限 max_w=380, 不小于默认 DW)
      · 高度: 标题行数(≤2) × 行高 + 上下留白; 需要更高就长高 (宁可长高也不压字)
    返回 True = 改过尺寸 (调用方用于统计/日志)。
    """
    try:
        fm = QFontMetrics(_node_font(NODE_TITLE_PT, True))
    except Exception:
        return False
    if not str(node.get("name") or "") or node.get("type") == "row_bg":
        return False
    disp = node_display_name(node.get("name"), NODE_LABEL_MAX_PX)
    if not disp:
        return False
    w0, h0 = int(node.get("w") or DW), int(node.get("h") or DH)
    need1 = fm.horizontalAdvance(disp) + NODE_PAD_L + NODE_PAD_R
    if need1 <= w0:
        w = w0
    elif need1 <= max_w:
        w = int(max(DW, need1))
    else:  # 超过 380 → 两行放得下即可
        w = int(max(DW, min(max_w, need1 // 2 + NODE_PAD_L + NODE_PAD_R + 24)))
    # 高度: 短名后一般单行; 真放不下时按两行留高 (10pt 行高 ≈ 18px)
    _lines = max(1, min(NODE_TITLE_LINES, int(math.ceil(fm.horizontalAdvance(disp) / max(40.0, w - NODE_PAD_R)))))
    h = max(h0, int(_lines * (fm.height() + 1) + 26))
    changed = (w != w0) or (h != h0)
    node["w"], node["h"] = w, h
    return changed


def autofit_node_width(node, max_w=380):
    """兼容旧调用名 (= autofit_node_size)。"""
    return autofit_node_size(node, max_w)


# 🎯 状态空间变量监控 → 画布连线映射 (2026-08-20 老倪: 选中右侧变量高亮对应连线)
# 键 = state_space_sim.last_io 的模块名, 值 = state_space_obs.json 节点的 name
# (节点 id 加载时被重生成, name 稳定; 安全限幅/执行器 last_io 与画布 name 有前缀差异)
SS_MODULE_TO_NAME = {
    "📦 metaworld 数据源": "📦 metaworld 数据源",
    "🎯 YOLO 目标检测": "🎯 YOLO 目标检测",
    "📐 2D→3D 解算": "📐 2D→3D 解算",
    "🖐 触觉感知": "🖐 触觉感知",
    "🔍 光学质量检测": "🔍 光学质量检测",
    "📡 融合定位建图": "📡 融合定位建图",
    "⚡ 前馈加速器": "⚡ 前馈加速器",
    "🔮 自适应状态估计器": "🔮 自适应状态估计器",
    "📈 先验动力学预测器": "📈 先验动力学预测器",
    "🧪 状态校正器": "🧪 状态校正器",
    "🧭 动作调制器": "🧭 动作调制器",
    "🛡 安全限幅": "🛡 安全执行边界 (饱和限幅)",
    "🤖 执行器": "🤖 机器人执行器",
    "🌍 物理世界": "🌍 物理世界",
}

# 工作流分区 (对标 MathWorks 解决方案页 6 大功能) → 节点类型映射
WORKFLOW_TYPES = {
    "data":     "hardware",   # ① 访问·标注数据: Orin/MAC/相机/数据集
    "scene":    "system",     # ② 仿真场景: 调度/工作流/场景
    "plan":     "model",      # ③ 规划·控制: VLA/ACT/SmolVLA 策略
    "percept":  "condition",  # ④ 感知算法: 条件/触发/AOI/力控
    "deploy":   "model",      # ⑤ 部署: 远程推理/4090/代码生成
    "test":     "action",     # ⑥ 集成·测试: 原子动作/工位测试
}
# 参考应用模板 (对标 MathWorks 参考应用列表)
REFERENCE_APPS = [
    # 🎛 CICD 主控台: 全链路主要节点, 双击节点即可运行/切换 (老倪 2026-08-02 需求:
    # "控制台是主控点, 能看到CICD全局, 在node上要有所有链路主要node, 要能运行;
    #  既要有metaworld数据, 又要有Orin, 又要有ACT模型, 可随意切换如何训练")
    ("🎛 CICD 主控台", [
        ("train_gate", "☑ 训练开关", {"train_enabled": True,
                                      "desc": "checkbox: 打勾=训练 / 不打=不训练 · 双击切换"}),
        # 🎛 2026-08-08 老倪: 每模型训练开关 (放最前端 — YOLO开关位置, 用户感知开始即开/关)
        ("train_gate", "ACT 训练开关", {"train_enabled": True, "policy": "act", "desc": "ACT 训练: 开/关 · 双击切换"}),
        ("train_gate", "SmolVLA 训练开关", {"train_enabled": True, "policy": "smolvla", "desc": "SmolVLA 训练: 开/关 · 双击切换"}),
        ("train_gate", "SmolVLA+LEW 训练开关", {"train_enabled": True, "policy": "smolvla_lew", "desc": "SmolVLA+LEW 训练: 开/关 · 双击切换"}),
        ("train_gate", "VLA-Touch 训练开关", {"train_enabled": True, "policy": "vla_touch", "desc": "VLA-Touch 训练: 开/关 · 双击切换"}),
        ("train_gate", "AWE 训练开关", {"train_enabled": True, "policy": "awe_zflow", "desc": "AWE 训练: 开/关 · 双击切换"}),
        ("train_gate", "MLP蒸馏 训练开关", {"train_enabled": True, "policy": "expert_mlp", "desc": "MLP蒸馏 训练: 开/关 · 双击切换"}),
        ("train_gate", "官方专家 训练开关", {"train_enabled": True, "policy": "expert_policy", "desc": "官方专家 训练: 开/关 · 双击切换"}),
        ("hardware", "📥 Orin 数据源", {"ip": "192.168.23.10", "fps": 30, "source": "orin",
                                        "desc": "真实产线数据"}),
        ("hardware", "📦 metaworld_peg", {"steps": 4000, "source": "metaworld",
                                           "desc": "占位集·管道验证"}),
        ("switch", "🔀 Switch 数据源", {"switch": "orin", "desc": "双击切换 Orin/metaworld"}),
        ("model", "🧠 ACT 训练", {"steps": 4000, "chunk_size": 7, "dim_model": 256,
                                  "desc": "双击运行训练 (lerobot_train)"}),
        ("condition", "✅ 模型验证", {"strict": True, "desc": "双击运行验证 (validate_flow)"}),
        ("action", "📦 集成打包", {"target": "ECS", "desc": "双击上传 ECS (cicd_deploy push)"}),
        ("hardware", "🚚 部署 Orin", {"target": "192.168.23.10", "desc": "双击查部署状态"}),
    ], [(1, 3), (2, 3), (3, 0), (0, 4), (4, 5), (5, 6), (6, 7)]),
    # (2026-08-06 老倪: 参考应用条按钮太多没用 — 删除旧演示模板
    #  「⚙️ CI/CD 默认流水线」+「📦 取料·100G 闭环」; 保留 11 个有效模板)
    ("🎛 力控插入·Z700", [
        ("hardware", "机械臂", {"model": "Z700", "dof": 6}),
        ("condition", "C01 到位判断", {"tolerance": 0.01}),
        ("model", "VLA-T", {"remote": "4090:50054"}),
        ("action", "A04 力控插入", {"force": 3.0}),
    ], [(0, 1), (1, 2), (2, 3)]),
    ("📡 数据闭环·Orin→4090", [
        ("hardware", "Orin Nano", {"ip": "192.168.23.10", "fps": 30}),
        ("hardware", "MAC", {"ip": "192.168.23.1", "port": 8769}),
        ("hardware", "4090训练", {"host": "39.102.211.79", "port": 50054}),
        ("model", "H-JEPA", {"remote": "4090"}),
    ], [(0, 1), (1, 2), (2, 3)]),
    ("🏭 AOI检测·分拣", [
        ("hardware", "相机", {"res": "480x640", "fps": 30}),
        ("condition", "C04 AOI通过", {}),
        ("model", "SmolVLA", {"checkpoint": "smolvla-500m"}),
        ("action", "A09 AOI检测", {}),
        ("action", "A10 分拣", {"bin": 3}),
    ], [(0, 1), (1, 2), (2, 3), (3, 4)]),
    # 🧠 ACT-Meta 全新训练: 用 metaworld 数据训练 ACT, 模型按官方源码拆成 7 子模块
    # (2026-08-04 老倪: "在simulink功能页, 做一个用metaworld数据, 全新训练ACT的模型, 用simulink的模块搭建")
    # Action Head 适配 metaworld 4D 输出 (action_dim=4, 真机 6D 对比标注)
    ("🧠 ACT-Meta 全新训练", [
        ("hardware", "📦 metaworld_peg", {"source": "metaworld", "frames": 4800, "active": True,
                                           "dims": "4D/4D", "desc": "states 4D · actions 4D (sawyer 关节)"}),
        ("model", "🖼 视觉主干 ResNet18", {"backbone": "resnet18", "pretrained": True,
                                          "desc": "官方 ACT.backbone → layer4 特征图 (B,C,H,W)"}),
        ("model", "🚫 VAE 编码器（无）", {"use_vae": False, "latent_dim": 32,
                                        "desc": "官方 ACT.vae_encoder → 潜变量分布 (μ,logσ²)"}),
        ("model", "🔤 Transformer Encoder", {"n_layers": 4, "dim_model": 256, "n_heads": 8,
                                            "desc": "官方 ACT.encoder → 上下文 tokens (latent+state+图像)"}),
        ("model", "🔡 Transformer Decoder", {"n_layers": 4, "chunk_size": 7, "n_heads": 8,
                                            "desc": "官方 ACT.decoder → DETR queries 解码动作块"}),
        ("action", "🎯 Action Head 4D", {"action_dim": 4, "chunk_size": 7,
                                        "desc": "★适配 metaworld: 输出 (B,7,4) · 真机 Orin 为 6D"}),
        ("condition", "⏳ Temporal Ensemble", {"coeff": 0.01,
                                              "desc": "官方 ACTTemporalEnsembler → 动作块时间平滑"}),
        ("system", "🚀 全新训练", {"steps": 4000, "desc": "双击 → on_train (metaworld 占位集, 全新不续训)"}),
        ("action", "📊 Scope 示波器", {"desc": "双击 → 示波器: 训练 loss 曲线/执行效果 (Simulink Scope 对标)"}),
    ], [(0, 1), (1, 3), (0, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 8)]),
    # 🎛 顶层总系统 (2026-08-08 老倪: 总系统节点标准化 — Subsystem 双击展开「🔬 Model Zoo」)
    ("🎛 顶层总系统", [
        ("hardware", "📦 metaworld_peg", {"source": "metaworld", "frames": 4800, "active": True,
                                           "dims": "4D/4D", "shared": True,
                                           "desc": "顶层输入: 统一 metaworld 数据集 (4800帧)"}),
        ("system", "🔬 总系统", {"subsystem": "🏗 三层总系统", "type_label": "Subsystem",
                                            "desc": "Simulink 子系统: 双击展开 → 三层系统 (SYS2 数据+GPU / SYS1 Model Zoo / SYS0 硬件)"}),
        ("system", "📊 对比评估 Scope (仿真)", {"shared": True,
                                        "desc": "顶层输出: 双击 → Model Zoo图表 · 🎮 仿真评估 (metaworld 环境)"}),
    ], [
        (0, 1, "数据"), (1, 2, "评估"),
    ],
    # 顶层布局: 单行三节点 (数据 → 总系统 → Scope)
    [
        ["📦 metaworld_peg", "🔬 总系统", "📊 对比评估 Scope (仿真)"],
    ]),
    # 🏗 三层总系统 (2026-08-09 老倪重写: 删全部功能块 — 只表达 SYS2 云端训练 → 部署 → SYS1)
    #   System 2 = 云端训练引擎; 训练好的模型部署到 System 1 动作系统
    ("🏗 三层总系统", [
        ("system", "🖥 SYS2 云端训练", {"layer": "sys2",
                                       "desc": "System 2 云端训练: 4090 GPU 引擎 — 训练 ACT/SmolVLA 等模型 (模型引擎容器化)"}),
        ("system", "🧠 SYS1 动作系统", {"layer": "sys1",
                                       "desc": "System 1 动作系统: 接收部署的模型 — 端侧执行精细操作"}),
    ], [
        (0, 1, "部署"),
    ],
    # 两行横排: SYS2 顶(云端训练) → SYS1 底(动作系统) — 部署链路
    [
        ["🖥 SYS2 云端训练", "", "", ""],
        ["🧠 SYS1 动作系统", "", "", ""],
    ]),
    # 🏗 Z-MAX 架构总览 (2026-08-08 老倪: system2/sys12/sys11/sys0 迁移到 simulink 模块库)
    # 三行横排 (老倪架构布局: SYS2 云端训练(顶) → SYS1含SYS11 VLA-T+SYS12 Z-Flow(中) → SYS0 红底(底))
    ("🏗 Z-MAX 架构", [
        ("system", "🖥 SYS2 云端训练", {"desc": "云端训练 · 4090 · 大模型训练/部署 (Z-MAX 架构顶层)"}),
        ("system", "🧠 SYS12 引导系统", {"desc": "SYS12 引导系统 · Z-Flow 数据流引擎 (SYS1 层, 与 SYS11 并列)"}),
        ("system", "🖐 SYS11 动作系统", {"desc": "SYS11 动作系统 · VLA-T 触觉大模型 (SYS1 层, 与 SYS12 并列)"}),
        ("system", "🔧 SYS0 硬件驱动", {"desc": "硬件驱动 + 原子功能 (Z-MAX 架构底层)"}),
    ], [
        (0, 1), (0, 2), (1, 3), (2, 3),
    ],
    # 三行横排布局: SYS2 顶行 / SYS12+SYS11 中行 / SYS0 底行
    [
        ["🖥 SYS2 云端训练", "", "", ""],
        ["", "🧠 SYS12 引导系统", "🖐 SYS11 动作系统", ""],
        ["", "", "🔧 SYS0 硬件驱动", ""],
    ]),
    # 🔬 Model Zoo (2026-08-05 老倪: "把 ACT SmolVLA smolvla+lew VLA-Touch AWE 5个模型
    #   放到一起, 纵向对比" — 技术选型终极画布)
    # 模块划分: ♻ 2 共用 (metaworld数据 / 对比评估 Scope / 推理效果对比) + 五模型分支
    #   ACT 7 (ResNet18→Encoder→Decoder→ActionHead→Ensemble→训练·无VAE)
    #   SmolVLA 4 (SmolVLM2→DiT-B→ActionHead→训练, 无 LEW)
    #   SmolVLA+LEW 5 (SmolVLM2→DiT-B→LeWorldModel→ActionHead→训练)
    #   VLA-Touch 6 (DINOv2→Marker→DiT-B base VLA→ActionHead→Interpolant→训练)
    #   AWE 6 (SigLIP视触觉→H-JEPA三层潜空间→zFlow世界引擎→未来决策交叉注意力→ActionHead→训练)
    # 布局: 每行一个模型; 同构模块同列垂直对齐 (视觉编码列/动作生成列/附加列/Action Head列/训练列)
    ("🔬 Model Zoo", [
        ("hardware", "📦 metaworld_peg", {"source": "metaworld", "frames": 4800, "active": True,
                                           "dims": "39D/4D", "shared": True,
                                           "desc": "♻ 七模型共用: 统一 metaworld 数据集 (peg-v6, state 39D 完整观测, action 4D)"}),
        # ── YOLO 感知前端 (2026-08-06 老倪: YOLO 加所有模型最前端, 自动标注+真机感知) ──
        ("train_gate", "🎯 YOLO 感知开关", {"yolo_enabled": True, "state_dim": 39,
                                          "desc": "state 输入 switch: 开=39D(YOLO检测产出, 含光模块/孔坐标) / 关=3D(仅末端) · 默认开"}),
        # 🧩 结构条件 (2026-08-08 老倪: 简化 — 5 个合并为 1 个共享, 放公共感知链)
        ("coord_overlay", "🧩 结构条件", {"gate": 0.5, "state_dim": 39, "dim_mode": "concat", "shared": True,
                                        "desc": "♻ 坐标叠加 (七模型共用): 坐标逻辑主线(state 含光模块/孔坐标) 叠加图像背景特征; 训练注入, 推理可剥离 (双击改 gate/state_dim)"}),
        ("model", "🎯 YOLO 目标检测", {"model": "yolov8s", "classes": "peg/hole/hand", "shared": True,
                                     "desc": "♻ 感知前端 (真机必需): 相机图像 → YOLO 检测光模块/插孔/末端 2D框 → 3D坐标。仿真=模拟器直给39D(等价完美YOLO)"}),
        ("condition", "📐 2D→3D 解算", {"intrinsics": "camera_K", "method": "depth|hand-eye",
                                      "desc": "♻ 坐标解算: YOLO 2D框中心 + 深度/单目标定 → 目标 3D 坐标 → 拼入 39D state"}),
        ("model", "🔌 State Adapter", {"in_dim": 39, "out_dim": 39, "normalize": True,
                                      "desc": "state 适配器 (2026-08-06 老倪): YOLO 3D检测输出(目标坐标+置信度) → 统一 state 格式。开=39D含目标坐标, 关=3D仅末端, 适配各策略输入维度", "shared": True}),
        # ── ACT 分支 (7) ──
        ("model", "🖼 视觉主干 ResNet18", {"backbone": "resnet18", "pretrained": True,
                                          "desc": "ACT.backbone → layer4 特征图 (B,C,H,W)"}),
        ("model", "🚫 VAE 编码器（无）", {"use_vae": False, "latent_dim": 32,
                                        "desc": "ACT.vae_encoder → 潜变量分布 (μ,logσ²)"}),
        ("model", "🔤 Transformer Encoder", {"n_layers": 4, "dim_model": 256, "n_heads": 8,
                                            "desc": "ACT.encoder → 上下文 tokens (latent+state+图像)"}),
        ("model", "🔡 Transformer Decoder", {"n_layers": 4, "chunk_size": 7, "n_heads": 8,
                                            "desc": "ACT.decoder → DETR queries 解码动作块"}),
        ("model", "🎯 Action Head 4D · ACT", {"action_dim": 4, "chunk_size": 7,
                                              "desc": "ACT 专用: 输出 (B,7,4)"}),
        ("condition", "⏳ Temporal Ensemble", {"coeff": 0.01,
                                              "desc": "ACTTemporalEnsembler → 动作块时间平滑 (仅 ACT 用)"}),
        ("system", "🚀 ACT 训练", {"policy": "act", "steps": 4000,
                                  "desc": "双击 → on_train(policy=act) · metaworld 训练"}),
        # ── SmolVLA 纯动作分支 (4, 无 LEW) ──
        ("model", "🧠 SmolVLM2-500M", {"freeze": True,
                                       "smolvlm": "HuggingFaceTB/SmolVLM2-500M-Video-Instruct",
                                       "desc": "SmolVLA 视觉语言主干 (冻结, 多模态编码)"}),
        ("model", "🌀 DiT-B 动作解码", {"hidden": 256, "layers": 1, "timesteps": 2,
                                       "desc": "SmolVLA action_model DiT-B → 动作去噪生成 (无世界模型)"}),
        ("model", "🎯 Action Head 4D · SmolVLA", {"action_dim": 4, "chunk_size": 7,
                                                  "desc": "SmolVLA 纯动作版: 输出 (B,7,4) · 无 LEW"}),
        ("system", "🚀 SmolVLA 训练", {"policy": "smolvla", "steps": 4000,
                                      "desc": "双击 → on_train(policy=smolvla) · 纯动作, 无 LeWorldModel"}),
        # ── SmolVLA+LEW 分支 (5, 串行世界模型) ──
        ("model", "🧠 SmolVLM2-500M · LEW", {"freeze": False,
                                             "smolvlm": "HuggingFaceTB/SmolVLM2-500M-Video-Instruct",
                                             "desc": "SmolVLA 视觉语言主干 (参与训练 — LEW 要求 VLM 不冻结)"}),
        ("model", "🌀 DiT-B 动作解码 · LEW", {"hidden": 256, "layers": 1, "timesteps": 2,
                                              "desc": "SmolVLA action_model DiT-B → 动作去噪生成"}),
        ("model", "🌐 LeWorldModel", {"lew_loss_weight": 0.1, "num_video_frames": 2,
                                      "desc": "世界模型旁路: 输入=视频帧+动作 (官方 forward(videos,actions)), SigLIP 编码→AdaLN-zero 条件调制→预测下一帧; 与 DiT-B 并列, 非串行"}),
        ("model", "🎯 Action Head 4D · SmolVLA+LEW", {"action_dim": 4, "chunk_size": 7,
                                                      "desc": "SmolVLA+LEW 专用: 输出 (B,7,4)"}),
        ("system", "🚀 SmolVLA+LEW 训练", {"policy": "smolvla_lew", "steps": 4000,
                                          "desc": "双击 → on_train(policy=smolvla_lew) · 冻结关 + 世界模型开"}),
        # ── VLA-Touch 分支 (6) ──
        ("model", "🖼 DINOv2 视觉编码", {"backbone": "dinov2-small", "freeze": True,
                                        "desc": "官方 visual_encoder: 视觉嵌入条件 (22M 冻结)"}),
        ("condition", "📍 Marker 触觉跟踪", {"grid": "7x9", "dim": 4,
                                            "desc": "官方 marker_tracker: GelSight 标记位移 → 低维力信号 m"}),
        ("model", "🌀 DiT-B base VLA", {"hidden": 256, "layers": 1, "freeze": True,
                                        "desc": "base VLA 动作生成 (与 SmolVLA 同构, 冻结不训练)"}),
        ("model", "🎯 Action Head · VLA", {"action_dim": 4, "chunk_size": 7,
                                           "desc": "VLA 动作块 a_t → Interpolant 精炼输入"}),
        ("model", "🌉 Interpolant 控制器", {"diffuse_steps": 10, "hidden": 256,
                                           "desc": "官方 StochasticInterpolants: 桥式扩散精炼动作 (输入=VLA动作+视觉+触觉, 只训练此模块)"}),
        ("system", "🚀 VLA-Touch 训练", {"policy": "vla_touch", "steps": 4000,
                                        "desc": "双击 → on_train(policy=vla_touch) · 冻结 VLA 只训 Interpolant (4060 精简)"}),
        # ── AWE 分支 (6) ──
        ("model", "🖐 SigLIP 视触觉编码", {"backbone": "siglip-base", "freeze": True,
                                          "tactile_dim": 4, "force_dim": 3,
                                          "desc": "场景原生视触觉编码: SigLIP视觉 + 力觉/触觉 原生融合 (86M 冻结; ⚠️ metaworld 无真触觉, 力觉为状态差分模拟, 真机换 H06)"}),
        ("model", "🧠 H-JEPA 三层潜空间", {"d_z1": 128, "d_z2": 128, "d_z3": 64,
                                          "desc": "z₁空间/ z₂物体/ z₃语义 三层潜表示 (场景原生融合)"}),
        ("model", "🌊 zFlow 世界引擎", {"gru": 128, "layers": 1,
                                       "desc": "GRU 预测器: 潜空间推演未来状态/接触演化 (轻量)"}),
        ("model", "🔀 未来决策交叉注意力", {"gates": "1.0/0.1/0.01",
                                      "desc": "预测潜状态 K/V 注入动作解码 (分层门控; 推理可剥离)"}),
        ("model", "🎯 Action Head · AWE", {"action_dim": 4, "chunk_size": 7,
                                           "desc": "隐空间动作 → 真实动作"}),
        ("system", "🚀 AWE 训练", {"policy": "awe_zflow", "steps": 4000,
                                  "desc": "双击 → on_train(policy=awe_zflow) · 场景原生+zFlow 世界模型"}),
        # ── 评估 ──
        ("system", "📊 对比评估 Scope (仿真)", {"shared": True,
                                        "desc": "♻ 共用: 双击 → 五模型 训练速度/精确度/鲁棒性 对比图表 · 🎮 仿真评估 (metaworld, 非 Orin 真机)"}),
        ("system", "🎮 仿真推理对比", {"video": "all", "auto": True,
                                          "desc": "训练完自动触发: 🎮 本地仿真 rollout (metaworld 环境, 非 Orin 真机) 多窗口同步播放对比"}),
        # ── 5 个视频对比 node (2026-08-05 老倪: 推理效果对比之后, 每模型一个视频) ──
        ("system", "🎮 仿真视频 · ACT", {"video": True, "video_policy": "act",
                                          "desc": "🎮 ACT 仿真 rollout 视频 (metaworld 环境, 非 Orin 真机), 双击播放"}),
        ("system", "🎮 仿真视频 · SmolVLA", {"video": True, "video_policy": "smolvla",
                                              "desc": "🎮 SmolVLA 仿真 rollout 视频 (metaworld 环境, 非 Orin 真机), 双击播放"}),
        ("system", "🎮 仿真视频 · SmolVLA+LEW", {"video": True, "video_policy": "smolvla_lew",
                                                  "desc": "🎮 SmolVLA+LEW 仿真 rollout 视频 (metaworld 环境, 非 Orin 真机), 双击播放"}),
        ("system", "🎮 仿真视频 · VLA-Touch", {"video": True, "video_policy": "vla_touch",
                                                "desc": "🎮 VLA-Touch 仿真 rollout 视频 (metaworld 环境, 非 Orin 真机), 双击播放"}),
        ("system", "🎮 仿真视频 · AWE", {"video": True, "video_policy": "awe_zflow",
                                          "desc": "🎮 AWE 仿真 rollout 视频 (metaworld 环境, 非 Orin 真机), 双击播放"}),
        # ── 📄 PDF 技术选型报告 (2026-08-05 老倪: 报告含概况/分系统/接口/参数/架构/功能/性价比/优劣势) ──
        ("pdf_report", "📄 PDF 技术选型报告", {"auto": True,
                                             "desc": "双击生成 11 章技术选型 PDF: 实验概况·系统全貌·分系统功能·接口说明·参数对比·架构区别·功能分析·性价比·优势劣势·视频对比·结论"}),
        # ── MLP 蒸馏分支 (2026-08-07 老倪: MLP 强化学习入七模型画布; 蒸馏自官方专家) ──
        ("model", "📥 全观测编码 39D", {"in_dim": 39, "out_dim": 128,
                                        "desc": "39D 完整观测编码 (含 peg/孔 3D 坐标 — 五模型失败根因修复): 状态→128D 特征"}), 
        ("model", "🔗 全连接层 512·1", {"hidden": 512, "layers": 1,
                                        "desc": "BC 蒸馏 MLP: 128D 特征 → 4D 动作 (expert_mlp.pt)"}),
        ("model", "🎯 Action Head 4D · MLP", {"action_dim": 4, "chunk_size": 7,
                                              "desc": "MLP 蒸馏输出 (B,7,4) · 抓起18/20 插入11/20 (55%)"}),
        ("system", "🎓 专家蒸馏训练", {"policy": "expert_mlp", "steps": 300,
                                     "desc": "双击 → BC 蒸馏: 300 episodes 官方专家数据 → MLP (tools/distill_expert.py) · 学专家的插拔路径"}),
        # ── 官方专家基准分支 (🏆 真值锚点: 最好的真值, 让用户理解目标) ──
        ("condition", "🧭 位置控制律", {"method": "PD+前馈", "rate": "500Hz",
                                       "desc": "🏆 真值: metaworld 内置规则专家 — PD 位置控制律 (接近 peg→抓取→抬起→转移→插入)"}),
        ("condition", "🤏 夹爪状态机", {"states": "open→grasp→hold→release",
                                       "desc": "🏆 真值: 夹爪状态机 (接近→合拢→夹持→释放)"}),
        ("model", "🎯 Action Head 4D · 专家", {"action_dim": 4, "chunk_size": 7,
                                              "desc": "🏆 真值动作: 规则专家输出 · 抓起19/20 插入17/20 (85%) — 七模型最高基准"}),
        ("system", "📏 官方专家基准", {"policy": "expert_policy", "success": "85%",
                                     "desc": "🏆 真值锚点 (非训练): 85% 成功率参考基准 — 所有学习模型的目标; 双击=执行一次基准演示"}),
        # ── MLP/专家 视频对比 (2026-08-07) ──
        ("system", "🎮 仿真视频 · MLP", {"video": True, "video_policy": "expert_mlp",
                                        "desc": "🎮 MLP 蒸馏仿真 rollout 插拔成功视频 (metaworld, 非 Orin 真机; 抓起✅ 插入✅ 距孔 0.020m), 双击播放"}),
        ("system", "🎮 仿真视频 · 专家", {"video": True, "video_policy": "expert_policy",
                                        "desc": "🎮 官方专家仿真 rollout 插拔成功视频 (metaworld, 非 Orin 真机; 🏆 抓起✅ 插入✅ 距孔 0.011m, 85%), 双击播放"}),
        # ── 🎮 仿真推理节点 (2026-08-07 老倪: 训练右侧 = 仿真推理, 每个模型一个; 再右侧 = 仿真视频) ──
        ("system", "🎮 仿真推理 · ACT", {"video": True, "video_policy": "act", "infer": True,
                                        "desc": "🎮 ACT 本地仿真推理: metaworld rollout 评估 (非 Orin 真机) → 生成该模型视频, 双击执行"}),
        ("system", "🎮 仿真推理 · SmolVLA", {"video": True, "video_policy": "smolvla", "infer": True,
                                            "desc": "🎮 SmolVLA 本地仿真推理: metaworld rollout 评估 (非 Orin 真机) → 生成该模型视频, 双击执行"}),
        ("system", "🎮 仿真推理 · SmolVLA+LEW", {"video": True, "video_policy": "smolvla_lew", "infer": True,
                                                "desc": "🎮 SmolVLA+LEW 本地仿真推理: metaworld rollout 评估 (非 Orin 真机) → 生成该模型视频, 双击执行"}),
        ("system", "🎮 仿真推理 · VLA-Touch", {"video": True, "video_policy": "vla_touch", "infer": True,
                                              "desc": "🎮 VLA-Touch 本地仿真推理: metaworld rollout 评估 (非 Orin 真机) → 生成该模型视频, 双击执行"}),
        ("system", "🎮 仿真推理 · AWE", {"video": True, "video_policy": "awe_zflow", "infer": True,
                                        "desc": "🎮 AWE 本地仿真推理: metaworld rollout 评估 (非 Orin 真机) → 生成该模型视频, 双击执行"}),
        ("system", "🎮 仿真推理 · MLP", {"video": True, "video_policy": "expert_mlp", "infer": True,
                                        "desc": "🎮 MLP 蒸馏本地仿真推理: metaworld rollout 评估 (非 Orin 真机) → 生成该模型视频, 双击执行"}),
        ("system", "🎮 仿真推理 · 专家", {"video": True, "video_policy": "expert_policy", "infer": True,
                                        "desc": "🎮 官方专家本地仿真推理: metaworld rollout 评估 (非 Orin 真机) → 生成该模型视频, 双击执行"}),
        # ── 🧩 结构条件 (2026-08-08 老倪: 潜在空间叠加 — 每模型行一个, 在视觉主干后; 输入=state几何+模型latent → 输出=latent+叠加)
        ("coord_overlay", "🧩 结构条件 · ACT", {"gate": 0.5, "state_dim": 39, "dim_mode": "concat",
                                               "desc": "🧩 ACT 结构条件: latent += proj(state)×gate — 目标结构坐标(39D)叠加进潜空间, 图像作背景 (双击改 gate/state_dim)"}),
        ("coord_overlay", "🧩 结构条件 · SmolVLA", {"gate": 0.5, "state_dim": 39, "dim_mode": "concat",
                                                   "desc": "🧩 SmolVLA 结构条件: latent += proj(state)×gate — 目标结构坐标叠加进多模态embeds (双击改 gate/state_dim)"}),
        ("coord_overlay", "🧩 结构条件 · LEW", {"gate": 0.5, "state_dim": 39, "dim_mode": "concat",
                                               "desc": "🧩 SmolVLA+LEW 结构条件: latent += proj(state)×gate — 结构坐标叠加进多模态embeds (双击改 gate/state_dim)"}),
        ("coord_overlay", "🧩 结构条件 · VLA-Touch", {"gate": 0.5, "state_dim": 39, "dim_mode": "concat",
                                                     "desc": "🧩 VLA-Touch 结构条件: latent += proj(state)×gate — 结构坐标叠加进视觉嵌入 (双击改 gate/state_dim)"}),
        ("coord_overlay", "🧩 结构条件 · AWE", {"gate": 0.5, "state_dim": 39, "dim_mode": "concat",
                                               "desc": "🧩 AWE 结构条件: latent += proj(state)×gate — 结构坐标叠加进视触觉潜状态 (双击改 gate/state_dim)"}),
        # 🎯 2026-09-17 老倪: 「加 → 引擎页一键训」— YOLO 感知前端自己的训练节点。
        #   之前引擎里 _train_yolo_detector() 写了但**没有节点传 policy="yolo"** ⇒ 从界面到不了那段代码。
        #   policy="yolo" → on_train 走 YOLO 分支: 优先真机标注 data/datasets/yolo_annot/dataset
        #   (视频流窗口「✏️标定模式」产出) → tools/yolo_annot_train.py --base auto(仿真权重域适应微调);
        #   无真机数据时才回退仿真 data/datasets/yolo_peg。训练步数 steps = YOLO 的 epoch 数 (双击节点可改)。
        ("system", "🚀 YOLO 训练", {"policy": "yolo", "steps": 100,
                                    "desc": "YOLO 检测训练 (感知前端): 真机标注数据 → ultralytics 微调 → outputs/yolo_annot/<name>; 步数=epoch (双击节点改参数 · 右键/双击执行)"}),
    ], [
        # 感知链 (2026-08-06 老倪修正: YOLO 只做 state 适配, 视频直接进各模型视觉 ViT):
        #   state 通道: 数据→YOLO开关→YOLO检测→2D→3D→StateAdapter→各模型 state 输入
        #   图像通道: 数据→各模型视觉主干 (ResNet18/SmolVLM2/DINOv2/SigLIP) 直接进, 不经 YOLO
        (0, 1, "图像"), (1, 3, "开=39D"), (3, 4, "2D框"), (4, 5, "3D坐标"),  # 感知链: 开关→YOLO→2D→3D→StateAdapter (共享🧩已下放)
        # YOLO 检测 → YOLO 训练 (2026-09-17 老倪: 引擎页一键训; 索引 64 = 节点表末尾追加, 旧索引不受影响)
        # ⚠️ 源索引是 **3**(🎯 YOLO 目标检测) 不是 2 —— 索引 2 是共享「🧩 结构条件」定义, 建节点时被跳过,
        #    index_to_id 里没有它 ⇒ 写 (2,64) 连线会被静默丢弃 (实测踩到)。
        (3, 64, "训练"),
        # ACT 路: 图像→ResNet18(6); State→🧩结构·ACT(59); 主干latent→🧩; latent+→Encoder(7)
        (0, 6, "图像"), (5, 59, "state39D"), (6, 59, "图像特征"), (59, 7, "latent+"), (7, 8), (8, 9), (9, 10), (10, 11),
        # SmolVLA 路: 图像→SmolVLM2(13); State→🧩结构·SmolVLA(60); latent+→DiT-B(14)
        (0, 13, "图像"), (5, 60, "state39D"), (13, 60, "多模态embeds"), (60, 14, "latent+"), (14, 15),
        # SmolVLA+LEW 路: 图像→SmolVLM2·LEW(17); State→🧩(61); latent+→DiT-B·LEW(19); LeWorldModel 旁路
        (0, 17, "图像"), (5, 61, "state39D"), (17, 61, "多模态embeds"), (61, 19, "latent+"), (19, 20),
        (0, 18, "视频+动作"), (18, 20, "世界预测"),
        # VLA-Touch 路: 图像→DINOv2(23); State→🧩(62); latent+→base VLA(24); Marker 触觉
        (0, 23, "图像"), (5, 62, "state39D"), (23, 62, "视觉嵌入"), (62, 24, "latent+"),
        (0, 22, "触觉图"), (21, 23, "视觉嵌入"), (21, 25, "视觉嵌入"), (22, 25, "触觉信号m"), (24, 25, "VLA动作a"),
        (25, 26, "精炼动作"),
        # AWE 路: 图像+力觉→SigLIP(28); State→🧩(63); latent+→H-JEPA(29)
        (0, 28, "图像+力觉"), (5, 63, "state39D"), (28, 63, "视触觉特征"), (63, 29, "latent+"),
        (29, 30, "未来潜状态"), (30, 31, "注入动作"), (31, 32, "动作"),
        # 评估: 五训练 → 对比 Scope
        (11, 33), (15, 33), (20, 33), (26, 33), (32, 33),
        # 推理对比: 五训练 → 推理对比节点
        (11, 34), (15, 34), (20, 34), (26, 34), (32, 34),
        # 视频对比: 五训练 → 各自视频节点 + 推理对比 → 5 视频节点 (2026-08-05 老倪)
        (11, 35, "rollout"), (15, 36, "rollout"), (20, 37, "rollout"),
        (26, 38, "rollout"), (32, 39, "rollout"),
        (34, 35), (34, 36), (34, 37), (34, 38), (34, 39),
        # PDF 报告: 5 视频节点 + Scope + 推理对比 → PDF (数据支撑: 曲线+视频+评估)
        (33, 40, "评估结果"), (34, 40, "推理对比"),
        (35, 40, "ACT视频"), (36, 40, "SmolVLA视频"), (37, 40, "SmolVLA+LEW视频"),
        (38, 40, "VLA-Touch视频"), (39, 40, "AWE视频"),
        # MLP 蒸馏路: StateAdapter(39D) → 全观测编码 → 全连接 → ActionHead·MLP → 蒸馏训练
        (4, 41, "state39D"), (41, 42, "特征"), (42, 43, "动作"), (43, 44, "MLP动作"),
        (44, 33, "MLP评估"), (44, 34, "MLP推理"), (44, 49, "rollout"),
        # 官方专家路: StateAdapter(39D) → 位置控制律 → 夹爪状态机 → ActionHead·专家 → 基准
        (4, 45, "state39D"), (45, 46, "控制量"), (46, 47, "动作"), (47, 48, "专家动作"),
        (48, 33, "专家评估"), (48, 34, "专家推理"), (48, 50, "rollout"),
        # 推理对比 → MLP/专家视频; 新视频 → PDF
        (34, 49), (34, 50),
        (49, 40, "MLP视频"), (50, 40, "专家视频"),
        # 🎮 仿真推理链 (2026-08-07 老倪: 训练→仿真推理→仿真视频, 每个模型对应)
        (11, 51, "仿真推理"), (15, 52, "仿真推理"), (20, 53, "仿真推理"),
        (26, 54, "仿真推理"), (32, 55, "仿真推理"), (44, 56, "仿真推理"), (48, 57, "仿真推理"),
        (51, 35, "rollout"), (52, 36, "rollout"), (53, 37, "rollout"),
        (54, 38, "rollout"), (55, 39, "rollout"), (56, 49, "rollout"), (57, 50, "rollout"),
    ],
    # 🗂 多行展开布局 (每行一个模型; 同构模块同列垂直对齐)
    # 列: 数据 | YOLO感知 | YOLO检测 | 2D→3D | StateAdapter | 输入编码 | 处理 | 附加 | Action Head | 训练/基准 | 仿真推理 | 仿真视频
    # 对齐约定 (2026-08-07): 列3=输入编码/主干 · 列7=Action Head · 列9=训练/基准 · 列10=🎮仿真推理 · 列11=🎮仿真视频(对应本行模型)
    [
        # 感知前端链 (共享): 数据→YOLO开关→YOLO检测→2D→3D→StateAdapter (🧩结构条件已下放到各模型行 latent 处)
        # 注: 共享「🧩 结构条件」定义在 load_reference_app 被显式跳过 (下放各模型行), 不进 layout
        #     🚀 YOLO 训练 放「训练/基准」列 (第 10 列), 与 🚀 ACT 训练 等同列对齐
        ["📦 metaworld_peg", "🎯 YOLO 感知开关", "🎯 YOLO 目标检测", "📐 2D→3D 解算", "🔌 State Adapter", "", "", "", "", "", "🚀 YOLO 训练", ""],
        # ACT 行: 训练 → 🎮仿真推理·ACT → 🎮仿真视频·ACT
        ["📦 metaworld_peg", "🎯 YOLO 感知开关", "🔌 State Adapter", "🖼 视觉主干 ResNet18", "🧩 结构条件 · ACT", "🚫 VAE 编码器（无）", "🔤 Transformer Encoder", "🔡 Transformer Decoder", "🎯 Action Head 4D · ACT", "⏳ Temporal Ensemble", "🚀 ACT 训练", "🎮 仿真推理 · ACT", "🎮 仿真视频 · ACT"],
        # SmolVLA 纯动作行
        ["📦 metaworld_peg", "🎯 YOLO 感知开关", "🔌 State Adapter", "🧠 SmolVLM2-500M", "🧩 结构条件 · SmolVLA", "🌀 DiT-B 动作解码", "", "", "🎯 Action Head 4D · SmolVLA", "", "🚀 SmolVLA 训练", "🎮 仿真推理 · SmolVLA", "🎮 仿真视频 · SmolVLA"],
        # SmolVLA+LEW 行
        ["📦 metaworld_peg", "🎯 YOLO 感知开关", "🔌 State Adapter", "🧠 SmolVLM2-500M · LEW", "🧩 结构条件 · LEW", "🌀 DiT-B 动作解码 · LEW", "🌐 LeWorldModel", "", "🎯 Action Head 4D · SmolVLA+LEW", "", "🚀 SmolVLA+LEW 训练", "🎮 仿真推理 · SmolVLA+LEW", "🎮 仿真视频 · SmolVLA+LEW"],
        # VLA-Touch 行: 拓扑 ActionHead→Interpolant→训练, Marker→Interpolant (ActionHead 对齐列7)
        ["📦 metaworld_peg", "🎯 YOLO 感知开关", "🔌 State Adapter", "🖼 DINOv2 视觉编码", "🧩 结构条件 · VLA-Touch", "🌀 DiT-B base VLA", "📍 Marker 触觉跟踪", "", "🎯 Action Head · VLA", "🌉 Interpolant 控制器", "🚀 VLA-Touch 训练", "🎮 仿真推理 · VLA-Touch", "🎮 仿真视频 · VLA-Touch"],
        # AWE 行: 拓扑 zFlow→交叉注意力→ActionHead→训练
        ["📦 metaworld_peg", "🎯 YOLO 感知开关", "🔌 State Adapter", "🖐 SigLIP 视触觉编码", "🧩 结构条件 · AWE", "🧠 H-JEPA 三层潜空间", "🌊 zFlow 世界引擎", "🔀 未来决策交叉注意力", "🎯 Action Head · AWE", "", "🚀 AWE 训练", "🎮 仿真推理 · AWE", "🎮 仿真视频 · AWE"],
        # MLP 蒸馏行 (2026-08-07 老倪: MLP 强化学习入七模型画布)
        ["📦 metaworld_peg", "🎯 YOLO 感知开关", "🔌 State Adapter", "📥 全观测编码 39D", "🔗 全连接层 512·1", "", "", "🎯 Action Head 4D · MLP", "", "🎓 专家蒸馏训练", "🎮 仿真推理 · MLP", "🎮 仿真视频 · MLP"],
        # 官方专家行 (🏆 真值锚点: 最好的真值, 目标基准)
        ["📦 metaworld_peg", "", "", "🧭 位置控制律", "🤏 夹爪状态机", "", "", "🎯 Action Head 4D · 专家", "", "📏 官方专家基准", "🎮 仿真推理 · 专家", "🎮 仿真视频 · 专家"],
        # 评估行: 全模型仿真推理对比(列7) + Scope 对比图表(列10) + PDF 报告(最右列11, 2026-08-07 老倪)
        ["", "", "", "", "", "", "", "🎮 仿真推理对比", "", "", "📊 对比评估 Scope (仿真)", "📄 PDF 技术选型报告"],
    ]),
    # 🖐 VLA-Touch 触觉对比 (2026-08-05 老倪: "参考VLA-Touch项目, 4060资源有限要改造,
    #   纵向对比不同模型的区别, 用于技术选型" — github.com/jxbi1010/VLA-Touch, RA-L 2026)
    # 官方 Manipulation 层拓扑 (bridge_controller.py / bridge_model.py):
    #   base VLA π(a|s,I) 生成动作块 → Interpolant π_I(â|s,a,m) 用触觉精炼动作
    #   Interpolant 输入 = DINOv2 视觉嵌入 + GelSight marker 触觉信号 m + VLA 动作 a
    # 4060 精简: base VLA 冻结 (官方: without fine-tuning the base VLA) → 只训轻量控制器
    #   DINOv2-small 22M 冻结 · Marker 触觉 CV 轻量 · Interpolant MLP ~1M — 显存无忧
    # 模块划分: ♻ 2 共用 (metaworld数据 / 对比评估 Scope) + VLA-Touch 分支 7
    #   ①🖼 DINOv2 视觉 (官方 visual_encoder.py) ②📍 Marker 触觉跟踪 (marker_tracker.py)
    #   ③🌀 DiT-B base VLA (与 SmolVLA 同构, 冻结) ④🎯 Action Head (VLA 动作输出)
    #   ⑤🌉 Interpolant 触觉控制器 (bridge_model.py StochasticInterpolants)
    #   ⑥🚀 训练 (只训控制器) ⑦📊 对比评估 Scope (仿真) (共用)
    ("🖐 VLA-Touch 触觉对比", [
        ("hardware", "📦 metaworld_peg", {"source": "metaworld", "frames": 4800, "active": True,
                                           "dims": "4D/4D", "shared": True,
                                           "desc": "♻ 统一数据集 (训练/评估共用, 与其他模型同源可比)"}),
        ("model", "🖼 DINOv2 视觉编码", {"backbone": "dinov2-small", "freeze": True,
                                        "desc": "官方 visual_encoder: 视觉嵌入条件 (22M 冻结)"}),
        ("condition", "📍 Marker 触觉跟踪", {"grid": "7x9", "dim": 4,
                                            "desc": "官方 marker_tracker: GelSight 标记位移 → 低维力信号 m (⚠️ metaworld 无真触觉, 当前为状态差分模拟, 真机换 H06 力觉)"}), 
        ("model", "🌀 DiT-B base VLA", {"hidden": 256, "layers": 1, "freeze": True,
                                        "desc": "base VLA 动作生成 (与 SmolVLA 同构, 冻结不训练)"}),
        ("model", "🎯 Action Head · VLA", {"action_dim": 4, "chunk_size": 7,
                                           "desc": "VLA 动作块 a_t → Interpolant 精炼输入"}), 
        ("model", "🌉 Interpolant 控制器", {"diffuse_steps": 10, "hidden": 256,
                                           "desc": "官方 StochasticInterpolants: 桥式扩散精炼动作 (输入=VLA动作+视觉+触觉, 只训练此模块)"}),
        ("system", "🚀 VLA-Touch 训练", {"policy": "vla_touch", "steps": 4000,
                                        "desc": "双击 → on_train(policy=vla_touch) · 冻结 VLA 只训 Interpolant (4060 精简)"}),
        ("system", "📊 对比评估 Scope (仿真)", {"shared": True,
                                        "desc": "♻ 共用: 双击 → 多模型 训练速度/精确度/鲁棒性 对比图表"}),
    ], [
        # 官方 forward 数据流 (VLA/residual_controller):
        # 数据 → DINOv2 视觉 (0,1) · 数据 → Marker 触觉 (0,2) · 数据 → DiT-B (0,3)
        # DINOv2 视觉嵌入 → Interpolant 条件 (1,5) · Marker 触觉 m → Interpolant 条件 (2,5)
        # DiT-B → Action Head (3,4) · VLA 动作 a → Interpolant x0 (4,5)
        # Interpolant 精炼动作 → 训练 (5,6) · 训练 → 对比 Scope (6,7)
        (0, 1, "图像"), (0, 2, "触觉图"), (0, 3, "状态+指令"),
        (1, 5, "视觉嵌入"), (2, 5, "触觉信号m"), (3, 4, "动作块"), (4, 5, "VLA动作a"),
        (5, 6, "精炼动作"), (6, 7, "评估"),
    ],
    # 🗂 单行展开布局 (数据 → 双路感知 → VLA 动作 → Interpolant → 训练 → 评估)
    [
        ["📦 metaworld_peg", "🖼 DINOv2 视觉编码", "🌉 Interpolant 控制器", "🚀 VLA-Touch 训练", "📊 对比评估 Scope (仿真)"],
        ["", "📍 Marker 触觉跟踪", "🌀 DiT-B base VLA", "🎯 Action Head · VLA", ""],
    ]),
    # 🧿 AWE 场景原生对比 (2026-08-05 老倪: "增加它石的AWE模型, 同样原则要纵向对比,
    #   根据当前模块的抽象结构, 同构模型要纵向对比" — 它石智航 AWE 3.5/OmniVTA)
    # Z-MAX 场景原生路线 (老倪架构参考): 视觉·触觉·力觉·动作 场景级深度融合
    #   + zFlow 世界模型 (H-JEPA 三层潜空间: z₁空间/z₂物体/z₃语义 + GRU预测器
    #   + 未来决策交叉注意力, 门控 1.0/0.1/0.01)
    # 4060 精简: SigLIP-base 冻结 + 潜空间等比缩小 (256/256/128→128/128/64), 可训练≈15M
    # 模块划分: ♻ 2 共用 (metaworld数据 / 对比评估 Scope) + AWE 分支 6
    #   ①🖼 SigLIP 视觉 (与 VLA-Touch DINOv2 同列 — 视觉编码列) ②🧠 H-JEPA 三层潜空间
    #   ③🌊 zFlow 世界引擎 (GRU 预测器 — 世界模型列, 与 LEW ARPredictor / VLA-Touch
    #     Interpolant 同列对比) ④🔀 未来决策交叉注意力 ⑤🎯 Action Head (同列)
    #   ⑥🚀 训练 (同列) ⑦📊 对比评估 Scope (仿真) (共用)
    ("🧿 AWE 场景原生对比", [
        ("hardware", "📦 metaworld_peg", {"source": "metaworld", "frames": 4800, "active": True,
                                           "dims": "4D/4D", "shared": True,
                                           "desc": "♻ 统一数据集 (训练/评估共用, 与其他模型同源可比)"}),
        ("model", "🖐 SigLIP 视触觉编码", {"backbone": "siglip-base", "freeze": True,
                                          "tactile_dim": 4, "force_dim": 3,
                                          "desc": "场景原生视触觉编码: SigLIP视觉 + 力觉/触觉 原生融合 (86M 冻结, 非乐高拼接; ⚠️ metaworld 无真触觉, 力觉为状态差分模拟, 真机换 H06)"}),
        ("model", "🧠 H-JEPA 三层潜空间", {"d_z1": 128, "d_z2": 128, "d_z3": 64,
                                          "desc": "z₁空间/ z₂物体/ z₃语义 三层潜表示 (场景原生融合, 非乐高拼接)"}),
        ("model", "🌊 zFlow 世界引擎", {"gru": 128, "layers": 1,
                                       "desc": "GRU 预测器: 潜空间推演未来状态/接触演化 (轻量, 适合 Orin Nano)"}),
        ("model", "🔀 未来决策交叉注意力", {"gates": "1.0/0.1/0.01",
                                      "desc": "预测潜状态 K/V 注入动作解码 (分层门控; 推理可剥离零开销)"}),
        ("model", "🎯 Action Head · AWE", {"action_dim": 4, "chunk_size": 7,
                                           "desc": "隐空间动作 → 真实动作 (与其它模型 Action Head 同列)"}),
        ("system", "🚀 AWE 训练", {"policy": "awe_zflow", "steps": 4000,
                                  "desc": "双击 → on_train(policy=awe_zflow) · 场景原生+zFlow 世界模型 (4060 精简)"}),
        ("system", "📊 对比评估 Scope (仿真)", {"shared": True,
                                        "desc": "♻ 共用: 双击 → 多模型 训练速度/精确度/鲁棒性 对比图表"}),
    ], [
        # 官方数据流 (场景原生视触觉: 数据 → 视触觉编码/潜空间/世界引擎/注入/动作头 → 训练 → Scope)
        (0, 1, "图像+力觉"), (0, 2, "状态+力觉"), (1, 2, "视触觉特征"), (2, 3, "三层潜状态"),
        (3, 4, "未来潜状态"), (4, 5, "注入动作"), (5, 6, "动作"), (6, 7, "评估"),
    ],
    # 🗂 单行展开布局 (与 VLA-Touch 同构: 数据 → 视触觉编码 → 世界模型 → ActionHead → 训练 → 评估)
    [
        ["📦 metaworld_peg", "🖐 SigLIP 视触觉编码", "🧠 H-JEPA 三层潜空间", "🌊 zFlow 世界引擎", "🔀 未来决策交叉注意力", "🎯 Action Head · AWE", "🚀 AWE 训练", "📊 对比评估 Scope (仿真)"],
    ]),
    # 🎥 推理对比 (2026-08-05 老倪: "训练完后继续推理, 对比3个模型的推理效果,
    #   要有视频显示的node, 3个视频display窗口")
    # 数据 → 3 训练 → 3 视频显示 (双击任意视频节点 → 3 窗口同步播放推理效果)
    ("🎮 仿真推理对比", [
        ("hardware", "📦 metaworld_peg", {"source": "metaworld", "frames": 4800, "active": True,
                                           "dims": "4D/4D", "shared": True,
                                           "desc": "统一 metaworld 数据集 (训练 + 推理共用)"}),
        ("system", "🚀 ACT 训练", {"policy": "act", "steps": 4000,
                                    "desc": "训练 ACT (metaworld, 150步)"}),
        ("system", "🚀 SmolVLA 训练", {"policy": "smolvla", "steps": 4000,
                                        "desc": "训练 SmolVLA 纯动作 (metaworld, 150步)"}),
        ("system", "🚀 SmolVLA+LEW 训练", {"policy": "smolvla_lew", "steps": 4000,
                                            "desc": "训练 SmolVLA+LeWorldModel (metaworld, 150步)"}),
        ("system", "🎥 视频显示 · ACT", {"video": "act", "desc": "双击 → 3 窗口同步播放: ACT 推理效果 (metaworld push-v3 rollout)"}),
        ("system", "🎥 视频显示 · SmolVLA", {"video": "smolvla", "desc": "双击 → 3 窗口同步播放: SmolVLA 推理效果"}),
        ("system", "🎥 视频显示 · SmolVLA+LEW", {"video": "smolvla_lew", "desc": "双击 → 3 窗口同步播放: SmolVLA+LEW 推理效果"}),
    ], [
        (0, 1), (0, 2), (0, 3), (1, 4), (2, 5), (3, 6),
    ],
    [
        ["📦 metaworld_peg", "🚀 ACT 训练", "🎥 视频显示 · ACT"],
        ["", "🚀 SmolVLA 训练", "🎥 视频显示 · SmolVLA"],
        ["", "🚀 SmolVLA+LEW 训练", "🎥 视频显示 · SmolVLA+LEW"],
    ]),
]

# 模块库 (左侧拖拽面板) — 与 web comfyui.html 的模块组一致
# 📚 静态条目 (老倪: 模块库要能跟画布同步 + 能删没关联的 ⇒ 生成物与静态分开, 见 _compose_library)
LIBRARY_STATIC = [
    # 🆕 2026-09-16 老倪: 旁路接控制台 (真机信号源 + 两个观察器)
    ("hardware", "📡 旁路真机感知", [
        {"name": "📡 旁路真机传感器", "params": {"bypass_sensor": True, "source": "bypass_real",
                                           "state_space": True,
                                           "desc": "真机感知流 (4060 远程只读 Orin 生产话题): "
                                                   "TCP 位姿/六关节/六维力/夹爪/机器人状态; "
                                                   "双击 = 切画布数据源到真机旁路"}},
    ]),
    ("model", "🔭 旁路可视化 (可视化层)", [
        {"name": "📈 旁路实时可视化", "params": {"viz_kind": "bypass", "state_space": True,
                                            "desc": "当前阶段(13段)/残差/接触概率 实时曲线, 500ms 刷新"}},
        {"name": "🖥 Z700 真机信号", "params": {"viz_kind": "z700_signals", "state_space": True,
                                            "desc": "输入=🌍物理世界输出; 显示全部真机信号 "
                                                   "(TCP+四元数/六关节/六维力/夹爪/触觉/机器人状态)"}},
    ]),

    # 🚀 Z700 工程完整模块组 (2026-08-12 老倪: Z700 画布全部节点 → 库中集中可找, 自动 VEH.5 编号)
    ("model", "🚀 Z700 工程 (插拔)", [
        {"name": "📦 metaworld_peg", "params": {"source": "metaworld", "frames": 4800, "active": True,
                                                "dims": "4D/4D", "source": "tools/gen_metaworld_data.py",
                                                "desc": "metaworld 插拔数据集: 39D+图像 4800帧, 喂感知+训练"}},
        {"name": "🎯 YOLO 3D", "params": {"model": "yolov8s", "classes": "peg/hole/hand", "yolo_enabled": True,
                                          "state_dim": 39, "source": "src/lerobot/policies/yolo_3d",
                                          "desc": "相机图像 → YOLO 检测光模块/插孔/末端 → 2D框 (mAP 0.994)"}},
        {"name": "📐 2D→3D 解算", "params": {"intrinsics": "camera_K", "method": "depth|hand-eye",
                                             "source": "src/lerobot/policies/yolo_3d",
                                             "desc": "YOLO 2D框中心 + 深度/标定 → 目标 3D 坐标 → 拼入 state"}},
        {"name": "🔌 State Adapter", "params": {"in_dim": 43, "out_dim": 43, "normalize": True,
                                                "source": "src/lerobot/policies/yolo_3d",
                                                "desc": "视觉39D + 触觉4D = 43D 统一输入 (喂双脑)"}},
        {"name": "📍 Marker 触觉跟踪", "params": {"grid": "7x9", "dim": 4, "tactile_dim": 4,
                                                 "source": "src/lerobot/policies/yolo_3d",
                                                 "desc": "GelSight 标记位移 → 4D 触觉力信号 (夹持/接触/滑觉)"}},
        {"name": "📊 43D obs 输入", "params": {"dims": 43, "source": "src/lerobot/policies/left_right",
                                              "desc": "统一状态输入: 感知链与策略的接口"}},
        {"name": "🧠 左脑 LeftBrainMLP", "params": {"source": "src/lerobot/policies/left_right",
                                                   "desc": "动作生成器 39D→4D; 偏置接近训练突破 0 成功率"}},
        {"name": "🧠 右脑 RightBrainWM", "params": {"source": "src/lerobot/policies/left_right",
                                                   "desc": "世界模型: 接触时机/阶段判断, contact 只喂状态机"}},
        {"name": "❖ 接触判定", "params": {"source": "src/lerobot/policies/left_right",
                                         "desc": "d_hp<0.06 且 contact>0.5 联合判定 → 夹持触发"}},
        {"name": "◉ LeftRightPolicy", "params": {"source": "src/lerobot/policies/left_right",
                                                 "desc": "双脑策略总控: 编排状态机与动作输出"}},
        {"name": "➤ 接近", "params": {"stage": "approach", "bias": "act*0.3 + hand→peg*2.0",
                                     "source": "src/lerobot/policies/left_right", "desc": "偏置接近 (5/8 vs 0/8)"}},
        {"name": "➤ 抓取", "params": {"stage": "grasp", "effort": 0.6, "source": "src/lerobot/policies/left_right",
                                     "desc": "专家式夹持 0.6 + 位置锁定"}},
        {"name": "➤ 抬起", "params": {"stage": "lift", "height": 0.08, "force": 0.8,
                                     "source": "src/lerobot/policies/left_right", "desc": "+8cm 避台面"}},
        {"name": "➤ 转移", "params": {"stage": "transfer", "tolerance": 0.05,
                                     "source": "src/lerobot/policies/left_right", "desc": "容差 5cm (peg 有导向)"}},
        {"name": "➤ 插入", "params": {"stage": "insert", "tolerance": 0.05,
                                     "source": "src/lerobot/policies/left_right", "desc": "完成插拔动作"}},
        {"name": "➤ 完成", "params": {"stage": "done", "source": "src/lerobot/policies/left_right",
                                     "desc": "释放/复位, 进入下一循环"}},
        {"name": "🚀 训练", "params": {"steps": 3000, "policy": "left_right",
                                      "source": "src/lerobot/policies/left_right",
                                      "desc": "训练 left_right 双脑策略 (metaworld_peg 数据)"}},
        {"name": "▶ 生成插拔视频", "params": {"insert_video": True, "source": "tools/gen_insert_video.py",
                                           "desc": "后台 rollout 生成演示 mp4 → 自动发飞书"}},
        {"name": "📄 PDF 插拔方案报告", "params": {"insert_report": True, "source": "tools/gen_insert_report.py",
                                               "desc": "6章插拔方案报告 → 自动发飞书"}},
        {"name": "🌐 方案介绍", "params": {"solution_web": True,
                                          "desc": "双击 → 打开方案介绍分页 (datadrive.world/solution.html)"}},
        # 🧠 神经同构模块 (2026-08-16 老倪: 左脑MLP≈小脑 / 右脑GRU≈非线性卡尔曼 / 状态机≈皮层)
        {"name": "🔮 右脑 · 非线性卡尔曼", "params": {"neural_kalman": True, "z700_internal": True,
                                                    "A": 0.95, "K": 0.5, "limit": [-1.0, 1.0],
                                                    "desc": "世界模型: 预测(状态转移A≈循环权重)+更新(门控≈卡尔曼增益K) → 状态估计+contact"}},
        {"name": "⚖️ α 融合层 (置信度旋钮)", "params": {"neural_alpha": True, "z700_internal": True,
                                                      "alpha": 0.5, "alpha_approach": 0.3, "alpha_insert": 0.9,
                                                      "limit": [0.0, 1.0],
                                                      "desc": "fused=(1−α)·预测+α·观测 — α≈等效卡尔曼增益: 0=纯模型 1=纯传感器, 按阶段调度"}},
        {"name": "🔧 左脑标定实验", "params": {"neural_calib": True, "z700_internal": True,
                                            "n_static": 500, "fine_tune_steps": 3000,
                                            "desc": "左脑三件套标定: 感知零偏x_mean/执行力act_gain·err_gain/现场微调 — 标定靠数据不靠权重"}},
        {"name": "🧬 攀缘纤维 · 误差警戒", "params": {"neural_climbing": True, "z700_internal": True,
                                                    "gate_th": 2.0, "gate_min": 0.1,
                                                    "desc": "生物标定: 力传感器 vs 右脑预测 → 大误差=复杂脉冲 → 触发 gate 抑制 (LTD)"}},
        {"name": "🛡 gate · 突触抑制 (LTD)", "params": {"neural_ltd": True, "z700_internal": True,
                                                       "gate": 1.0, "gate_off": 0.1, "gate_off2": 0.01,
                                                       "desc": "长时程抑制: 左脑不准 → 瞬间降 gate (1.0→0.1→0.01) 压制 MLP, 控制权移交传感器"}},
        {"name": "🧠 左脑 · 小脑 (前馈)", "params": {"neural_cerebellum": True, "z700_internal": True,
                                                    "K_ff": 0.2, "act_gain": 0.3, "err_gain": 2.0,
                                                    "gate": 1.0, "x_mean": 0.0, "x_std": 1.0,
                                                    "limit": [-1.0, 1.0],
                                                    "desc": "小脑=前馈逆动力学: obs→action 直接映射; 标定旋钮: 零偏x_mean/执行力act_gain·err_gain"}},
        {"name": "🧭 皮层 · 状态机", "params": {"neural_cortex": True, "z700_internal": True,
                                               "contact_th": 0.6, "Kp": 2.0, "thresh": 0.06,
                                               "desc": "认知决策: contact概率+几何误差 → 阶段切换 (接近→抓取→…→完成)"}},
    ]),
    # 🧩 原子技能入口 (2026-08-09 老倪: 模块库最顶部 — 打开原子技能 → 结构条件 → SYS1 → action)
    ("skill", "🧩 原子技能入口", [
        {"name": "🧩 原子", "params": {"atomic_gate": True},
         "desc": "打开原子技能库 → 选技能 → 自动建节点链: 技能 → 结构条件 → SYS1 → 导出 action JSON"},
    ]),
    # 🏭 场景功能块 (2026-08-09 老倪: 光模块工厂三大场景 — 点击打开 ECS 链接 + 建场景节点链)

    # 🎯 YOLO 3D感知模块 (2026-08-06 老倪: 控制台要明显看到 yolo 3d 检测模块, state 输入来源)
    ("model", "🎯 YOLO 3D (感知)", [
        {"name": "🎯 YOLO 3D", "params": {"model": "yolov8s", "classes": "peg/hole/hand",
                                             "yolo_enabled": True, "state_dim": 39,
                                             "desc": "相机图像 → YOLO 检测光模块/插孔/末端 → 2D→3D解算 → 39D state 输入。控制台常驻感知前端, 默认开 (关=3D仅末端)"}},
        {"name": "🎯 YOLO 感知开关", "params": {"yolo_enabled": True, "state_dim": 39,
                                             "desc": "state 输入 switch: 开=39D(YOLO产出) / 关=3D(仅末端) · 默认开"}},
        {"name": "📐 2D→3D 解算", "params": {"intrinsics": "camera_K", "method": "depth|hand-eye",
                                           "desc": "YOLO 2D框中心 + 深度/标定 → 目标 3D 坐标 → 拼入 state"}},
        {"name": "🔌 State Adapter", "params": {"in_dim": 39, "out_dim": 39, "normalize": True,
                                              "desc": "state 适配器: YOLO 3D检测输出 → 统一 state 格式 (开=39D含目标坐标/关=3D仅末端), 适配各策略输入维度"}},
        {"name": "🎯 YOLO 目标检测", "params": {"model": "yolov8s", "classes": "peg/hole/hand",
                                            "desc": "YOLO 目标检测: 光模块/插孔/末端 2D 检测 (Model Zoo画布节点)"}},
    ]),
    ("condition", "条件 (11)", [
        {"name": "C00 信号触发", "params": {"threshold": 0.5}},
        {"name": "C01 到位判断", "params": {"tolerance": 0.01}},
        {"name": "C02 扫码OK",   "params": {}},
        {"name": "C03 力控达标", "params": {"max_force": 5.0}},
        {"name": "C04 AOI通过",  "params": {}},
        {"name": "C05 温控阈值", "params": {"limit": 45.0}},
    ]),
    ("model", "模型 (9)", [
        {"name": "M00 SmolVLA", "params": {"checkpoint": "smolvla-500m", "fps": 100}},
        {"name": "M04 LEW",     "params": {"horizon": 16}},   # 🗑 2026-08-10 老倪: M03 GR00T 已删 (VEH.5.14)
        {"name": "M05 H-JEPA",  "params": {"remote": "4090"}},
    ]),
    # 🧠 ACT 模型·官方子模块 (2026-08-04 老倪: "在左侧模块库里分个类, 将ACT-meta保存到模块库里;
    #  引导从最基础的模块库搭建成最终模型, 全程提示")
    # 对应 modeling_act.py: backbone → vae_encoder → encoder → decoder → action_head → ACTTemporalEnsembler
    ("model", "🧠 ACT 模型·子模块", [
        # 2026-08-08 老倪: 数据源条目删除 (数据集组已有, 子模块链不含数据源)
        # 🗑 2026-08-10 老倪: VEH.5.16/17 (视觉主干 ResNet18 + VAE 编码器) 已删 → 换成「双脑」入口
        {"name": "🧠 双脑 (left_right)", "params": {"desc": "打开 left_right 工程完整画布: 左脑LeftBrainMLP+右脑RightBrainWM+状态机 (抓起8/8 插入7/8)"},
         "flow": os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                              "flows", "dual_brain_peg.json"),
         "desc": "打开 left_right 工程 (src/lerobot/policies/left_right/): 双脑+状态机完整插拔模型"},
        {"name": "🔤 Transformer Encoder", "params": {"n_layers": 4, "dim_model": 256, "n_heads": 8,
                                                      "desc": "官方 ACT.encoder → 上下文 tokens"}},
        {"name": "🔡 Transformer Decoder", "params": {"n_layers": 4, "chunk_size": 7, "n_heads": 8,
                                                      "desc": "官方 ACT.decoder → DETR queries 动作块"}},
        {"name": "🎯 Action Head 4D", "params": {"action_dim": 4, "chunk_size": 7,
                                                "desc": "★适配 metaworld: 输出 (B,7,4) · 真机 6D"}},
        {"name": "⏳ Temporal Ensemble", "params": {"coeff": 0.01,
                                                   "desc": "官方 ACTTemporalEnsembler → 动作平滑"}},
        {"name": "🚀 全新训练", "params": {"steps": 4000,
                                          "desc": "双击 → on_train (metaworld 占位集, 全新不续训)"}},
        {"name": "📊 Scope 示波器", "params": {"desc": "双击 → 示波器: 训练 loss 曲线/执行效果"}},
        {"name": "🧠 ACT-Meta 完整模型", "params": {}, "template": "🧠 ACT-Meta 全新训练",
         "desc": "一键搭建完整模型 (8节点8连线) · 或按上方子模块逐步搭建"},
        {"name": "🏗 Z-MAX 架构", "params": {}, "template": "🏗 Z-MAX 架构",
         "desc": "一键搭建 Z-MAX 四层架构: SYS2 云端训练(顶) → SYS12 Z-Flow + SYS11 VLA-T(中) → SYS0 硬件驱动+原子功能(底)"},
    ]),
    # 🌐 LeWorldModel·官方子模块 (2026-08-05 老倪: "ARPredictor Transformer 还能拆解出来么"
    #   + "action 与潜在空间做真正的 cross-attention (K/V 注入)")
    # 对应 world_model_le.py: SigLIP帧编码 → ActionEmbedder → 位置编码 → 投影 → CrossAttn块×N → 输出投影
    # lew_attn_mode=cross: action 作为 K/V 注入每层潜在空间 (CrossAttention, 非 AdaLN 调制)
    ("model", "🌐 LeWorldModel·子模块", [
        {"name": "🖼 SigLIP 帧编码", "params": {"hidden": 192,
          "desc": "world_model_le.encode_frame: SigLIP(共享SmolVLM视觉) → CLS → projector → 帧嵌入 [B,T,obs]"},
          },
        {"name": "🎛 Action Embedder", "params": {"emb_dim": 192, "mlp_scale": 4,
          "desc": "world_model_le.Embedder: Conv1d + MLP(SiLU) → 动作嵌入 [B,T,obs] — 作为交叉注意 K/V"},
          },
        {"name": "🔤 位置编码", "params": {"num_frames": 2,
          "desc": "ARPredictor.pos_embedding: 帧嵌入加时序位置 (可学习参数)"},
          },
        {"name": "🔀 输入/条件投影", "params": {"input_dim": 192, "hidden_dim": 192,
          "desc": "Transformer.input_proj(x) + cond_proj(c=action) → hidden 空间"},
          },
        {"name": "🧠 CrossAttn 块 ×N", "params": {"depth": 6, "heads": 8, "dim_head": 24, "mlp_dim": 768,
          "desc": "CrossConditionalBlock: ①自注意力(帧内) ②交叉注意力 Q=帧 K/V=action ③MLP — action 真注入潜在空间"},
          },
        {"name": "📤 输出投影", "params": {"output_dim": 192,
          "desc": "Transformer.norm + output_proj → 下一帧嵌入预测"},
          },
    ]),
    # 🖐 VLA-Touch·触觉控制器子模块 (2026-08-05 老倪: 参考 VLA-Touch 项目 —
    #   4060 精简版: base VLA 冻结只训 Interpolant, DINOv2-small 22M + Marker CV + MLP)
    # 对应官方 VLA/residual_controller/: visual_encoder.py → marker_tracker.py →
    #   bridge_controller.py (StateEncoder) → bridge/bridge_model.py (StochasticInterpolants)
    ("model", "🖐 VLA-Touch·触觉子模块", [
        {"name": "🖼 DINOv2 视觉编码", "params": {"backbone": "dinov2-small", "freeze": True,
          "desc": "官方 visual_encoder: DINOv2-small 视觉嵌入 (22M 冻结, 4060 无压力)"},
          },
        {"name": "📍 Marker 触觉跟踪", "params": {"grid": "7x9", "dim": 4,
          "desc": "官方 marker_tracker: GelSight 标记位移 → 低维力信号 m_t (CV 轻量)"},
          },
        {"name": "🌀 DiT-B base VLA", "params": {"hidden": 256, "layers": 1, "freeze": True,
          "desc": "base VLA 动作生成 (与 SmolVLA 同构 — 同构模型放同位置, 冻结不训练)"},
          },
        {"name": "🌉 Interpolant 控制器", "params": {"diffuse_steps": 10, "hidden": 256,
          "desc": "官方 StochasticInterpolants: 桥式扩散 (velocity_loss) 精炼 VLA 动作 — 唯一训练模块"},
          },
    ]),
    # 🧿 AWE·场景原生子模块 (2026-08-05 老倪: 参考它石 AWE 3.5 原生架构 + Z-MAX 场景原生路线 —
    #   H-JEPA 三层潜空间 zFlow 世界模型, 4060 精简)
    # 对应 train_awe_zflow.py: SigLIP视触觉编码 → HJEPAEncoder(三层潜空间) → GRUPredictor(zFlow世界引擎)
    #   → CrossAttnInject(未来决策交叉注意力) → ActionHead
    ("model", "🧿 AWE·场景原生子模块", [
        {"name": "🖐 SigLIP 视触觉编码", "params": {"backbone": "siglip-base", "freeze": True,
          "tactile_dim": 4, "force_dim": 3,
          "desc": "场景原生视触觉编码: SigLIP视觉 + 力觉/触觉 原生融合 (86M 冻结; ⚠️ metaworld 力觉为模拟)"},
          },
        {"name": "🧠 H-JEPA 三层潜空间", "params": {"d_z1": 128, "d_z2": 128, "d_z3": 64,
          "desc": "z₁空间/ z₂物体/ z₃语义 三层潜表示 (场景原生融合, 非乐高拼接)"},
          },
        {"name": "🌊 zFlow 世界引擎", "params": {"gru": 128, "layers": 1,
          "desc": "GRU 预测器: 潜空间推演未来状态/接触演化 (轻量, Orin Nano 可部署)"},
          },
        {"name": "🔀 未来决策交叉注意力", "params": {"gates": "1.0/0.1/0.01",
          "desc": "预测潜状态 K/V 注入动作解码 (分层门控; 推理可剥离零开销)"},
          },
        {"name": "🖐 VLA-Touch 完整模型", "params": {}, "template": "🖐 VLA-Touch 触觉对比",
         "desc": "一键搭建 VLA-Touch 对比管道 (8节点9连线: 数据→DINOv2/Marker/DiT-B→ActionHead→Interpolant→训练→Scope)"},
        {"name": "🧿 AWE 完整模型", "params": {}, "template": "🧿 AWE 场景原生对比",
         "desc": "一键搭建 AWE 场景原生对比管道 (8节点8连线: 数据→SigLIP视触觉编码→三层潜空间→zFlow世界引擎→注入→ActionHead→训练→Scope)"},
    ]),
    # 🧠 双脑+状态机 (2026-08-10 老倪: left_right 工程封装 — src/lerobot/policies/left_right/ 8ed1c9e8)
    ("model", "🧠 双脑+状态机 (插拔)", [
        {"name": "🧠 左脑 LeftBrainMLP", "params": {
            "class": "LeftBrainMLP", "role": "连续动作生成", "in_dim": 39, "out_dim": 4, "hidden": 512,
            "structure": "Linear(39,512)→ReLU→Dropout(0.1)→Linear(512,512)→ReLU→Dropout(0.1)→Linear(512,512)→ReLU→Linear(512,4)",
            "params": "547K", "loss": "MSE (动作回归)", "optimizer": "AdamW lr=1e-4",
            "desc": "左脑: 39D obs → 4D 动作 (MLP偏置接近 act*0.3+delta*2.0, 5/8 vs 纯解析 0/8)"}},
        {"name": "🧠 右脑 RightBrainWM", "params": {
            "class": "RightBrainWM", "role": "抓取时机判断", "in_dim": "39D obs + 4D action", "hidden": 256,
            "structure": "enc: Linear(43,256)→ReLU→Linear(256,256)→ReLU; pred_next: Linear(256,39); contact_head: Linear(256,1)→sigmoid",
            "params": "87K", "contact_acc": "1.00", "loss": "MSE(next obs) + 0.5×BCE(contact)",
            "desc": "右脑: obs+action → next obs 预测 + contact 概率 (该抓了吗)"}},
        {"name": "🧠 双脑+状态机 完整模型",
         "params": {"desc": "一键加载 left_right 完整模型画布 (19节点14连线): 39D→左脑LeftBrainMLP+右脑RightBrainWM→接触判定→LeftRightPolicy状态机6阶段→完成"},
         "flow": os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                              "flows", "dual_brain_peg.json"),
         "desc": "一键加载 left_right 双脑+状态机完整模型: 抓起8/8 插入7/8 (抓起超越官方专家)"},
        {"name": "🔬 转移速度自适应实验",
         "params": {"desc": "一键加载实验总结画布 (18节点17连线): 固定0.6 vs 自适应对比 → 降波动三实验 → 物理碰撞根因 → 真机方向"},
         "flow": os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                              "flows", "transfer_adaptive.json"),
         "desc": "一键加载转移速度自适应实验 (a0f0f9cf): 抓起6-8 插入4-6, 根因=仿真物理碰撞"},
    ]),
    ("action", "动作 (11)", [
        {"name": "A00 Action输出", "params": {}},
        {"name": "A01 取料·100G",  "params": {"pos": [0.1, 0.2, 0.3]}},
        {"name": "A02 扫码·100G",  "params": {}},
        {"name": "A03 放置·100G",  "params": {"pos": [0.5, 0.6, 0.7]}},
        {"name": "A04 力控插入",   "params": {"force": 3.0}},
        {"name": "A05 推入",       "params": {"depth": 0.02}},
        {"name": "A06 取出",       "params": {}},
        {"name": "A07 翻转",       "params": {"angle": 180}},
        {"name": "A08 定位",       "params": {"precision": "0.02mm"}},
        {"name": "A09 AOI检测",    "params": {}},
        {"name": "A10 分拣",       "params": {"bin": 3}},
    ]),
    ("system", "系统 (8)", [
        {"name": "S00 任务调度", "params": {"policy": "fifo"}},
        {"name": "S01 工作流",   "params": {"file": "flow.json"}},
        {"name": "S02 数据闭环", "params": {"mode": "auto"}},
        {"name": "S03 日志",     "params": {"level": "info"}},
        {"name": "S04 W&B监控",  "params": {}},
        {"name": "S05 心跳",     "params": {"interval": 5}},
        {"name": "S06 Switch 数据源", "params": {"switch": "orin"}},
        {"name": "☑ 训练开关", "params": {"train_enabled": True},
         "desc": "checkbox: 打勾=训练 / 不打=不训练 (双击切换, 放最前边控全链路)"},
        {"name": "📄 PDF 技术选型报告", "params": {},
         "desc": "Model Zoo实验 → 11 章技术选型 PDF (概况/系统全貌/分系统功能/接口/参数/架构/功能/性价比/优劣势/视频对比/结论)"},
    ]),
    # 🏗 Z-MAX 架构分组 (2026-08-08 老倪: system2/sys12/sys11/sys0 迁移到 simulink 模块库 —
    #   主页左侧 SystemLayerCard 四层架构, 可拖入画布)
    ("system", "🏗 Z-MAX 架构 (4)", [
        {"name": "🖥 SYS2 云端训练", "params": {"desc": "云端训练 · 4090 · 大模型训练/部署 (架构顶层, L4 大脑)"}},
        {"name": "🧠 SYS12 引导系统", "params": {"desc": "SYS12 引导系统 · Z-Flow 数据流引擎 (SYS1 层)"}},
        {"name": "🖐 SYS11 动作系统", "params": {"desc": "SYS11 动作系统 · VLA-T 触觉大模型 (SYS1 层)"}},
        {"name": "🔧 SYS0 硬件驱动", "params": {"desc": "SYS0 · 硬件驱动 + 原子功能 (架构底层)"}},
    ]),
    # 🧠 模型主干组 (2026-08-08 老倪: Model Zoo所有模块都要能从左侧拖出 — SmolVLM2/DiT-B/LEW)
    ("model", "🧠 模型主干 (5)", [
        {"name": "🧠 SmolVLM2-500M", "params": {"freeze": False, "desc": "视觉语言主干 · 500M (SmolVLM2-500M-Video-Instruct)"}},
        {"name": "🧠 SmolVLM2-500M · LEW", "params": {"freeze": False, "desc": "视觉语言主干 · LEW 版 (enable_lew:true)"}},
        {"name": "🌀 DiT-B 动作解码", "params": {"diT": "B", "desc": "DiT-B 扩散动作生成器 (纯动作版)"}},
        {"name": "🌀 DiT-B 动作解码 · LEW", "params": {"diT": "B", "lew": True, "desc": "DiT-B 动作解码 · LEW 串行版"}},
        {"name": "🌐 LeWorldModel", "params": {"n_layers": 4, "desc": "LeWorldModel 世界模型 (官方 forward 串行)"}},
        # 2026-08-08 老倪: 模板名别名 (力控插入/数据闭环模板)
        {"name": "VLA-T", "params": {"desc": "VLA-T 触觉大模型 (力控插入模板)"}},
        {"name": "SmolVLA", "params": {"desc": "SmolVLA 动作模型 (AOI 检测模板)"}},
        {"name": "H-JEPA", "params": {"desc": "H-JEPA 三层潜空间 (数据闭环模板)"}},
        # 2026-08-08 飞书端: 🧩 结构条件 — 可拖入画布 (双击改 gate/state_dim)
        {"name": "🧩 结构条件", "params": {"gate": 0.5, "state_dim": 39, "dim_mode": "concat",
                                        "desc": "坐标叠加: 坐标逻辑主线(state 含光模块/孔坐标) 叠加图像背景; 训练注入, 推理可剥离"}},
    ]),
    # 🚀 训练组 (2026-08-08 老倪: Model Zoo的训练节点全部可拖)
    ("system", "🚀 训练 (7)", [
        {"name": "🚀 ACT 训练", "params": {"policy": "act", "steps": 4000, "desc": "双击 → 训练 ACT (metaworld 光模块数据)"}},
        {"name": "🚀 SmolVLA 训练", "params": {"policy": "smolvla", "steps": 4000, "desc": "双击 → 训练 SmolVLA (纯动作)"}},
        {"name": "🚀 SmolVLA+LEW 训练", "params": {"policy": "smolvla_lew", "steps": 4000, "desc": "双击 → 训练 SmolVLA+LEW"}},
        {"name": "🚀 VLA-Touch 训练", "params": {"policy": "vla_touch", "steps": 4000, "desc": "双击 → 训练 VLA-Touch (Interpolant 控制器)"}},
        {"name": "🚀 AWE 训练", "params": {"policy": "awe_zflow", "steps": 4000, "desc": "双击 → 训练 AWE-zFlow"}},
        {"name": "🎓 专家蒸馏训练", "params": {"policy": "expert_mlp", "desc": "双击 → MLP 从官方专家策略蒸馏 (最快学插拔)"}},
        {"name": "📏 官方专家基准", "params": {"policy": "expert_policy", "desc": "官方专家策略 (🏆 真值锚点 85%)"}},
    ]),
    # 🎛 CICD 环节组 (2026-08-08 老倪: CICD 主控台/仿真推理对比模板节点全覆盖)
    ("system", "🎛 CICD 环节 (6)", [
        {"name": "📥 Orin 数据源", "params": {"ip": "192.168.23.10", "fps": 30, "source": "orin",
                                            "desc": "📥 Orin 数据源 · 真实产线数据"}},
        {"name": "🔀 Switch 数据源", "params": {"switch": "orin", "desc": "双击切换 Orin/metaworld 数据源"}},
        {"name": "🧠 ACT 训练", "params": {"policy": "act", "steps": 4000, "desc": "双击 → 训练 ACT (CICD 主控台环节)"}},
        {"name": "✅ 模型验证", "params": {"desc": "③ 验证 — 流程拓扑合规检查 (validate_flow)"}},
        {"name": "📦 集成打包", "params": {"desc": "④ 集成 — 打包 checkpoint → 上传 ECS 中转"}},
        {"name": "🚚 部署 Orin", "params": {"desc": "⑤ 部署 — 部署状态检查与推送"}},
    ]),
    # 🔬 总系统节点 (2026-08-08 老倪: 总系统 Subsystem 可拖 — 双击展开Model Zoo)
    ("system", "🔬 总系统 (1)", [
    ]),
    # 🎯 Action Head 组 (2026-08-08 老倪: Model Zoo各模型 Action Head 均可拖)
    ("action", "🎯 Action Head (7)", [
        {"name": "🎯 Action Head 4D · ACT", "params": {"action_dim": 4, "chunk_size": 7, "desc": "ACT 动作头 · 输出 (B,7,4)"}},
        {"name": "🎯 Action Head 4D · SmolVLA", "params": {"action_dim": 4, "desc": "SmolVLA 动作头 · 4D"}},
        {"name": "🎯 Action Head 4D · SmolVLA+LEW", "params": {"action_dim": 4, "desc": "SmolVLA+LEW 动作头 · 4D"}},
        {"name": "🎯 Action Head · VLA", "params": {"action_dim": 4, "desc": "VLA-Touch 动作头"}},
        {"name": "🎯 Action Head · AWE", "params": {"action_dim": 4, "desc": "AWE 动作头"}},
        {"name": "🎯 Action Head 4D · MLP", "params": {"action_dim": 4, "desc": "MLP 蒸馏动作头 · 4D"}},
        {"name": "🎯 Action Head 4D · 专家", "params": {"action_dim": 4, "desc": "官方专家动作头 · 4D"}},
    ]),
    # 🧠 MLP 蒸馏 / 🧭 官方专家 结构组 (2026-08-08 老倪)
    ("model", "🧠 MLP 蒸馏 (2)", [
        {"name": "📥 全观测编码 39D", "params": {"dim": 39, "desc": "全观测编码 · 39D 状态 (robot+env)"}},
        {"name": "🔗 全连接层 512·1", "params": {"hidden": 512, "desc": "全连接层 · 512 单层 (MLP 蒸馏)"}},
    ]),
    ("model", "🧭 官方专家 (2)", [
        {"name": "🧭 位置控制律", "params": {"desc": "官方专家位置控制律 (peg-insert-side)"}},
        {"name": "🤏 夹爪状态机", "params": {"desc": "官方专家夹爪状态机 (抓取/释放)"}},
    ]),
    # 🎮 仿真推理/视频组 (2026-08-08 老倪: 每模型推理/视频节点均可拖 — 与Model Zoo行一致)
    ("action", "🎮 仿真推理/视频 (14)", [
        {"name": f"🎮 仿真推理 · {m}", "params": {"video": "infer", "model": m, "auto": True,
                                              "desc": f"🎮 仿真评估 (metaworld 非 Orin) · {m} 推理对比"}}
        for m in ["ACT", "SmolVLA", "SmolVLA+LEW", "VLA-Touch", "AWE", "MLP", "专家"]
    ] + [
        {"name": f"🎮 仿真视频 · {m}", "params": {"video": "play", "model": m,
                                              "desc": f"🎮 仿真评估 (metaworld 非 Orin) · {m} 推理视频"}}
        for m in ["ACT", "SmolVLA", "SmolVLA+LEW", "VLA-Touch", "AWE", "MLP", "专家"]
    ] + [
        # 2026-08-08 老倪: 🎥 视频显示节点 (仿真推理对比模板)
        {"name": f"🎥 视频显示 · {m}", "params": {"video": "display", "model": m,
                                              "desc": f"🎥 视频显示窗口 · {m} (推理对比模板)"}}
        for m in ["ACT", "SmolVLA", "SmolVLA+LEW"]
    ]),
    ("hardware", "硬件 (8)", [
        {"name": "H00 Orin Nano",  "params": {"ip": "192.168.23.10", "port": 8765, "fps": 30}},
        {"name": "H01 MAC",        "params": {"ip": "192.168.23.1", "port": 8769}},
        {"name": "H02 4090训练",   "params": {"host": "39.102.211.79", "port": 50054}},
        {"name": "H03 机械臂",     "params": {"model": "Z700", "dof": 6}},
        {"name": "H04 EtherCAT",   "params": {"rate": 1000}},
        {"name": "H05 相机",       "params": {"res": "480x640", "fps": 30}},
        {"name": "H06 力传感器",   "params": {"range": 50}},
        {"name": "H07 扫码枪",     "params": {}},
        # 2026-08-08 老倪: 模板名别名 (力控插入/AOI/数据闭环模板节点 — 与 H 编号条目功能相同)
        {"name": "机械臂", "params": {"model": "Z700", "dof": 6, "desc": "Z700 机械臂 (力控插入模板)"}},
        {"name": "相机", "params": {"res": "480x640", "fps": 30, "desc": "相机 (AOI 检测模板)"}},
        {"name": "Orin Nano", "params": {"ip": "192.168.23.10", "port": 8765, "fps": 30, "desc": "Orin Nano 边缘计算 (数据闭环模板)"}},
        {"name": "MAC", "params": {"ip": "192.168.23.1", "port": 8769, "desc": "MAC 中转 (数据闭环模板)"}},
        {"name": "4090训练", "params": {"host": "39.102.211.79", "port": 50054, "desc": "4090 云端训练 (数据闭环模板)"}},
    ]),
    # 📊 评估分组 (2026-08-06 老倪: Scope 放到左侧 node 库, 直接拖到主窗口)
    ("system", "📊 评估 (3)", [
        {"name": "📊 Scope 示波器", "params": {"scope": True},
         "desc": "双击 → 示波器: 训练 loss 曲线/执行效果 (Simulink Scope 对标)"},
        {"name": "📊 对比评估 Scope (仿真)", "params": {"shared": True},
         "desc": "♻ 共用: 双击 → 多模型 训练速度/精确度/鲁棒性 对比图表"},
        {"name": "🎮 仿真推理对比", "params": {"video": "all", "auto": True},
         "desc": "多模型 metaworld rollout 视频 → 窗口同步播放对比 (推理效果)"},
    ]),
    # 🌀 2026-11-20 老倪: 「SE(3) 怎么没有加到画布的工具栏按钮里」
    #   原因: 模块库的「状态空间模型」组是**按画布节点生成**的 —— 画布里有才有,
    #         且要重开工程才重建面板。这里再钉一组静态按钮, 一开控制台就在, 不必等画布。
    ("model", "🌀 流形 · 相空间 (L4)", [
        {"name": "🔷 SE(3)×S1 记忆流形", "type": "model",
         "params": {"state_space": True, "cap_level": "L4", "rate_hz": 5.0,
                    "source": "src/lerobot/middleware/nodes/impl/ss_se3_state.py",
                    "desc": "昨日 se3 服务 16 维状态: A 位置ℝ³ · B 轴S² · C 四元数S³ · D 滚转S¹ · "
                            "E 弧长相位S¹; 5Hz 只读, 供相空间通道与判据"}},
        {"name": "🌀 相空间安全通道", "type": "model",
         "params": {"state_space": True, "cap_level": "L4", "epsilon": 0.30, "alpha": 1.5, "lam": 2.0,
                    "source": "src/lerobot/manifold/phase_corridor.py",
                    "desc": "z=[e_pose/tol; e_vel/vlim] · V=½‖z‖² · τ=−α·τ_lim⊙(z_pos+z_vel) · "
                            "S¹ 相位门控 · α_eff=min(α,λ/2) ⇒ V̇≤−λV"}},
    ]),
]

# 🧩 原子技能组件区 (2026-08-09 老倪: W²-VLA Token — 从 atomic_skill_tokens.json 动态加载 9 大类)
def _repo_root_path():
    """仓库根 (frozen exe → PyInstaller 解压资源目录 _MEIPASS; 源码 → __file__ 上溯三级)
    🐛 2026-08-26: Windows exe 画布加载失败 — flows/ 路径在 frozen 下必须指向 _MEIPASS"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def _tool_script(name):
    """tools/ 脚本多候选定位 (frozen: _MEIPASS 根 / _MEIPASS/tools; 源码: 仓库 tools/)。

    🐛 2026-09-11 打包版 L4 视频导出修复: CI 把 tools/*.py 用 --add-data 放在**包根**,
      而原代码找 `_MEIPASS/tools/` → 打包版找不到生成器脚本 → L4 操作视频导出静默失败
      (用户侧表现: "L4 没有干扰视频")。
    """
    _root = _repo_root_path()
    _mp = getattr(sys, "_MEIPASS", "") or ""
    cands = [os.path.join(_root, "tools", name),
             os.path.join(_root, name),
             os.path.join(_mp, name) if _mp else "",
             os.path.join(_mp, "tools", name) if _mp else ""]
    for _c in cands:
        if _c and os.path.isfile(_c):
            return os.path.abspath(_c)
    return os.path.join(_root, "tools", name)

def _local_src_args(owner, ld, l2):
    """笔记本那一路的启动参数 —— 2026-10-17

    页面「换源」落盘在 zmax_data/cam_local_src.json: kind = builtin / usb / off。
      · off ⇒ **完全不打开本机摄像头**(--no-local --no-local2) —— 老倪: 内置摄像头要留给微信/会议软件;
        以前 USB 相机不在位时会"退回内置", 结果把笔记本内置摄像头一直独占, 微信抢不到。
    """
    try:
        with open(os.path.join(owner._repo_root(), "zmax_data", "cam_local_src.json"), encoding="utf-8") as f:
            kind = json.load(f).get("kind") or "builtin"
    except Exception:
        kind = "builtin"
    if kind == "off":
        return ["--no-local", "--no-local2"]
    return ["--local-dev", str(ld), "--local2-dev", str(l2)]


def _resolve_cam_devs():
    """按 **卡名+能力** 解析本机两路相机设备号 (笔记本彩色=MJPG / 顶视=MAXHUB) —— 别预先固定索引。

    2026-09-28 老倪现场反馈: 「笔记本内置摄像头太黑了, 而且 MAXHUB 的摄像头显示的不对,
    跟笔记本摄像头串线了」—— 根因就是两个按钮里**预先固定**了 `--local-dev 2 --local2-dev 0`:
      · /dev/video2 = 笔记本相机的 GREY(IR) 那一路 ⇒ 无红外照明时整幅近黑(实测 mean≈6/255);
      · /dev/video0 = **笔记本彩色**那一路, 却被当成 MAXHUB ⇒ 两格串线
        (实测两格 label 都是 "Integrated RGB Camera");视频顺序还会随重启变。
    统一走 tools/cam_dev_resolve.py 的实测判据(彩色=支持 MJPG 的笔记本相机 / 顶视=卡名含 MAXHUB);
    解析失败退回 (0, -1) —— 绝不把两路指到同一台设备(独占会无法打开)。
    """
    import subprocess
    lo, l2 = 0, -1
    try:
        _r = subprocess.run([sys.executable, _tool_script("cam_dev_resolve.py")],
                            capture_output=True, text=True, timeout=25)
        for _ln in (_r.stdout or "").splitlines():
            _k, _, _v = _ln.partition("=")
            if _k == "LOCAL" and _v.strip().lstrip("-").isdigit():
                lo = int(_v)
            elif _k == "LOCAL2" and _v.strip().lstrip("-").isdigit():
                l2 = int(_v)
    except Exception:                                                            # noqa: BLE001
        pass
    if l2 == lo:
        l2 = -1
    return lo, l2


def _load_skill_library_groups():
    """加载原子技能 token 库 → LIBRARY 分组 (每大类一组, 每条技能一个组件)
    技能组件拖入画布 → 连 🧩结构条件 → 进 SYS1 → 导出 action JSON"""
    import os as _os, json as _j
    p = _os.path.join(_repo_root_path(), "flows", "atomic_skill_tokens.json")
    try:
        data = _j.load(open(p, encoding="utf-8"))
        skills = data.get("skills", [])
    except Exception:
        return []
    from collections import OrderedDict
    by_cat = OrderedDict()
    for s in skills:
        by_cat.setdefault(s["category"], []).append(s)
    groups = []
    for cat, items in by_cat.items():
        entries = []
        for s in items:
            entries.append({
                "name": f"🧩 {s['skill_id']} {s['name'][:16]}",
                "params": {
                    "skill_id": s["skill_id"],
                    "tokens": s.get("tokens", {}),
                    "action": s.get("action", "operate"),
                    "modalities": s.get("modalities", []),
                    "encoding": s.get("encoding", {}),
                    "gate": s.get("gate", 0.5),
                    "desc": s.get("desc", "")[:80],
                },
            })
        groups.append(("skill", f"🧩 原子技能 · {cat} ({len(items)})", entries))
    return groups

# 🧩 2026-08-09 老倪: 原子技能组件区 — 从 atomic_skill_tokens.json 动态加载 (W²-VLA Token)
# (原 `LIBRARY += ...` 已改为组合函数 _compose_library, 见下方)


# 🧮 状态空间模型组件区 (2026-08-18 老倪: 画布全部节点 → 库中一一对应,
#   数据源唯一 = flows/state_space_obs.json — 改画布即同步库, 杜绝手抄漂移)
def _flows_path(name):
    """flows/ 唯一依据多候选定位 —— 修「状态空间模型画布加载失败」(2026-09-26 老倪报)

    根因: 画布/库加载原来只拼 `_repo_root_path()/flows/<name>`。仓库被并行线切到别的分支时
    (实测 /home/ubuntu/zmax 在 mac-hw 分支) 那个检出**没有 flows/ 目录**
    → 状态空间画布 load_flow_file 直接失败 → 弹「状态空间模型画布加载失败」(用户看不到画布)。
    修法: 环境变量 > 本检出 > main worktree > 默认检出 > 打包 _MEIPASS, 命中即用 (找不到仍返回原路径, 零回退)。
    """
    if getattr(sys, "frozen", False):
        _mp = getattr(sys, "_MEIPASS", "") or ""
        # 🔴 2026-11-08 Windows 包实测: 打包后 `src/…/flows/state_space_obs.json` 与 `flows/state_space_obs.json`
        #   是**两份独立拷贝**(源码里是软链, 同一个文件)。写盘走 config_import.canvas_path() → 写的是 src 那份,
        #   而这里原来只读 flows/ 那份 ⇒ 打开总工程后画布永远是 0 个节点(小静静实测, 工程文件里明明 94 节点)。
        #   修法: 冻结态**先读 src 那份(可写的那份, 与写盘同源)**, flows/ 只作兜底。
        cands = [os.path.join(_mp, "src", "lerobot", "engineering", "flows", name),
                 os.path.join(_mp, "flows", name)]
    else:
        cands = [os.path.join(_repo_root_path(), "flows", name),
                 os.path.join("/home/ubuntu/zmax", "flows", name),
                 os.path.join(os.environ.get("ZMAX_FORK", "/home/ubuntu/zmax/external/lerobot-smolvla-lew"), "flows", name)]
    env = os.environ.get("ZMAX_FLOWS_DIR") or os.environ.get("ZMAX_FLOWS")
    if env:
        cands.insert(0, os.path.join(env, name))
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return cands[0]


def _load_state_space_library_group(nodes=None):
    """状态空间画布节点 → LIBRARY 一组

    数据源: nodes 给了就用**画布内存里的节点** (老倪 2026-10-09: 「所有节点都要与模块库同步」→
    画布上刚拖进来的节点也得在库里, 不能等存盘); 没给才回落到画布 JSON。
    """
    if nodes is None:
        import os as _os, json as _j
        p = _flows_path("state_space_obs.json")
        try:
            data = _j.load(open(p, encoding="utf-8"))
            nodes = data.get("nodes", [])
        except Exception:
            return []
    entries = []
    for n in nodes:
        params = dict(n.get("params", {}))
        params.setdefault("state_space", True)
        params["desc"] = params.get("desc", "")[:100]
        entries.append({"name": n.get("name", "?"),
                        "type": n.get("type", "model"),
                        "params": params})
    return [("model", f"🧮 状态空间模型 ({len(nodes)}节点)", entries)]


# 📚 2026-10-09 老倪: 「没有联系的模块, 或者没有关联的, 都删掉」
#   模块库 = 静态条目 + 原子技能(注册表驱动) + 状态空间画布(JSON 驱动), 再按 curation 名单剔除。
def _library_curation_path():
    return os.path.join(_repo_root_path(), "config", "library_curation.json")


def _load_library_curation():
    """{'removed': [{'group','name','why','ts'}]} —— 删掉的模块库条目 (删 = 写这里, 可还原)"""
    try:
        d = json.load(open(_library_curation_path(), encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:                                                            # noqa: BLE001
        return {}


def _save_library_curation(d):
    p = _library_curation_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return p


def remove_library_entry(group, name, why="用户从模块库移除"):
    """⛔ 从模块库移除一条 (写 curation 文件) —— 返回 True/False"""
    d = _load_library_curation()
    rm = d.setdefault("removed", [])
    if not any(x.get("group") == group and x.get("name") == name for x in rm):
        rm.append({"group": group, "name": name, "why": why,
                   "ts": time.strftime("%Y-%m-%d %H:%M:%S")})
        _save_library_curation(d)
    return True


def _apply_library_curation(lib):
    d = _load_library_curation()
    rm = {(x.get("group"), x.get("name")) for x in (d.get("removed") or [])}
    if not rm:
        return lib
    out = []
    for t, g, items in lib:
        keep = [it for it in items if (g, it.get("name")) not in rm]
        if keep:
            out.append((t, g, keep))
    return out


def _compose_library(nodes=None):
    """📚 模块库 = 静态 + 原子技能(注册表) + 状态空间画布(内存优先/JSON 保障) − curation 删除名单"""
    lib = list(LIBRARY_STATIC)
    try:
        lib += _load_skill_library_groups()
    except Exception:                                                            # noqa: BLE001
        pass      # 技能库缺失不影响模块库其余部分
    try:
        lib += _load_state_space_library_group(nodes)
    except Exception:                                                            # noqa: BLE001
        pass      # 状态空间库缺失不影响模块库其余部分
    return _apply_library_curation(lib)


LIBRARY = _compose_library()

# 🌐 2026-08-09 老倪: LIBRARY 模块 → 稳定序号 (模块库按钮与画布节点 ID 一致)
LIBRARY_SEQ = {}


def _recompute_lib_seq():
    """模块库条目 → 稳定序号 (与画布节点 ID 同源; 库变了要重算)"""
    global LIBRARY_SEQ, _lib_seq
    LIBRARY_SEQ = {}
    _lib_seq = 0
    for _gtype, _gname, _items in LIBRARY:
        for _it in _items:
            _lib_seq += 1
            LIBRARY_SEQ[_it["name"]] = _lib_seq
_recompute_lib_seq()


def _rebuild_library_globals(nodes=None):
    """📚 画布/注册表变了 → 重算 LIBRARY + LIBRARY_SEQ (面板再 _rebuild 就同步了)

    nodes: 传画布内存节点 ⇒ 没存盘的节点也同步进库 (老倪: 所有节点都要与模块库同步)
    """
    global LIBRARY
    LIBRARY = _compose_library(nodes)
    _recompute_lib_seq()
    return len(LIBRARY)


# 🐛 2026-08-09 老倪: 模板节点名也注册 (总系统 SYS1动作系统/数据集合 等在 LIBRARY 无对应 → 画布回退随机撞号)
for _app in REFERENCE_APPS:
    for _n in _app[1]:
        _nm = _n[1]
        if _nm and _nm not in LIBRARY_SEQ:
            _lib_seq += 1
            LIBRARY_SEQ[_nm] = _lib_seq
# 🐛 2026-08-09 老倪: CICD 流水线环节也注册 (采集/训练/验证/集成/部署/推理 — sid 是字符串)
for _st in ("① 采集", "② 训练", "③ 验证", "④ 集成", "⑤ 部署", "⑥ 推理"):
    if _st not in LIBRARY_SEQ:
        _lib_seq += 1
        LIBRARY_SEQ[_st] = _lib_seq


def lib_seq_of(name):
    """模块/模板 name → 稳定序号 (未找到 → None)"""
    return LIBRARY_SEQ.get(name)


_ID_SEQ = [0]
_ID_ALPHA = "abcdefghijklmnopqrstuvwxyz0123456789"


def _id_suffix(n, width):
    """n → 定长 base36 小写串 (与 web 同字母表, 长度 = 原实现的随机位数)"""
    s = ""
    while len(s) < width:
        s = _ID_ALPHA[n % 36] + s
        n //= 36
    return s


def gen_id():
    """节点 id: n + 时间戳 + 3位随机 (与 web 同规则)
    🐛 2026-09-27: 原实现纯随机 3 位 (36³=46656), 同一毫秒内批量建节点会**撞 id** ——
       实测「文件 86 节点 / 渲染 85 节点」(self._items 按 id 键, 撞了就少一个, 且不报错)。
       修法: 样式不变, 同 ms 内用自增序号代替随机 ⇒ 进程内唯一 (跨 ms 由时间戳前缀区分)。
       序号取模 46656 = 原随机空间大小 ⇒ 长度/字母表与原实现完全一致。"""
    t = int(time.time() * 1000)
    _ID_SEQ[0] = (_ID_SEQ[0] + 1) % 46656
    return "n%d%s" % (t, _id_suffix(_ID_SEQ[0], 3))


# ── 深色对话框 QSS (2026-08-05 老倪: 训练配置对话框黑字看不清 → 统一深底白字) ──
_DLG_DARK_QSS = """
QDialog { background:#0d1117; }
QLabel { color:#e6edf3; font-size:11pt; }
QLabel#dim { color:#8b949e; font-size:11pt; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {
    background:#010409; color:#e6edf3; border:1px solid #30363d; border-radius:6px;
    padding:4px 8px; min-height:22px; selection-background-color:#1f6feb; }
QComboBox::drop-down { border:none; width:22px; }
QComboBox QAbstractItemView { background:#161b22; color:#e6edf3; selection-background-color:#1f6feb; }
QPushButton { background:#21262d; color:#e6edf3; border:1px solid #30363d; border-radius:6px;
    padding:6px 14px; font-size:11pt; font-weight:600; }
QPushButton:hover { border-color:#00d4aa; }
QDialogButtonBox QPushButton { min-width:72px; }
"""


def link_id():
    """连线 id: l + 时间戳 + 2位 (原样式)
    🐛 2026-09-27: 原 2 位随机 (36²=1296) 批量建线必撞 —— 撞了 `del_link` 撤销会**一次删掉两条线**
       (撤销按 l["id"] 过滤)。改自增序号, 样式/长度不变。"""
    t = int(time.time() * 1000)
    _ID_SEQ[0] = (_ID_SEQ[0] + 1) % 1296
    return "l%d%s" % (t, _id_suffix(_ID_SEQ[0], 2))


# ════════════════════════════════════════════════════════════════
# 📊 状态空间仿真 Scope — 波形窗口 (2026-08-18 老倪: 操作视频节点改为 Scope 内容)
# 显示最近一次仿真的时间序列: 距离/前馈指令/残差/接触概率 + 阶段切换标记
# ════════════════════════════════════════════════════════════════
import numpy as np   # 🐛 Scope 绘图需要 (文件顶部无 numpy import)

def _tq(parent):
    """⏱ 精确 timer (PreciseTimer) — 🐛 2026-08-18: CoarseTimer 默认批处理合并
    → activateTimers 批次内 NULL receiver 竞态; PreciseTimer 单独调度无批次"""
    t = QTimer(parent)
    t.setTimerType(Qt.PreciseTimer)
    return t


def _oneshot(parent, ms, fn):
    """🔔 一次性 timer (挂 parent) — 🐛 2026-08-18: QTimer.singleShot 内部 timer 无 parent,
    PyQt5 5.15.14 + Py3.12 wrapper GC 竞态 → NULL receiver SIGSEGV; 实例化挂 parent 根治"""
    t = _tq(parent)
    t.setSingleShot(True)
    t.timeout.connect(fn)
    t.start(ms)
    return t


class StateSpaceScopeDialog(QDialog):
    """📊 状态空间仿真 Scope — 2x2 子图 (距离/前馈/残差/接触概率 vs 时间) + 阶段切换竖线"""

    def __init__(self, tr, parent=None):
        super().__init__(parent)
        self._tr = tr
        self.setWindowTitle("仿真波形 · 状态空间")
        # 🐛 2026-08-18 老倪: 窗口要"大一点看得更详细" — 初始 1280x820, 可最大化/自由调整
        self.setMinimumSize(1024, 700)
        self.resize(1280, 820)
        self.setSizeGripEnabled(True)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.setStyleSheet("QDialog { background:#0d1117; }")
        self._stages = tr.get("stage", [])
        self._t = np.asarray(tr.get("t", []), dtype=float)
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint
                            | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint)
        self._cursor = None   # 🔭 2026-09-05: 播放光标 (set_cursor 推进, 波形随运行增长)

    def set_cursor(self, idx):
        """🔭 播放光标: 只画到第 idx 步 (与 3D/画布同一游标, 波形逐帧增长)"""
        try:
            self._cursor = int(idx)
            self.update()
        except Exception:
            pass

    def paintEvent(self, ev):
        # 🐛 2026-08-18: paintEvent 必须 try — PyQt5 虚函数重写里 Python 异常
        # → qFatal → abort (Segmentation fault 实锤, 与 resizeEvent 同款坑)
        try:
            self._paint(ev)
        except Exception:
            try:
                p = QPainter(self)
                p.fillRect(self.rect(), QColor("#0d1117"))
                p.setPen(QColor("#8b949e"))
                p.drawText(self.rect(), Qt.AlignCenter, "绘图异常")
                p.end()
            except Exception:
                pass

    def _paint(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#0d1117"))
        if len(self._t) < 2:
            p.setPen(QColor("#8b949e"))
            p.drawText(self.rect(), Qt.AlignCenter,
                       "暂无仿真数据 — 先点「▶ 运行」跑一次状态空间仿真")
            p.end()
            return
        r = self.rect().adjusted(12, 12, -12, -40)
        # 🔭 2026-09-05 播放光标: set_cursor(idx) → 波形随运行增长 (与 3D/画布同帧)
        # 🚀 2026-09-08 老倪: 时间轴光标 — 通用格改全量时间轴: 已播亮 / 未播暗 + 播放头竖线
        #   (播放/暂停/结束时一眼看到当前时间在总时间线上的位置与阶段)
        _cursor = getattr(self, "_cursor", None)
        _k = len(self._t)
        if _cursor is not None:
            _k = min(max(1, int(_cursor) + 1), _k)
        _tv = self._t[:_k]
        _playing = _cursor is not None and _k < len(self._t)
        # 🎯 2026-09-04 老倪(0.5mm/0.5s 验收): 插深剩余/横向错位 波形 + 底部验收摘要
        _rem_all = np.asarray(self._tr.get("mani_rem", []), dtype=float)
        _dp_all = np.asarray(self._tr.get("mani_dperp", []), dtype=float)
        _rem = _rem_all[:_k]
        _dperp = _dp_all[:_k]
        # 插入段窗口: 插深剩余首次 <20mm → 当前帧
        _i0 = int(np.argmax(_rem < 0.020)) if _rem.size and np.any(_rem < 0.020) else 0
        _T_ins = float(_tv[-1] - _tv[_i0]) if _rem.size else 0.0
        _dperp_end = float(_dperp[-1] * 1000) if _dperp.size else float("nan")
        _rem_end = float(_rem[-1] * 1000) if _rem.size else float("nan")
        _pass_t = _T_ins < 0.5
        _pass_p = (_dperp_end < 0.5) if np.isfinite(_dperp_end) else False
        _done = bool((self._tr.get("done") or [False])[_k - 1]) if _k else False
        # 2x4 子图: 距离/前馈/残差/接触 + 法向偏离/η + 插深剩余(mm)/横向错位(mm)
        # 🐛 2026-09-05: 真实化轨迹无 mani_* 信号 → 空数组会让 np.min 崩 "绘图异常" → 空则格内提示
        # 🚀 09-08: 前 6 格传**全量**信号 (时间轴光标用); 后 2 格 (插深放大) 仍截断到播放帧
        _t_all = self._t
        plots = [
            ("距离孔位 (m) ↓ 越小越好", np.asarray(self._tr["dist"]), "#58a6ff", {}),
            ("前馈指令 |u_ff|", np.asarray(self._tr["u_ff"]), "#d29922", {}),
            ("残差 |r|", np.asarray(self._tr["residual"]), "#f0883e", {}),
            ("接触概率 ↑ 越高越贴住", np.asarray(self._tr["contact_p"]), "#3fb950", {}),
            ("接触流形 · 法向偏离", np.asarray(self._tr.get("mani_risk", []), dtype=float), "#ff7b72", {}),
            ("性能流形 · 耦合效率 η", np.asarray(self._tr.get("mani_eta", []), dtype=float), "#a371f7", {}),
            ("插深剩余 (mm) ↓ 到 0 才算插到位 · 阈 0.5", _rem, "#00d4aa", {"mm": True, "thr": 0.0005, "ins": True}),
            ("横向错位 (mm) · 0=正对中线 · 阈 0.5", _dperp, "#ffd700", {"mm": True, "thr": 0.0005, "ins": True}),
        ]
        gw, gh = r.width() / 4, r.height() / 2
        for i, (title, y, color, opt) in enumerate(plots):
            x0 = r.left() + (i % 4) * gw + 8
            y0 = r.top() + (i // 4) * gh + 8
            w, h = gw - 16, gh - 16
            # 边框 + 标题
            p.setPen(QColor("#30363d"))
            p.drawRect(int(x0), int(y0), int(w), int(h))
            p.setPen(QColor("#e6edf3"))
            f = QFont("WenQuanYi Micro Hei", 14); f.setBold(True)
            p.setFont(f)
            p.drawText(int(x0 + 8), int(y0 + 20), title)
            _ins = bool(opt.get("ins"))
            if _ins:
                # ── 插深/错位放大格 (老逻辑): 播放前缀内 插段局部窗 ──
                _t, _y = _tv, y
                if _rem.size and _i0 > 0:
                    _sl = slice(int(max(0, _i0 - 8)), len(_t))
                    _t = _t[_sl]
                    _y = _y[_sl]
                if len(_t) < 2:
                    continue
                t0, t1 = float(_t[0]), float(_t[-1])
            else:
                # ── 通用格 (09-08): 全量时间轴, 已播亮/未播暗 + 播放头竖线 ──
                _t, _y = _t_all, y
                t0, t1 = float(_t[0]), float(_t[-1])
            if y.size == 0:      # 🐛 2026-09-05: 真实化轨迹无流形信号 → 格内提示而非 np.min 崩溃
                p.setPen(QColor("#8b949e"))
                p.setFont(QFont("WenQuanYi Micro Hei", 12))
                p.drawText(int(x0), int(y0 + 46), "该轨迹未采集此信号")
                continue
            ymin, ymax = float(np.min(_y)), float(np.max(_y))
            if opt.get("mm"):
                # 🐛 2026-10-10: 原预先固定 ymin=0 + ymax=percentile*1.2 —— 对**带符号**信号 (横向错位可为负)
                #   会算出 ymax<ymin ⇒ Y(v) 映射整体翻转, 曲线画到框外/看着"颠倒了"。
                #   改: 视窗覆盖 0 与数据两端, 且强制 ymax>ymin。
                _mm = _y * 1000.0
                ymin = min(0.0, float(np.min(_mm)) * 1.2)
                ymax = max(0.0, float(np.max(_mm)) * 1.2)
                if ymax - ymin < 2.0:
                    ymax = ymin + 2.0                 # 至少 2mm 视窗, 保证分量非退化
                _y = _mm
            else:
                if ymax - ymin < 1e-9:
                    ymax = ymin + 1.0
            def X(t): return x0 + 8 + (t - t0) / (t1 - t0) * (w - 16)
            def Y(v): return y0 + h - 16 - (v - ymin) / (ymax - ymin) * (h - 28)
            # 网格
            p.setPen(QColor("#1e2740"))
            for gy in range(3):
                v = ymin + (ymax - ymin) * gy / 2
                p.drawLine(int(X(t0)), int(Y(v)), int(X(t1)), int(Y(v)))
            p.setPen(QColor("#8b949e"))
            p.setFont(QFont("WenQuanYi Micro Hei", 12))
            if opt.get("mm"):
                p.drawText(int(x0 + 8), int(y0 + h - 4), f"0 — {ymax:.1f} mm")
            else:
                p.drawText(int(x0 + 8), int(y0 + h - 4), f"{ymin:.3f} — {ymax:.3f}")
            p.drawText(int(x0 + w - 46), int(y0 + h - 4), "t (s)")
            # 阈值线 (0.5mm, 红虚线 + 标注)
            if opt.get("thr"):
                _thr_v = float(opt["thr"]) * 1000.0
                if ymin <= _thr_v <= ymax:
                    p.setPen(QPen(QColor("#ff4444"), 1.5, Qt.DashLine))
                    p.drawLine(int(X(t0)), int(Y(_thr_v)), int(X(t1)), int(Y(_thr_v)))
                    p.setPen(QColor("#ff4444"))
                    p.setFont(QFont("WenQuanYi Micro Hei", 11))
                    p.drawText(int(x0 + 8), int(Y(_thr_v) - 4), "0.5mm 验收线")
            # ── 播放头: 全量轴时已播亮/未播暗 + 当前时间竖线; 插深格无全量轴 → 竖线在窗右端 ──
            _kk = min(_k, len(_y)) if not _ins else len(_y)
            if not _ins and _cursor is not None and len(_y) > 1:
                # 未播段 (暗色细线) — 时间轴光标让"现在走到哪"一目了然
                if _kk < len(_y):
                    pen_tail = QPen(QColor(color), 1.2)
                    pen_tail.setStyle(Qt.DashLine)
                    _c_tail = QColor(color); _c_tail.setAlpha(90)
                    pen_tail.setColor(_c_tail)
                    p.setPen(pen_tail)
                    _path_t = QPainterPath()
                    _j0 = int(max(1, _kk))
                    _path_t.moveTo(X(float(_t[_j0 - 1])), Y(float(_y[_j0 - 1])))
                    for tt, vv in zip(_t[_j0:], _y[_j0:]):
                        _path_t.lineTo(X(float(tt)), Y(float(vv)))
                    p.drawPath(_path_t)
                # 当前时间竖线 (播放头)
                _xc = X(float(_t[min(int(_kk), len(_t) - 1)]))
                p.setPen(QPen(QColor("#00d4aa"), 2))
                p.drawLine(int(_xc), int(y0 + 16), int(_xc), int(y0 + h - 16))
                p.setPen(QColor("#00d4aa"))
                p.setFont(QFont("WenQuanYi Micro Hei", 11, QFont.Bold))
                p.drawText(int(_xc - 8), int(y0 + 14),
                           f"t={_t[min(int(_kk), len(_t) - 1)]:.2f}s")
            # 曲线 (已播段: 亮色; 插深格: 播放前缀)
            pen = QPen(QColor(color), 2.5)
            p.setPen(pen)
            path = QPainterPath()
            _j0 = 1 if _kk >= 1 else 0
            if _kk >= 1:
                path.moveTo(X(float(_t[0])), Y(float(_y[0])))
                for tt, vv in zip(_t[_j0:_kk], _y[_j0:_kk]):
                    path.lineTo(X(float(tt)), Y(float(vv)))
                p.drawPath(path)
            # 插入段时长标注 (插深格)
            if opt.get("ins") and i == 6:
                p.setPen(QColor("#00d4aa"))
                p.setFont(QFont("WenQuanYi Micro Hei", 12, QFont.Bold))
                p.drawText(int(x0 + w - 170), int(y0 + 20),
                           f"插入段 {_T_ins:.2f}s (<0.5s: {'✅' if _pass_t else '❌'})")
            # 阶段切换竖线 + 标签 (第一子图画, 只画已播放区间)
            if i == 0:
                p.setPen(QPen(QColor("#ffd700"), 1, Qt.DashLine))
                last = None
                for j, st in enumerate(self._stages[:_k]):
                    s = st.replace("阶段 ", "")
                    if s != last:
                        last = s
                        p.drawLine(int(X(self._t[j])), int(y0 + 16),
                                   int(X(self._t[j])), int(y0 + h - 16))
                        p.setPen(QColor("#d29922"))
                        p.drawText(int(X(self._t[j]) + 3), int(y0 + 14), s[:2])
                        p.setPen(QPen(QColor("#ffd700"), 1, Qt.DashLine))
        # 🏆 底部验收摘要 (2026-09-04 老倪: 只看一件事 — 能不能插入 + 时间<0.5s + 偏差<0.5mm)
        if _playing:
            p.setPen(QColor("#58a6ff"))
            p.setFont(QFont("WenQuanYi Micro Hei", 15, QFont.Bold))
            p.drawText(int(r.left() + 16), int(r.bottom() + 30),
                       f"▶ 运行播放中 t={_tv[-1]:.2f}s · 波形随引擎真实逐帧增长 (同一游标与 3D/画布同步)")
        else:
            _verdict = "✅ 插入成功" if (_done and _pass_t and _pass_p) else "❌ 未达标"
            p.setPen(QColor("#00d4aa") if "✅" in _verdict else QColor("#ff4444"))
            p.setFont(QFont("WenQuanYi Micro Hei", 15, QFont.Bold))
            if not _rem.size:
                _sum = f"{_verdict} · 该轨迹未采集插深/错位信号 (真实化轨迹仅引擎快演含流形格)"
            else:
                _sum = (f"{_verdict} · 总用时 {_tv[-1]:.2f}s · 插入段 {_T_ins:.2f}s (<0.5s) · "
                        f"末横向错位 {_dperp_end:.2f}mm (<0.5mm) · 插深剩余 {_rem_end:.2f}mm")
            p.drawText(int(r.left() + 16), int(r.bottom() + 30), _sum)
        # 🧭 2026-10-10: 轴方向自证 — 免得"距离/插深 从大到小画"被误读成图颠倒了
        p.setPen(QColor("#8b949e"))
        p.setFont(QFont("WenQuanYi Micro Hei", 12))
        p.drawText(int(r.right() - 560), int(r.bottom() + 30),
                   "轴约定: Y 向上 = 值增大 · 距离/插深剩余/横向错位 都是「越小越到位」· 接触概率「越大越贴住」")
        p.end()


# ════════════════════════════════════════════════════════════════
# 🎥 操作视频 — 独立大窗口播放 (2026-08-18 老倪: 画布内嵌小窗又小又卡 → 双击弹大窗口)
# 自包含: 后台抽帧(缓存秒开) + 100ms 轮播 + 上/下一个 + 转正 + 暂停 + 可调大小/最大化
# ════════════════════════════════════════════════════════════════
class MLPRolloutDialog(QDialog):
    """🎥 MLP 操作视频播放窗 — QLabel 显示帧, 缩放适配窗口, resize 不卡"""

    _frames_ready = pyqtSignal(str)   # 后台抽帧完成 → 主线程刷新

    def __init__(self, cands, repo_root, parent=None):
        super().__init__(parent)
        self._cands = list(cands)
        self._root = repo_root
        self._vidx = 0          # 当前视频序号
        self._idx = 0           # 当前帧序号
        self._frames = []       # 帧文件名列表
        self._frames_dir = ""
        self._loading = False
        # 🎯 2026-08-23 静静: 播放器不再默认 180° — metaworld render 已输出 top-down 正确方向
        #   (mujoco renderer.py 第245行 flipud 实证; verify_all_orient.py 验证 4 个视频全是 top-down)。
        #   原 _rot=180 是 08-19 针对旧 Pillow 手绘 state_space 视频(画面反)的历史遗留,
        #   现换成 metaworld 渲染视频后反而把正确画面转倒置(用户报"需上下+左右翻转才能摆正")。
        self._rot = 0
        self._mirror = False
        self._flip_v = False   # 🐛 2026-08-18: 上下翻转 (字体上下颠倒时用, 组合调到字正画面正)
        self._playing = True
        self._pm = None         # 当前帧原始 pixmap (旋转前)
        self._pm_name = ""
        self.setWindowTitle("操作视频 · 状态空间 (MLP 同构策略)")
        # 🐛 2026-08-18 老倪: 窗口要"大一点看得更详细" — 初始 1280x820, 可最大化/自由调整
        self.setMinimumSize(1024, 700)
        self.resize(1280, 820)
        self.setSizeGripEnabled(True)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.setStyleSheet("QDialog { background:#0d1117; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self._lbl_title = QLabel("")
        self._lbl_title.setStyleSheet(
            "color:#e6edf3; font-size:7.5pt; font-weight:600; padding:2px 6px;")
        lay.addWidget(self._lbl_title)
        self._lbl_video = QLabel()
        self._lbl_video.setAlignment(Qt.AlignCenter)
        self._lbl_video.setStyleSheet(
            "background:#000000; border:1px solid #30363d; border-radius:4px;")
        self._lbl_video.setMinimumSize(400, 300)
        lay.addWidget(self._lbl_video, 1)
        h = QHBoxLayout()
        h.setSpacing(8)
        b_prev = QPushButton("上一个")
        b_tog = QPushButton("暂停")
        b_next = QPushButton("下一个")
        b_rot = QPushButton("旋转 90°")
        b_mir = QPushButton("左右翻转")
        b_flip = QPushButton("上下翻转")
        b_prev.clicked.connect(self._prev)
        b_tog.clicked.connect(self._toggle)
        b_next.clicked.connect(self._next)
        b_rot.clicked.connect(self._rot90)
        b_mir.clicked.connect(self._mirror_toggle)
        b_flip.clicked.connect(self._flipv_toggle)
        _BSS = ("QPushButton{background:#21262d;color:#e6edf3;border:1px solid #30363d;"
                "border-radius:4px;padding:6px 14px;font-size:11pt;}"
                "QPushButton:hover{background:#30363d;}")
        for b in (b_prev, b_tog, b_next, b_rot, b_mir, b_flip):
            b.setStyleSheet(_BSS)
            h.addWidget(b)
        h.addStretch()
        lay.addLayout(h)
        # ⏱ PreciseTimer 挂 parent (防 NULL receiver 铁律)
        self._timer = _tq(self)
        self._timer.timeout.connect(self._tick)
        self._frames_ready.connect(self._on_frames_ready)
        self._timer.start(100)
        self._load_frames(0)

    # ── 帧加载 (后台线程抽帧, 缓存秒开) ──
    def _load_frames(self, vidx):
        try:
            self._vidx = vidx
            src = self._cands[vidx]
            self._loading = True
            self._lbl_title.setText(f"{os.path.basename(src)} 加载中…")
            cache = os.path.join(self._root, "reports",
                                 "_mlp_cache_" + os.path.splitext(os.path.basename(src))[0])
            if os.path.isdir(cache) and len(os.listdir(cache)) > 10:
                self._frames_dir = cache
                self._frames = sorted(os.listdir(cache))
                self._idx = 0
                self._loading = False
                self._show()
                return
            import threading
            import subprocess as _sp

            def _work():
                try:
                    tmp = cache + "_tmp"
                    if os.path.isdir(tmp):
                        for f in os.listdir(tmp):
                            os.remove(os.path.join(tmp, f))
                    else:
                        os.makedirs(tmp, exist_ok=True)
                    r = _sp.run(["ffmpeg", "-y", "-i", src, "-vsync", "0",
                                 os.path.join(tmp, "f_%04d.png")],
                                capture_output=True, timeout=120)
                    if r.returncode != 0:
                        self._frames_ready.emit("")
                        return
                    if os.path.isdir(cache):
                        for f in os.listdir(cache):
                            os.remove(os.path.join(cache, f))
                    else:
                        os.makedirs(cache, exist_ok=True)
                    for f in os.listdir(tmp):
                        os.replace(os.path.join(tmp, f), os.path.join(cache, f))
                    os.rmdir(tmp)
                    self._frames_ready.emit(os.path.basename(src))
                except Exception:
                    self._frames_ready.emit("")

            threading.Thread(target=_work, daemon=True).start()
        except Exception:
            self._loading = False

    def _on_frames_ready(self, name):
        try:
            if not name:
                self._lbl_title.setText("抽帧失败")
                self._loading = False
                return
            cache = os.path.join(self._root, "reports",
                                 "_mlp_cache_" + os.path.splitext(name)[0])
            self._frames_dir = cache
            self._frames = sorted(os.listdir(cache))
            self._idx = 0
            self._loading = False
            self._show()
        except Exception:
            self._loading = False

    # ── 渲染 (缩放适配窗口, resize 不卡) ──
    def _show(self):
        try:
            if not self._frames:
                return
            fp = os.path.join(self._frames_dir, self._frames[self._idx])
            self._pm = QPixmap(fp)
            self._pm_name = os.path.basename(self._cands[self._vidx])
            self._render()
        except Exception:
            pass

    def _render(self):
        try:
            pm = self._pm
            if pm is None or pm.isNull():
                return
            # 🐛 2026-08-18: 180° 旋转 = 水平+垂直镜像 — 用 QImage.mirrored (快速位图),
            # QPixmap 没有 mirrored 方法 (AttributeError 被吞 → 黑屏实锤!)
            # 🐛 2026-08-19: 90/270° 旋转播放中必须用 Fast — Smooth 每帧全像素插值
            #   (100ms tick × 780x480) = 用户报"很卡"根因; 暂停时才 Smooth
            _rot_mode = Qt.FastTransformation if self._playing else Qt.SmoothTransformation
            if self._rot == 180:
                pm = QPixmap.fromImage(pm.toImage().mirrored(True, True))
            elif self._rot:
                pm = pm.transformed(QTransform().rotate(self._rot), _rot_mode)
            if self._mirror:
                pm = QPixmap.fromImage(pm.toImage().mirrored(True, False))
            if self._flip_v:
                pm = QPixmap.fromImage(pm.toImage().mirrored(False, True))
            sz = self._lbl_video.size()
            if sz.width() > 20 and sz.height() > 20:
                # 🐛 2026-08-18: 播放中用 Fast 缩放 (10fps 软渲染不掉帧), 暂停/翻转时 Smooth
                mode = Qt.FastTransformation if self._playing else Qt.SmoothTransformation
                pm = pm.scaled(sz, Qt.KeepAspectRatio, mode)
            self._lbl_video.setPixmap(pm)
            self._lbl_title.setText(
                f"{self._pm_name} · {self._idx+1}/{len(self._frames)} · "
                f"{pm.width()}x{pm.height()}")
        except Exception:
            pass

    def resizeEvent(self, ev):
        """🐛 2026-08-18: resizeEvent 必须 try — PyQt5 虚函数重写里 Python 异常
        → sipQDialog::resizeEvent → qFatal → abort (Segmentation fault 实锤!)"""
        try:
            super().resizeEvent(ev)
            self._render()
        except Exception:
            pass

    # ── 轮播 (播完一圈自动循环, 🐛 2026-08-18: 不再自动暂停 — 用户误以为阻塞) ──
    def _tick(self):
        if self._loading or not self._frames:
            return
        self._idx += 1
        if self._idx >= len(self._frames):
            self._idx = 0   # 循环播放
        self._show()

    def mouseDoubleClickEvent(self, e):
        """双击画面 = 重播/暂停切换"""
        if not self._playing:
            self._timer.start(100)
            self._playing = True
        else:
            self._toggle()
        e.accept()

    def _toggle(self):
        if self._timer.isActive():
            self._timer.stop()
            self._playing = False
        else:
            self._timer.start(100)
            self._playing = True

    def _prev(self):
        self._load_frames((self._vidx - 1) % len(self._cands))

    def _next(self):
        self._load_frames((self._vidx + 1) % len(self._cands))

    def _rot90(self):
        """🔄 每次 +90° 循环 (0→90→180→270) — 视频可能是 90° 旋转问题, 点几下找到字正画面正"""
        self._rot = (self._rot + 90) % 360
        self._render()

    def _mirror_toggle(self):
        self._mirror = not self._mirror
        self._render()

    def _flipv_toggle(self):
        self._flip_v = not self._flip_v
        self._render()

    def closeEvent(self, ev):
        """🛡 关窗停 timer (防 activateTimers 崩溃铁律)"""
        try:
            self._timer.stop()
        except Exception:
            pass
        super().closeEvent(ev)


# ════════════════════════════════════════════════════════════════
# 参数面板 (Block Parameters — 对标 Simulink 双击弹窗)
# ════════════════════════════════════════════════════════════════
class TrainConfigDialog(QDialog):
    """⚙️ 训练配置对话框 (2026-08-05 老倪: "增加一个训练步数调整的功能, 在训练模块,
    双击打开配置或右键打开" — 训练节点双击/右键 → 调整 steps/batch/lr, 保存到节点
    params, node_logic 透传生效)"""

    def __init__(self, node, parent=None):
        super().__init__(parent)
        self.node = node
        self.setWindowTitle(f"⚙️ 训练配置 — {node['name']}")
        self.setMinimumWidth(420)
        self.setStyleSheet(_DLG_DARK_QSS)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        head = QLabel(f"🎛 {node['name']} 训练参数")
        head.setStyleSheet("font-size:8.5pt; font-weight:700; color:#e6edf3; padding:2px;")
        lay.addWidget(head)

        note = QLabel("保存后对下次训练生效 (当前 50 步快速验证, 验证通过后可加大)")
        note.setStyleSheet("color:#8b949e; font-size:11pt;")
        lay.addWidget(note)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)

        p = node.get("params", {})
        self.ed_steps = QSpinBox()
        self.ed_steps.setRange(10, 5000)
        self.ed_steps.setSingleStep(50)
        self.ed_steps.setValue(int(p.get("steps", 10)))
        form.addRow("训练步数 steps", self.ed_steps)

        self.ed_batch = QSpinBox()
        self.ed_batch.setRange(1, 64)
        self.ed_batch.setValue(int(p.get("batch_size", 8)))
        form.addRow("批次 batch", self.ed_batch)

        self.ed_lr = QDoubleSpinBox()
        self.ed_lr.setRange(1e-6, 1e-2)
        self.ed_lr.setDecimals(6)
        self.ed_lr.setSingleStep(1e-5)
        self.ed_lr.setValue(float(p.get("lr", 1e-4)))
        form.addRow("学习率 lr", self.ed_lr)

        tip = QLabel("当前: " + (f"steps={p.get('steps', 10)}" if "steps" in p else "steps=10(默认)") +
                     (f" · batch={p['batch_size']}" if "batch_size" in p else "") +
                     (f" · lr={p['lr']}" if "lr" in p else ""))
        tip.setStyleSheet("color:#8b949e; font-size:11pt;")
        lay.addWidget(tip)
        lay.addLayout(form)

        btns = QHBoxLayout()
        b_ok = QPushButton("✅ 保存并应用到训练")
        b_ok.clicked.connect(self._apply)
        b_cancel = QPushButton("取消")
        b_cancel.clicked.connect(self.reject)
        btns.addStretch(1)
        btns.addWidget(b_ok)
        btns.addWidget(b_cancel)
        lay.addLayout(btns)

    def _apply(self):
        p = self.node.setdefault("params", {})
        p["steps"] = self.ed_steps.value()
        p["batch_size"] = self.ed_batch.value()
        p["lr"] = self.ed_lr.value()
        self.accept()


class BlockParamsDialog(QDialog):
    def __init__(self, node, parent=None):
        super().__init__(parent)
        self.node = node
        self.setWindowTitle(f"Block Parameters: {node['name']}")
        self.setMinimumWidth(380)
        # 🔧 2026-08-28 老倪: 最大化按钮修好 (同 NodeLogicDialog: Qt.Window 类型 + 显式按钮)
        self.setWindowFlags(Qt.Window | Qt.WindowMaximizeButtonHint
                            | Qt.WindowMinimizeButtonHint | Qt.WindowCloseButtonHint)
        self.setStyleSheet(_DLG_DARK_QSS)
        lay = QVBoxLayout(self)

        head = QLabel(f"{NODE_TYPES.get(node['type'], {}).get('cn', node['type'])} · {node['name']}")
        head.setStyleSheet("font-size:8.5pt; font-weight:700; color:#e6edf3; padding:4px;")
        lay.addWidget(head)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        self._edits = {}

        # 名称 (行内编辑)
        self._edits["name"] = QLineEdit(node["name"])
        form.addRow("名称", self._edits["name"])

        # 参数
        params = node.get("params", {})
        if not params:
            lab = QLabel("(无参数)")
            lab.setStyleSheet("color:#8b949e; font-size:11pt;")
            form.addRow("参数", lab)
        for k, v in params.items():
            if isinstance(v, bool):
                cb = QComboBox(); cb.addItems(["true", "false"])
                cb.setCurrentText("true" if v else "false")
                self._edits[k] = cb
            elif isinstance(v, (int, float)):
                if isinstance(v, float):
                    sb = QDoubleSpinBox()
                    sb.setRange(-1e9, 1e9)
                    sb.setValue(v)
                else:
                    sb = QSpinBox()
                    sb.setRange(-10**9, 10**9)
                    sb.setValue(int(v))
                self._edits[k] = sb
            else:
                # 🎨 bg/背景色 参数 → 颜色下拉 (row_bg 节点改色用, 2026-08-05 老倪)
                if k in ("bg", "bg_color", "color"):
                    cb = QComboBox()
                    _preset = ["#26418f", "#8f6a26", "#1f7a4d", "#6a2d8f", "#8f2d4d",
                               "#3a3f4b", "#2d7a5c", "#7a5c2d", "#5c2d7a", "#7a2d4a",
                               "#0d1117", "#f0a030"]
                    _labels = {"#26418f": "蓝 (ACT)", "#8f6a26": "黄褐 (SmolVLA)",
                               "#1f7a4d": "绿 (SmolVLA+LEW)", "#6a2d8f": "紫 (VLA-Touch)",
                               "#8f2d4d": "玫红 (AWE)", "#3a3f4b": "灰", "#2d7a5c": "深绿",
                               "#7a5c2d": "深黄", "#5c2d7a": "深紫", "#7a2d4a": "深红",
                               "#0d1117": "黑", "#f0a030": "橙"}
                    for _c in _preset:
                        cb.addItem(f"● {_labels.get(_c, _c)}  {_c}", _c)
                    idx = _preset.index(v) if v in _preset else 0
                    cb.setCurrentIndex(idx)
                    self._edits[k] = cb
                else:
                    le = QLineEdit(str(v))
                    self._edits[k] = le
            form.addRow(k, self._edits[k])

        lay.addLayout(form)

        # 端口说明
        info = QLabel(f"输入: {len(node.get('inputs', []))} · 输出: {len(node.get('outputs', []))}")
        info.setStyleSheet("color:#8b949e; font-size:11pt;")
        lay.addWidget(info)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self._apply)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _apply(self):
        n = self.node
        n["name"] = self._edits["name"].text().strip() or n["name"]
        for k, w in self._edits.items():
            if k == "name":
                continue
            if k not in n.get("params", {}):
                continue
            cur = n["params"][k]
            if isinstance(cur, bool):
                n["params"][k] = w.currentText() == "true"
            elif isinstance(cur, int):
                n["params"][k] = int(w.value())
            elif isinstance(cur, float):
                n["params"][k] = float(w.value())
            elif isinstance(w, QComboBox):
                n["params"][k] = w.currentData() or w.currentText()  # 🎨 颜色取 itemData
            else:
                n["params"][k] = w.text()
        self.accept()


# ════════════════════════════════════════════════════════════════
# CI/CD 后台工作线程 (避免阻塞 GUI 主线程)
# ════════════════════════════════════════════════════════════════
class CICDWorker(QThread):
    log = pyqtSignal(str)      # 日志行 → 主线程
    finished_ok = pyqtSignal(bool, str)  # (成功?, 摘要)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self):
        try:
            ok, summary = self._fn(*self._args, **self._kwargs)
            self.finished_ok.emit(ok, summary)
        except Exception as ex:
            self.log.emit(f"❌ 后台任务异常: {ex}")
            self.finished_ok.emit(False, str(ex))
# ══════════════════════════════════════════════════════════════════
# 🗑 2026-10-09 老倪「没用就删掉」: 「🔗 CI/CD 全链路面板」整块删除
#   (CICDStageItem + CICDLinkItem + CICDPanel, 全仓零调用 — 入口按钮 2026-08-06 就已删)。
#   6 环节能力没丢: 「🎯 数据闭环控制台」(PipelinePanel, 2026-10-09 起入口=Ctrl+Alt+P) + 画布节点双击
#   (on_collect/on_train/on_validate/on_integrate/on_deploy/on_infer) 才是在役入口。
#   CICDWorker 保留 (PipelinePanel/训练/节点执行仍在用)。
# ══════════════════════════════════════════════════════════════════


# ════════════════════════════════════════════════════════════════
# 三阶段渐进式训练管线面板 (老倪策略 2026-08-02)
#   Stage1 MetaWorld 仿真训练 → Stage2 Sim-to-Real 零样本测试 → Stage3 Orin 微调
#   自动流转, steps 可配置, 状态读 docs/6-开阳-工程落地/PIPELINE_STATE.json
# ════════════════════════════════════════════════════════════════
class PipelinePanel(QDialog):
    STAGE_DEFS = {
        1: ("Stage 1", "MetaWorld 仿真训练", "backbone 冻结 · lr 1e-4 · kl 10 · chunk 100 · 仿真快速验证"),
        2: ("Stage 2", "Sim-to-Real 零样本测试", "stage1 模型 → Orin 真实数据 · 量化 Reality Gap"),
        3: ("Stage 3", "Orin 真实数据微调", "stage1 权重初始化 · lr 1e-5 · backbone 1e-6 · ensemble 0.01"),
    }
    _STATE = os.path.join(os.environ.get("ZMAX_FORK", "/home/ubuntu/zmax/external/lerobot-smolvla-lew"), "docs", "PIPELINE_STATE.json")
    _PY = os.path.join(os.environ.get("ZMAX_FORK", "/home/ubuntu/zmax/external/lerobot-smolvla-lew"), ".venv", "bin", "python")
    _STATUS_COLOR = {"pending": "#57606a", "running": "#00d4aa", "success": "#3fb950", "failed": "#ff4444"}
    _STATUS_ICON = {"pending": "○ 未开始", "running": "● 运行中", "success": "✓ 成功", "failed": "✕ 失败"}

    def __init__(self, module, parent=None):
        super().__init__(parent)
        self.module = module
        self.setWindowTitle("🎯 数据闭环 CICD 控制台 · Z-MAX")
        self.setMinimumSize(920, 560)
        # 🎨 2026-08-06 老倪: 数据闭环控制台改回深色背景 (浅色与整体暗色调不协调)
        self.setStyleSheet("QDialog { background:#0d1117; }")
        self._cards = {}
        self._spin = {}
        self._build()
        self._refresh()
        self._timer = _tq(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(2000)
        # 远程状态轮询 (relay/orin, 后台线程不卡 UI)
        self._remote_timer = _tq(self)
        self._remote_timer.timeout.connect(self._poll_remote)
        self._remote_timer.start(10000)
        self._poll_remote()

    def _read_state(self):
        try:
            return json.load(open(self._STATE, encoding="utf-8"))
        except Exception:
            return {}

    def _mk_card(self, sid):
        num, title, desc = self.STAGE_DEFS[sid]
        card = QFrame()
        card.setObjectName(f"stage{sid}")
        card.setStyleSheet("QFrame#stage%d { background:#161b22; border:1px solid #1e2740; border-radius:10px; }" % sid)
        card.setFixedWidth(250)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        h = QHBoxLayout()
        t = QLabel(f"{num}  {title}")
        t.setStyleSheet("color:#c9d1d9; font-size:7.5pt; font-weight:700; background:transparent; border:none;")
        h.addWidget(t)
        h.addStretch()
        st = QLabel("○")
        st.setStyleSheet("color:#57606a; font-size:7.5pt; font-weight:700; background:transparent; border:none;")
        h.addWidget(st)
        lay.addLayout(h)
        d = QLabel(desc)
        d.setWordWrap(True)
        d.setStyleSheet("color:#57606a; font-size:11pt; background:transparent; border:none;")
        lay.addWidget(d)
        # steps 配置 (stage2 无)
        if sid in (1, 3):
            row = QHBoxLayout()
            row.addWidget(QLabel("steps"))
            sp = QSpinBox()
            sp.setRange(1, 50000)
            sp.setValue(300)
            sp.setStyleSheet("background:#0d1117; color:#c9d1d9; border:1px solid #1e2740; border-radius:4px; padding:2px 6px;")
            row.addWidget(sp)
            row.addStretch()
            lay.addLayout(row)
            self._spin[sid] = sp
        info = QLabel("—")
        info.setWordWrap(True)
        info.setStyleSheet("color:#58a6ff; font-size:11pt; font-family:Consolas; background:transparent; border:none;")
        lay.addWidget(info)
        btn = QPushButton("▶ 运行本阶段")
        btn.setStyleSheet("QPushButton { background:#1a2230; color:#00d4aa; border:1px solid #00d4aa44; border-radius:5px; padding:5px; font-size:11pt; font-weight:600; }"
                          "QPushButton:hover { border-color:#00d4aa; }")
        btn.clicked.connect(lambda _, s=sid: self._run_stage(s))
        lay.addWidget(btn)
        self._cards[sid] = (card, st, info)
        return card

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)
        _h = QHBoxLayout()
        t = QLabel("🎯 数据闭环 CICD 控制台 · 采集 → 训练 → 模型 → 部署 → 推理 → 迭代")
        t.setStyleSheet("color:#00d4aa; font-size:8.5pt; font-weight:700; background:transparent; border:none;")
        _h.addWidget(t)
        _h.addStretch(1)
        # 🧭 2026-10-09 老倪: 「数据闭环引导」原在画布工具栏 —— 挪进被它引导的本面板, 工具栏少一个按钮
        self.btn_guide = QPushButton("🧭 引导 (分步高亮)")
        self.btn_guide.setToolTip("一步一步带你走完数据闭环: 高亮下一步该点的按钮 (采集→训练→验证→集成→部署→推理)")
        self.btn_guide.setStyleSheet("QPushButton { background:#ffd70022; color:#ffd700; border:1px solid #ffd70066;"
                                     " border-radius:6px; padding:4px 10px; font-size:11pt; }"
                                     "QPushButton:hover { background:#ffd70033; }")
        self.btn_guide.clicked.connect(lambda: self.module.start_tutorial())
        _h.addWidget(self.btn_guide)
        lay.addLayout(_h)
        tip = QLabel("三阶段自动流转 · steps 可配置 · 闭环状态每 10s 刷新 (Orin 心跳/推理/数据量)")
        tip.setStyleSheet("color:#57606a; font-size:11pt; background:transparent; border:none;")
        lay.addWidget(tip)

        # ── 闭环状态栏 (数据/模型/URL/Orin/推理) ──
        bar = QFrame()
        bar.setStyleSheet("QFrame { background:#161b22; border:1px solid #1e2740; border-radius:8px; }")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(14)
        self.lbl_data = QLabel("📥 数据: —")
        self.lbl_model = QLabel("🧠 模型: —")
        self.lbl_url = QLabel("🔗 URL: —")
        self.lbl_orin = QLabel("🤖 Orin: —")
        self.lbl_infer = QLabel("⚡ 推理: —")
        for lb in (self.lbl_data, self.lbl_model, self.lbl_url, self.lbl_orin, self.lbl_infer):
            lb.setStyleSheet("color:#c9d1d9; font-size:11pt; font-family:Consolas; background:transparent; border:none;")
            bl.addWidget(lb)
        bl.addStretch()
        lay.addWidget(bar)

        # ── 🤖 模型选择 + 属性 (2026-08-07 老倪: 看所有训练模型/选一个/sim-to-real/stage3) ──
        mbar = QFrame()
        mbar.setStyleSheet("QFrame { background:#161b22; border:1px solid #1e2740; border-radius:8px; }")
        ml = QHBoxLayout(mbar)
        ml.setContentsMargins(12, 8, 12, 8)
        ml.setSpacing(10)
        lab = QLabel("🤖 模型")
        lab.setStyleSheet("color:#00d4aa; font-size:11pt; font-weight:700; background:transparent; border:none;")
        ml.addWidget(lab)
        self.cmb_model = QComboBox()
        self.cmb_model.setMinimumWidth(240)
        self.cmb_model.setStyleSheet("QComboBox { background:#21262d; color:#c9d1d9; border:1px solid #1e2740; border-radius:6px; padding:4px 8px; font-size:11pt; }")
        ml.addWidget(self.cmb_model)
        self.lbl_model_attr = QLabel("属性: —")
        self.lbl_model_attr.setStyleSheet("color:#8b949e; font-size:11pt; font-family:Consolas; background:transparent; border:none;")
        self.lbl_model_attr.setMinimumWidth(300)
        ml.addWidget(self.lbl_model_attr)
        ml.addStretch()
        self.btn_sim2real = QPushButton("🎯 Sim-to-Real (S2)")
        self.btn_sim2real.setStyleSheet("QPushButton { background:#58a6ff22; color:#58a6ff; border:1px solid #58a6ff66; border-radius:6px; padding:5px 12px; font-size:11pt; font-weight:700; }"
                                        "QPushButton:hover { background:#58a6ff33; }")
        self.btn_stage3 = QPushButton("🚀 Stage 3 真机微调")
        self.btn_stage3.setStyleSheet("QPushButton { background:#00d4aa22; color:#00d4aa; border:1px solid #00d4aa66; border-radius:6px; padding:5px 12px; font-size:11pt; font-weight:700; }"
                                      "QPushButton:hover { background:#00d4aa33; }")
        ml.addWidget(self.btn_sim2real)
        ml.addWidget(self.btn_stage3)
        lay.addWidget(mbar)
        self._reload_models()
        self.cmb_model.currentIndexChanged.connect(self._show_model_attr)
        self.btn_sim2real.clicked.connect(self._on_sim2real)
        self.btn_stage3.clicked.connect(self._on_stage3)

        # ── 6 环节流水线 (采集→训练→验证→集成→部署→推理) ──
        pipe = QHBoxLayout()
        pipe.setSpacing(8)
        self._pipe_btns = {}
        pipe_defs = [
            ("collect", "① 采集", self.module.on_collect),
            ("train", "② 训练", self.module.on_train),
            ("validate", "③ 验证", self.module.on_validate),
            ("integrate", "④ 集成", self.module.on_integrate),
            ("deploy", "⑤ 部署", self.module.on_deploy),
            ("infer", "⑥ 推理", self.module.on_infer),
        ]
        for sid, label, fn in pipe_defs:
            b = QPushButton(label)
            b.setStyleSheet("QPushButton { background:#21262d; color:#8b949e; border:1px solid #1e2740; border-radius:6px; padding:6px 10px; font-size:11pt; font-weight:600; }"
                            "QPushButton:hover { border-color:#00d4aa; color:#00d4aa; }")
            b.clicked.connect(lambda _, s=sid, f=fn: (self.module._cicd_state.__setitem__(s, 1), self._refresh(), f()))
            self._pipe_btns[sid] = b
            pipe.addWidget(b)
        self.btn_pipe_full = QPushButton("▶ 流水线全流程")
        self.btn_pipe_full.setStyleSheet("QPushButton { background:#00d4aa22; color:#00d4aa; border:1px solid #00d4aa66; border-radius:6px; padding:6px 10px; font-size:11pt; font-weight:700; }"
                                         "QPushButton:hover { background:#00d4aa33; }")
        self.btn_pipe_full.clicked.connect(self.module._run_full_flow)
        pipe.addWidget(self.btn_pipe_full)
        pipe.addStretch()
        lay.addLayout(pipe)

        row = QHBoxLayout()
        row.setSpacing(12)
        for sid in (1, 2, 3):
            row.addWidget(self._mk_card(sid))
        lay.addLayout(row)

        bar = QHBoxLayout()
        self.btn_full = QPushButton("▶ 全流程自动运行 (1→2→3)")
        self.btn_full.setStyleSheet("QPushButton { background:#00d4aa22; color:#00d4aa; border:1px solid #00d4aa66; border-radius:6px; padding:8px 20px; font-size:7.5pt; font-weight:700; }"
                                    "QPushButton:hover { background:#00d4aa33; }")
        self.btn_full.clicked.connect(self._run_full)
        bar.addWidget(self.btn_full)
        bar.addStretch()
        self.lbl_stage_now = QLabel("当前: 未运行")
        self.lbl_stage_now.setStyleSheet("color:#57606a; font-size:11pt; font-family:Consolas; background:transparent; border:none;")
        bar.addWidget(self.lbl_stage_now)
        lay.addLayout(bar)

        # 运行日志统一走主界面底部日志框 (SimulinkModule.log_box), Panel 不再内置终端
        self.module.log_signal.emit("🎯 数据闭环控制台已打开 · 6环节流水线 + 三阶段训练 · 运行日志见主界面底部")

    def _reload_models(self):
        """2026-08-07 老倪: 列出所有已训练模型 (名字+训练时间), 供选择 sim-to-real/stage3"""
        self._model_meta = {}
        self.cmb_model.clear()
        import glob as _g
        for f in sorted(_g.glob(os.path.join(self.module._repo_root(), "reports", "train_curve_*.json"))):
            try:
                d = json.load(open(f, encoding="utf-8"))
            except Exception:
                continue
            pol = d.get("policy", os.path.basename(f)[12:-5])
            _DISP = {"act": "ACT", "smolvla": "SmolVLA", "smolvla_lew": "SmolVLA+LEW",
                     "vla_touch": "VLA-Touch", "awe_zflow": "AWE", "expert_mlp": "MLP 蒸馏",
                     "expert_policy": "官方专家"}
            name = _DISP.get(pol, pol)
            _ts = d.get("ts", "")
            ts = f"{_ts[4:6]}-{_ts[6:8]} {_ts[9:11]}:{_ts[11:13]}" if len(_ts) == 15 and _ts[:8].isdigit() else time.strftime(
                "%m-%d %H:%M", time.localtime(os.path.getmtime(f)))
            cv = d.get("curve") or []
            tail = cv[-1][1] if cv else float("nan")
            self._model_meta[name] = {"policy": pol, "ckpt": d.get("ckpt", "?"),
                                      "loss": tail, "ts": ts, "steps": cv[-1][0] if cv else 0}
            self.cmb_model.addItem(f"{name} · {ts}")
        if self.cmb_model.count() == 0:
            self.cmb_model.addItem("(无已训练模型)")
        self.cmb_model.setCurrentIndex(2 if self.cmb_model.count() > 2 else 0)  # 默认 AWE(第3个)
        self._show_model_attr()

    def _show_model_attr(self):
        name = self.cmb_model.currentText().split(" · ")[0]
        m = self._model_meta.get(name)
        if not m:
            self.lbl_model_attr.setText("属性: —")
            return
        self.lbl_model_attr.setText(
            f"属性: ckpt={m['ckpt']} · 训练 {m['ts']} · {m['steps']} 步 · 尾loss {m['loss']:.3f}")

    def _on_sim2real(self):
        """2026-08-07 老倪: 选中模型 → Sim-to-Real 零样本测试 (S2)"""
        name = self.cmb_model.currentText().split(" · ")[0]
        m = self._model_meta.get(name)
        if not m:
            self.module.log_signal.emit("⚠️ 无选中模型")
            return
        st = self._read_state()
        st.setdefault("stages", {})["2"] = {"model": name, "policy": m["policy"],
                                            "status": "running", "ts": time.strftime("%m-%d %H:%M")}
        json.dump(st, open(self._STATE, "w", encoding="utf-8"), ensure_ascii=False)
        self.module.log_signal.emit(f"🎯 Sim-to-Real (S2): {name} → Orin 真实数据零样本测试 (量化 Reality Gap)")
        self._refresh()

    def _on_stage3(self):
        """2026-08-07 老倪: 选中模型 → Stage 3 真机微调"""
        name = self.cmb_model.currentText().split(" · ")[0]
        m = self._model_meta.get(name)
        if not m:
            self.module.log_signal.emit("⚠️ 无选中模型")
            return
        st = self._read_state()
        st.setdefault("stages", {})["3"] = {"model": name, "policy": m["policy"],
                                            "status": "running", "ts": time.strftime("%m-%d %H:%M")}
        json.dump(st, open(self._STATE, "w", encoding="utf-8"), ensure_ascii=False)
        self.module.log_signal.emit(f"🚀 Stage 3 真机微调: {name} · 权重初始化 {m['ckpt']} · lr 1e-5 · backbone 1e-6")
        self._refresh()

    def _refresh(self):
        st = self._read_state()
        stages = st.get("stages", {}) or {}
        # 闭环状态栏: 本地部分 (数据量/模型)
        try:
            n_train, n_pkgs = self._local_data_frames()
            self.lbl_data.setText(f"📥 数据: 训练集{n_train}帧" + (f" · 落地{n_pkgs}帧" if n_pkgs else ""))
        except Exception:
            pass
        ck3 = stages.get("3", {}).get("ckpt") or stages.get("1", {}).get("ckpt")
        if ck3:
            self.lbl_model.setText("🧠 模型: " + ck3.replace("\\", "/").split("/")[-4])
        # 最后运行时间标注 (状态文件 ts, 提示新旧)
        ts = st.get("ts") or ""
        self.lbl_stage_now.setText("当前: 未运行" if st.get("state") == "pending" else
                                   f"最后运行: {ts[5:16] if ts else '?'} · 状态{st.get('state', '?')}")
        for sid, b in self._pipe_btns.items():
            s = self.module._cicd_state.get(sid, 0)
            if s == 1:
                b.setStyleSheet("QPushButton { background:#00d4aa22; color:#00d4aa; border:1px solid #00d4aa; border-radius:6px; padding:6px 10px; font-size:11pt; font-weight:700; }")
            elif s == 2:
                b.setStyleSheet("QPushButton { background:#3fb95022; color:#3fb950; border:1px solid #3fb950; border-radius:6px; padding:6px 10px; font-size:11pt; font-weight:700; }")
            elif s == 3:
                b.setStyleSheet("QPushButton { background:#ff444422; color:#ff4444; border:1px solid #ff4444; border-radius:6px; padding:6px 10px; font-size:11pt; font-weight:700; }")
            else:
                b.setStyleSheet("QPushButton { background:#21262d; color:#8b949e; border:1px solid #1e2740; border-radius:6px; padding:6px 10px; font-size:11pt; font-weight:600; }"
                                "QPushButton:hover { border-color:#00d4aa; color:#00d4aa; }")
        for sid, (card, st_lbl, info) in self._cards.items():
            sid_st = stages.get(str(sid), {}).get("state", "pending")
            st_lbl.setText(self._STATUS_ICON.get(sid_st, "○"))
            st_lbl.setStyleSheet(f"color:{self._STATUS_COLOR.get(sid_st,'#57606a')}; font-size:7.5pt; font-weight:700; background:transparent; border:none;")
            card.setStyleSheet("QFrame#stage%d { background:#161b22; border:2px solid %s; border-radius:10px; }"
                               % (sid, self._STATUS_COLOR.get(sid_st, "#1e2740")))
            sdata = stages.get(str(sid), {})
            def _ckpt_name(ck):
                parts = ck.replace("\\", "/").split("/")
                return parts[-4] if len(parts) >= 4 else ck
            if sid == 1 and sdata.get("ckpt"):
                info.setText("✓ 已完成 · " + _ckpt_name(sdata["ckpt"]))
            elif sid == 2 and sdata.get("result"):
                r = sdata["result"]
                sim = r.get("sim", {})
                if sim.get("action_mse") is not None:
                    line = f"仿真 MSE={sim['action_mse']:.4f} 成功率={sim.get('success_rate',0)*100:.0f}%"
                    if r.get("sim2real", {}).get("dim_mismatch"):
                        line += " · Sim2Real 维度不匹配→S3"
                    else:
                        rr = r.get("sim2real", {})
                        line += f" · Sim2Real MSE={rr.get('action_mse',0):.4f}"
                    info.setText(line)
                else:
                    info.setText("⚠️ 维度不匹配 → 必须微调 (S3)")
            elif sid == 3 and sdata.get("ckpt"):
                info.setText("✓ 已完成 · " + _ckpt_name(sdata["ckpt"]))
        now = st.get("stage", "?")
        stt = stages.get(str(now), {}).get("state", st.get("state", "pending"))
        self.lbl_stage_now.setStyleSheet(f"color:{self._STATUS_COLOR.get(stt,'#57606a')}; font-size:11pt; font-family:Consolas; background:transparent; border:none;")

    def _run_pipeline_cmd(self, cmd):
        if getattr(self, "_worker", None) and self._worker.isRunning():
            self.module.log_signal.emit("⏳ 上一个任务还在跑…")
            return
        self.module.log_signal.emit("▶ " + " ".join(cmd))
        worker = CICDWorker(lambda: self._run_cli(cmd))
        worker.log.connect(self.module.log_signal.emit)
        worker.finished.connect(lambda: None)
        self._worker = worker
        if not hasattr(self, "_workers"):
            self._workers = []
        self._workers.append(worker)  # 🐛 2026-08-19: QThread 永不 GC
        worker.start()

    def _run_cli(self, cmd):
        import subprocess
        try:
            p = subprocess.Popen(cmd, cwd=self.module._repo_root(),
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, bufsize=1, encoding="utf-8", errors="replace")
            for line in p.stdout:
                self.module.log_signal.emit(line.rstrip()[:200])
            p.wait()
            return (p.returncode == 0), ("管线命令完成 rc=%d" % p.returncode)
        except Exception as ex:
            return False, str(ex)

    def _run_full(self):
        s1 = self._spin[1].value() if 1 in self._spin else 300
        s3 = self._spin[3].value() if 3 in self._spin else 300
        self.module.log_signal.emit(f"🚀 全流程启动: Stage1={s1}步 → Stage2 → Stage3={s3}步")
        self._run_pipeline_cmd([self._PY, os.path.join(self.module._repo_root(), "tools", "cicd_pipeline.py"),
                                "run", "--steps1", str(s1), "--steps3", str(s3)])

    def _run_stage(self, sid):
        steps = self._spin[sid].value() if sid in self._spin else 0
        cmd = [self._PY, os.path.join(self.module._repo_root(), "tools", "cicd_pipeline.py"),
               "stage", str(sid)]
        if steps:
            cmd += ["--steps", str(steps)]
        self._run_pipeline_cmd(cmd)

    def closeEvent(self, e):
        self._timer.stop()
        self._remote_timer.stop()
        # 🛡 2026-08-16: CICD 面板脉冲 timer 也停 (训练中关闭面板 → 析构跨线程崩溃)
        pt = getattr(self, "_pulse_timer", None)
        if pt is not None:
            try:
                pt.stop()
            except Exception:
                pass
        # 🛡 采集轮询线程清理 (2026-08-05 崩溃修复: QThread: Destroyed while thread is still running
        #   exit 134 SIGABRT — closeEvent 只停 _timer/_remote_timer, 没停 _acq_timer 且没等 _acq_worker,
        #   退出时 worker 还在跑 → 析构 QThread 崩溃)
        acq_timer = getattr(self, "_acq_timer", None)
        if acq_timer is not None:
            acq_timer.stop()
        aw = getattr(self, "_acq_worker", None)
        if aw is not None and aw.isRunning():
            try:
                aw.wait(3000)  # 最多等 3s, 避免退出时 worker 未结束
            except Exception:
                pass
        self._acq_worker = None
        # 🛡 全流程 worker 清理 (2026-08-05 崩溃修复#6: CICDPanel 的 _worker(CICDWorker)
        #   947行创建, closeEvent 漏清 → 训练/评估中关面板 → QThread destroyed exit 134)
        cw = getattr(self, "_worker", None)
        if cw is not None and cw.isRunning():
            try:
                import subprocess as _sp
                # 2026-08-12: 训练走 sudo docker run → sudo pkill 才能杀 root 进程
                for _pat in ("lerobot.scripts.lerobot_train", "tools.cicd_pipeline"):
                    _sp.run(["sudo", "-n", "pkill", "-9", "-f", _pat],
                            capture_output=True, timeout=8)
                # 🐳 容器训练保障: docker kill (容器内进程 root, pkill 杀不掉)
                try:
                    _out = _sp.run(["sudo", "-n", "docker", "ps", "-q",
                                    "--filter", "ancestor=zmax-std:1.0"],
                                   capture_output=True, text=True, timeout=10).stdout or ""
                    for _cid in _out.split():
                        _sp.run(["sudo", "-n", "docker", "kill", _cid],
                                capture_output=True, timeout=10)
                except Exception:
                    pass
                if not cw.wait(15000):
                    self._keep_worker = cw  # 保留引用防 GC (崩溃修复#9 同款)
            except Exception:
                pass
        self._worker = None
        # 🛡 远程轮询 worker 清理 (2026-08-05 崩溃修复#8: CICDPanel 的 _remote_worker
        #   1103行创建, closeEvent 漏清 → 远程状态查询中关面板 → QThread destroyed exit 134)
        # 🐛 2026-08-20: 远程轮询已改 daemon 纯 Python 线程 (随进程退出), 无需 wait
        self._remote_polling = False
        # 🛡 录屏定时器清理 (2026-08-05 崩溃修复#2: 用户在录制中关闭窗口 → _rec_timer 还在跑
        #   → QThread: Destroyed while thread is still running exit 134)
        rec_timer = getattr(self, "_rec_timer", None)
        if rec_timer is not None:
            rec_timer.stop()
        self._rec_timer = None
        super().closeEvent(e)

    # ── 数据闭环状态: 本地数据量 + 远程轮询 ──
    def _local_data_frames(self):
        """训练数据集帧数 (orin_real_v1, 与训练口径一致) + 中转落地包帧数"""
        root = self.module._repo_root()
        n_train = 0
        info = os.path.join(root, "data", "orin_real_v1", "meta", "info.json")
        if os.path.exists(info):
            try:
                n_train = int(json.load(open(info, encoding="utf-8")).get("total_frames", 0))
            except Exception:
                pass
        n_pkgs = 0
        # 2026-08-07 老倪: closed_loop/orin 数据已删 — 采集包统计置 0 (目录不存在 glob 空)
        return n_train, n_pkgs

    def _poll_remote(self):
        """后台线程拉 relay/orin 状态 (不卡 UI) — 🐛 2026-08-20 Segfault 根治:
        原 CICDWorker(QThread) 每 10s 新建 + 覆盖 _remote_worker → 旧 QThread 在主线程
        GC 析构 → 内部 timer cross-thread killTimer → 延迟 SIGSEGV。
        改纯 Python 线程 (零 Qt 接触) + 结果队列桥接主线程消费 (与 WS 队列同款)。"""
        import threading as _th, queue as _q, json as _json, requests as _rq
        # 1) 消费上次结果 (主线程更新 UI)
        q = getattr(self, "_remote_result_queue", None)
        if q is not None:
            while not q.empty():
                try:
                    self._apply_remote_result(q.get_nowait())
                except Exception:
                    pass
        # 2) 防重入
        if getattr(self, "_remote_polling", False):
            return

        def _work():
            # 2026-11-12 老倪「全删云端出口」: 原三次云端探测 (relay/status、relay/orin/status、
            #   models/act_cartesian.safetensors) 全部删除 —— 云端 ECS 已下线, 再探就是白等超时。
            #   远端状态面板改为诚实空态 (画布/面板照常显示, 只是不再有云端数字)。
            out = {"cloud": "deleted", "note": "云端出口已删除 (datadrive.world 下线)"}
            return _json.dumps(out)

        def _thread_main():
            try:
                if not hasattr(self, "_remote_result_queue"):
                    self._remote_result_queue = _q.Queue()
                self._remote_result_queue.put(_work())
            except Exception:
                pass
            finally:
                self._remote_polling = False

        self._remote_polling = True
        _th.Thread(target=_thread_main, daemon=True, name="zmax-remote-poll").start()

    def _apply_remote_result(self, info):
        """主线程应用远程状态到 UI (原 _done 逻辑)"""
        import json as _json
        try:
            d = _json.loads(info)
        except Exception:
            return
        pkgs = d.get("pkgs", 0)
        frm = d.get("frames")
        if pkgs is not None:
            extra = f" · 中转{pkgs}包" + (f"·{frm}帧" if frm else "")
            try:
                n_train, _ = self._local_data_frames()
                self.lbl_data.setText(f"📥 数据: 训练集{n_train}帧{extra}")
            except Exception:
                self.lbl_data.setText(f"📥 数据: 中转{pkgs}包")
        online = d.get("online")
        if online is not None:
            color = "#3fb950" if online else "#ff4444"
            self.lbl_orin.setText(f"🤖 Orin: {'●在线' if online else '○离线'} · {d.get('model','?')} · 心跳{d.get('seen','?')}")
            self.lbl_orin.setStyleSheet(f"color:{color}; font-size:11pt; font-family:Consolas; background:transparent; border:none;")
        if d.get("infer") is not None:
            ms = d.get("ms")
            self.lbl_infer.setText(f"⚡ 推理: {d.get('infer')}次" + (f" · {ms}ms" if ms else ""))
        if d.get("url"):
            self.lbl_url.setText(f"🔗 URL: {'✅' if d['url'] == 200 else '⚠️' + str(d['url'])} act_cartesian")



# ════════════════════════════════════════════════════════════════
# 画布节点 (QGraphicsItem)
# ════════════════════════════════════════════════════════════════
# 🧩 2026-10-17 老倪「状态空间每个模块, 要在每个 node 里显示加载, 模块从 DDS 总线中获取数据,
#    并将结果发到 DDS 总线」—— 画布每个节点都对应 src/lerobot/middleware/nodes/ 里的一个模块,
#    这里做一次缓存查询: 节点 id → 规格(端口/实现) + 当前总线 (550B=DDS / A·C=共享内存)。
_MW_STATUS = {"ready": False, "by_id": {}, "bus": "?", "enabled": False, "why": ""}


def _mw_status_map():
    if _MW_STATUS["ready"]:
        return _MW_STATUS
    _MW_STATUS["ready"] = True
    try:
        import sys as _s
        _root = _os_mod.path.abspath(_os_mod.path.join(
            _os_mod.path.dirname(_os_mod.path.abspath(__file__)), "..", ".."))
        _src = _os_mod.path.join(_root, "src")
        if _src not in _s.path:
            _s.path.insert(0, _src)
        from lerobot.middleware import bus_enabled, parse_canvas      # noqa: PLC0415
        _specs, _links, _meta = parse_canvas()
        _ok, _why = bus_enabled()
        _MW_STATUS["by_id"] = {s.id: s for s in _specs}
        _MW_STATUS["enabled"] = bool(_ok)
        _MW_STATUS["bus"] = "DDS (550B 标定版)" if _ok else "共享内存总线 (550A/550C)"
        _MW_STATUS["why"] = _why
    except Exception as e:                                             # noqa: BLE001
        _MW_STATUS["why"] = "%s: %s" % (type(e).__name__, e)
    return _MW_STATUS


# 🌉 2026-10-18 老倪: 「开关做的大一些, 明显提示, 这是个需要注意的安全开关」
#   开关几何**只在这里定义一次**, 绘制 (SimNodeItem._paint_core) 与点击命中 (mousePressEvent)
#   都调 _bridge_rect() —— 原来两处各写一串数字, 一改就错位 (点不中)。
BRIDGE_SW_H = 34
BRIDGE_SW_GAP = 6
BRIDGE_SW_KEYS = ("vff", "station")


def _bridge_sw_rects(w, h):
    """plan 节点底部**两个开关**的矩形 (节点内坐标): 左=v_ff 桥接 · 右=station 通道。

    老倪 2026-10-25: 「桥接 v_ff 这几个字改成 v_ff 连接 / v_ff 断开 (绿=连接 红=断开);
    再增加一个一样的开关放在节点右侧, 显示 station 连接 / station 断开」
    ⇒ 原来一整条改成左右各半; 绘制与命中**都从这里取**, 不许再各写一串数字 (那是"点不中"的根因)。
    """
    _y = h - BRIDGE_SW_H - 4
    _half = (w - 12 - BRIDGE_SW_GAP) / 2.0
    return {"vff": QRectF(6, _y, _half, BRIDGE_SW_H),
            "station": QRectF(6 + _half + BRIDGE_SW_GAP, _y, _half, BRIDGE_SW_H)}


def _bridge_rect(w, h):
    """兼容老调用: 左半边 (v_ff 桥接) 的矩形。"""
    return _bridge_sw_rects(w, h)["vff"]


# 🎛 2026-10-27 老倪: 「在机器人执行器, 增加一个 AR 开关…再增加一个真机开关, 默认是关的状态」
#   左 = AR 场景 (开=进 AR 场景控左右臂 / 关=直接控制机器人)
#   右 = 真机授权 (开=授权发出真正指令 / 关=不发出 · **默认关**)
#   几何只在这里定义一次, 绘制 / 节点层命中 / canvas 层命中三处都从这里取。
AR_REAL_SW_H = 34
AR_REAL_SW_KEYS = ("ar", "real")


def _ar_real_sw_rects(w, h):
    """🤖 机器人执行器底部**两个开关**的矩形 (节点内坐标): 左=AR 场景 · 右=真机。"""
    _y = h - AR_REAL_SW_H - 4
    _half = (w - 12 - BRIDGE_SW_GAP) / 2.0
    return {"ar": QRectF(6, _y, _half, AR_REAL_SW_H),
            "real": QRectF(6 + _half + BRIDGE_SW_GAP, _y, _half, AR_REAL_SW_H)}


class SimNodeItem(QGraphicsObject):
    def __init__(self, node, scene_ref):
        super().__init__()
        self.node = node
        self.scene_ref = scene_ref
        self.w = node.get("w", DW)
        self.h = node.get("h", DH)   # 🎨 row_bg 背景行节点自定义高度 (2026-08-05)
        self.setPos(node["x"], node["y"])
        # 不用 ItemIsMovable: 拖动由 SimCanvas 手动 setPos 接管,
        # 避免 QGraphicsScene 默认"移动所有选中项"导致联动
        self.setFlags(QGraphicsItem.ItemIsSelectable |
                      QGraphicsItem.ItemSendsGeometryChanges)
        self.setZValue(1 if node.get("type") == "row_bg" else 10)  # 🐛 2026-08-09: row_bg 垫底 (否则盖在节点上颜色模糊)
        # 🐛 2026-08-12 老倪: SimNodeItem 补 hover 机制 (原类无 hover 事件 →
        # _hover 恒 False → 悬停 ID 不显示; setAcceptHoverEvents 只在 SimLinkItem)
        self.setAcceptHoverEvents(True)
        self._hover = False
        # 🎥 2026-08-18: 画布内嵌视频帧 (操作视频节点 — paint 直接绘制)
        self.video_pixmap = None
        self.video_overlay = ""   # 视频名/帧数小字

    def hoverEnterEvent(self, e):
        self._hover = True
        self.update()
        e.accept()

    def hoverLeaveEvent(self, e):
        self._hover = False
        self.update()
        e.accept()

    def mouseDoubleClickEvent(self, e):
        """🐛 2026-08-12 老倪: 节点双击处理 — 原类从未实现 (只有连线 SimLinkItem 有),
        用户双击节点一直无反应 (双击▶生成插拔视频/数据源切换等全靠右键菜单运行)"""
        self.scene_ref.on_node_activated(self.node)
        e.accept()

    def mousePressEvent(self, e):
        """📥 导出按钮 (2026-08-20 老倪): 🛠技能编排器 / 🎯YOLO 节点右下角 — 点击导出 Excel;
        其余区域透传给 scene (拖拽/选中不受影响)"""
        try:
            p = self.node.get("params", {})
            # 🌉 桥接开关的**命中在 SimCanvas.mousePressEvent**(canvas 层) —— 实测 canvas 对节点
            #   左键按下会先拦截并 return, 节点自己的 mousePressEvent 收不到 (这就是"点了没反映"的根因)。
            #   这里只留一个保障: 万一以后 canvas 不再拦截, 节点层同样能点中。
            if e.button() == Qt.LeftButton and ("bridge_vff" in p):
                _rects = _bridge_sw_rects(self.w, self.h)
                _pt = QPointF(e.pos())
                for _k in BRIDGE_SW_KEYS:
                    _r = _rects[_k]
                    _hit = _r.contains(_pt)
                    # 诊断: 现场点不中时能直接从日志看出"点在哪 / 开关在哪"
                    print("[plan/sw] 节点层点击 key=%s pos=(%.0f,%.0f) 矩形=(%.0f,%.0f,%.0fx%.0f) 命中=%s"
                          % (_k, _pt.x(), _pt.y(), _r.x(), _r.y(), _r.width(), _r.height(), _hit), flush=True)
                    if _hit:
                        _fn = self.scene_ref.on_toggle_bridge if _k == "vff" else self.scene_ref.on_toggle_station
                        _fn(self.node)
                        e.accept()
                        return
            # 🎛 AR / 真机 开关的保障命中 (真命中在 canvas 层, 这里防 canvas 以后不再拦截)
            if e.button() == Qt.LeftButton and p.get("ar_real_sw"):
                _rects = _ar_real_sw_rects(self.w, self.h)
                _pt = QPointF(e.pos())
                for _k in AR_REAL_SW_KEYS:
                    if _rects[_k].contains(_pt):
                        if _k == "ar":
                            self.scene_ref.on_toggle_ar(self.node)
                        else:
                            self.scene_ref.on_toggle_real(self.node)
                        e.accept()
                        return
            if e.button() == Qt.LeftButton and p.get("src_switch"):
                # 🔀 数据源拨钮 (真机 → 插拔场景 → 摆盘场景)
                if QRectF(8, self.h - 26, self.w - 16, 20).contains(QPointF(e.pos())):
                    self.scene_ref.on_toggle_src(self.node)
                    e.accept()
                    return
            if e.button() == Qt.LeftButton and (p.get("skill_composer") or p.get("detection_targets")):
                btn = QRectF(self.w - 38, self.h - 22, 34, 18)
                if btn.contains(e.pos()):
                    self.scene_ref.on_node_export(self.node)
                    e.accept()
                    return
        except Exception:
            pass
        super().mousePressEvent(e)

    def boundingRect(self):
        # 🐛 2026-08-12 老倪: 顶部扩 18px — 悬停 ID 浮在节点上方 (y=-18~-2) 需在 boundingRect 内才显示
        return QRectF(0, 0, self.w, self.h).adjusted(-12, -18, 12, 12)

    def paint(self, painter, opt, widget=None):
        # 🧩 2026-10-17: 画完节点本体后统一盖"中间件加载态"徽标 (所有节点类型都覆盖)
        self._paint_core(painter, opt, widget)
        self._mw_badge(painter)
        self._paint_code_badge(painter)     # 🔢 编号最后画 ⇒ 不被任何徽标盖住

    def _paint_code_badge(self, painter):
        """🔢 节点右下角编号 VEH.5.xx (老倪 2026-12-04)"""
        try:
            if self.node.get("type") == "row_bg":
                return
            _code = _node_code(self.node.get("name", ""))
            if not _code:
                return
            painter.save()
            painter.setFont(_node_mono(10))
            _fw = painter.fontMetrics().horizontalAdvance(_code) + 12
            _r = QRectF(max(2.0, self.w - _fw - 4), self.h - 19, _fw, 16)
            painter.setPen(QPen(QColor(120, 132, 150, 170), 1))
            painter.setBrush(QBrush(QColor(8, 10, 14, 215)))
            painter.drawRoundedRect(_r, 4, 4)
            painter.setPen(QColor("#d7dee8") if _CUR_THEME == "dark" else QColor("#20242b"))
            painter.drawText(_r, Qt.AlignCenter, _code)
            painter.restore()
        except Exception:
            pass

    def _paint_core(self, painter, opt, widget=None):
        t = self.node["type"]
        # 🎨 背景行节点 (Model Zoo): 整行彩色半透明色带 + 左侧大字模型名
        # 可编辑: 右键参数框改 name (大字)/ params.bg (背景色); 不与普通节点同规格绘制
        if t == "row_bg":
            p = self.node.get("params", {})
            color = QColor(p.get("bg", "#26418f"))
            # 🎨 2026-09-29 修: 原来写 `node.get("h", 244)` —— 但**没写 h 的色带**在 __init__ 里
            #   self.h 取的是 DH(110) ⇒ 画出来是 244 高、比自己的框高 134px, 标题被垂直居中到
            #   y≈122 (框外) = "画到框外/字跑到框下面"。统一用 self.w/self.h (item 自己的几何)。
            w = self.w
            h = self.h
            painter.setRenderHint(QPainter.Antialiasing)
            # 整行色带: 深色底(alpha 120) + 色相(alpha 90) 叠加 — 深色画布上颜色清晰可见,
            # 不会因 alpha 过低显示成黑色块 (2026-08-05 修复: 原 alpha=40 在 #0a0a0f 画布上≈黑)
            # 🎨 2026-08-16 八版: 浅色下 row_bg 边框全黑
            if _CUR_THEME == "light":
                painter.setPen(QPen(QColor("#000000"), 1.5))
                painter.setBrush(QBrush(QColor(255, 255, 255, 150)))
            else:
                painter.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 200), 1.2))
                painter.setBrush(QBrush(QColor(13, 17, 23, 120)))
            painter.drawRoundedRect(QRectF(0, 0, w, h), 10, 10)
            # 色相薄层 (让颜色明显)
            painter.setPen(Qt.NoPen)
            # 🎨 2026-08-16 八版: 浅色下 row_bg 底色半透明调浅 (深色底在浅色画布显暗块)
            if _CUR_THEME == "light":
                painter.setBrush(QBrush(QColor(color.red(), color.green(), color.blue(), 40)))
            else:
                painter.setBrush(QBrush(QColor(color.red(), color.green(), color.blue(), 90)))
            painter.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 8, 8)
            # 左侧模型名 (竖向居中; 2026-08-05 修复: 去 emoji 前缀, 名字长则拆两行,
            #   大字区 130px 与节点列 (x≥120) 隔离 → 不再"重复/叠字")
            # 🐛 2026-08-15 老倪: "背景字显示不全" — 固定 126px 宽度会裁剪长名
            #   ("前馈 PD 顶层系统" 15px Bold ≈135px 被截) → 字号按像素自适应,
            #   仍超则按词拆两行, 保证长名完整可见
            name = self.node.get("name", "")
            if name.startswith("🎨 "):
                name = name[2:]
            # 🐛 2026-08-22 老倪: 模型名区宽度自适应 = 最左节点x - 本行x - 16 (不遮挡节点列)
            #   (状态空间节点x=100/row_bg x=-20 → 104px; Model Zoo 节点x=120/row_bg x=-146 → 250px)
            _minx = getattr(self, "_bg_min_node_x", None)
            if _minx is None:
                # 🎨 2026-09-29 老倪「方框里的字显示不全 / 要自适应」根因实测:
                #   原来取的是**全画布**最小节点 x (本画布 = 0) ⇒ 每条色带的名字区都被压到
                #   下限 80px ⇒ 15 条色带**全部**被截成 "🔧 L2 基础辅助功能…"(实测 15/15 截断)。
                #   改为**按本行色带自己的**内部节点算 (节点中心 y 落在本带内): 实测名字区
                #   80px → 284~10000+px, 名字才真能显示完整。
                try:
                    _bx = float(self.node.get("x", 0))
                    _by = float(self.node.get("y", 0))
                    _bh = float(self.h)   # 🎨 2026-09-29: 用 item 自己的高度 (原 node.get("h",244) 与 self.h 可能不一致)
                    _ys, _ye = _by + 8, _by + _bh - 8
                    _cand = [float(n.get("x", 0)) for n in self.scene_ref.nodes
                             if n.get("type") != "row_bg"
                             and _ys <= float(n.get("y", 0)) + float(n.get("h", DH)) / 2.0 <= _ye]
                    _minx = min(_cand) if _cand else _bx + 240
                except Exception:
                    _minx = self.pos().x() + 250
                self._bg_min_node_x = _minx
            avail_w = max(80.0, float(_minx - self.pos().x() - 16))
            _aw = int(avail_w)
            painter.setPen(QColor("#ffffff") if _CUR_THEME != "light" else QColor("#000000"))
            # 自适应字号: 从 9pt(≈36px, 与节点标题同级) 递减到 6pt, 找到能单行放下的
            # 🐛 2026-08-22 老倪: 7pt≈28px 比节点标题(9pt)还小 → 升回 9pt; 15pt在192DPI≈50px太大
            # 🐛 2026-08-28 老倪"字体大": 12→10 起, 下限 9→8
            # 🐛 2026-09-09 老倪"还是大, 挤": 10→9 起, 下限 8→7
            # 🎨 2026-09-12 老倪: 统一规格 — 固定 9pt Bold + 最多两行 + 省略号 (原 9→7 自适应 = 大小不一)
            # 🎨 2026-09-29: 再加"短显示名"(去括号补充) —— 名字区够宽时名字显示完整, 全名进 tooltip
            painter.setFont(_node_font(NODE_TITLE_PT, bold=True))
            fm = painter.fontMetrics()
            _bg_disp = node_display_name(name, None)   # 窄名字区(80px)交给 2 行折行, 不再硬截前缀
            _bg_lines, _bg_trunc = _wrap_title(_bg_disp, fm, _aw)
            try:
                if _bg_trunc or str(_bg_disp) != str(name):
                    self.setToolTip(f"{name}\n(色带名字区显示短标签, 悬停可见完整名称)")
            except Exception:
                pass
            # 🎨 2026-09-29: 名字区宽度 _aw 是按"本带内部节点"算的, 可能**大于色带本身宽**
            #   (实测 flow_zzzz 一条色带算出 3630px > 带宽 2916px) ⇒ 标题会画出色带右边被裁。
            #   这里把**绘制矩形**夹到色带宽度内 (折行宽度不变, 只是不越出框)。
            _draw_w = int(max(40.0, min(float(_aw), float(self.w) - 16.0)))
            if len(_bg_lines) > 1:
                _lh = fm.height() + 1
                _yy = h / 2 - _lh
                for _i, _ln in enumerate(_bg_lines):
                    painter.drawText(QRectF(8, _yy + _i * _lh, _draw_w, _lh),
                                     Qt.AlignVCenter | Qt.AlignLeft, _ln)
            else:
                painter.drawText(QRectF(8, 0, _draw_w, h), Qt.AlignVCenter | Qt.AlignLeft,
                                 (_bg_lines or [name])[0])
            # 左上角小标: 可编辑提示
            # 🎨 2026-09-29: 8pt 太细/太暗 (VLM 目检也读出"辨识困难") → 统一 9pt + 提亮
            painter.setPen(QColor(255, 255, 255, 210))
            painter.setFont(_node_font(NODE_SUB_PT))
            painter.drawText(QRectF(8, 4, 110, 14), Qt.AlignLeft | Qt.AlignTop,
                             "▤ 背景行")
            return
        # ⚙️ 2026-08-15 老倪: Z700 内部模块 (前馈PD 标定层) — 完全独立绘制, 不碰通用路径
        # (标题/类型标签/端口/徽章全部跳过 — 通用路径与三区布局重叠, 用户多次反馈"字重合")
        if self.node.get("params", {}).get("z700_internal"):
            # 🎨 2026-08-16 八版: 浅色下内部模块边框也全黑
            frame_c = QColor("#000000") if _CUR_THEME == "light" else QColor(COLORS.get(t, "#58a6ff"))
            self._paint_internal(painter, None, frame_c, "idle")
            return
        color = QColor(COLORS.get(t, "#58a6ff"))
        # 🎨 2026-08-16 八版 老倪: 浅色画布方框边框全黑 — 类型色只用于内部标签/徽章,
        #   边框统一黑色 (深色保持彩色)
        if _CUR_THEME == "light":
            color = QColor("#000000")
        # 运行状态色: idle=类型色 running=青色脉冲 success=绿 error=红
        status = self.node.get("status", "idle")
        if status == "running":
            color = QColor("#00d4aa")
        elif status == "success":
            color = QColor("#3fb950")
        elif status == "error":
            color = QColor("#ff4444")
        elif status == "step_active":
            color = QColor("#ffd700")  # 🐛 2026-08-12 老倪: 单步执行当前节点 = 金色高亮
        # 🐛 2026-08-12 老倪: 训练/推理开关 — 未激活模式路径灰显 (训练模式下推理节点变灰)
        mode_off = self.node.get("params", {}).get("mode_active") == "off"
        painter.setRenderHint(QPainter.Antialiasing)
        pal = THEMES[_CUR_THEME]  # 🎨 主题调色板
        # ══ 🧮 流形引擎 = 系统核心 (2026-10-10 老倪): 全画布**唯一暖色**「琥珀金」+ 双层光晕 + ◉核心徽章 ══
        #   设计意图: 其他节点一律冷色 (蓝灰/青/紫/绿), 只有核心是暖金 ⇒ 打开工程一眼就认出它是中心。
        #   数据驱动: params.core=True 或节点类型 ss_mani_eng 即生效 (不预先固定节点名, 换工程也不失效)。
        _cp = self.node.get("params", {}) or {}
        #   判据: params.core 或 params.manifold_engine (画布里该节点的既有语义标记) 或 type/id 直指
        is_core = bool(_cp.get("core")) or bool(_cp.get("manifold_engine")) or t == "ss_mani_eng"
        if is_core:
            painter.setPen(Qt.NoPen)                       # 光晕画在身子底下 (外浅内深两层)
            _ha = 38 if _CUR_THEME != "light" else 90
            for _pad, _al in ((7.0, int(_ha * 0.45)), (3.5, _ha)):
                painter.setBrush(QBrush(QColor(255, 197, 61, _al)))
                painter.drawRoundedRect(QRectF(-_pad, -_pad, self.w + 2 * _pad, self.h + 2 * _pad), 12, 12)
        # 主体
        grad = QLinearGradient(0, 0, 0, self.h)
        grad.setColorAt(0, QColor(pal["node_top"]))
        grad.setColorAt(1, QColor(pal["node_bot"]))
        if is_core:                        # 核心: 琥珀金渐变 (深棕金→近黑金), 与冷色节点强对比
            grad.setColorAt(0, QColor("#6B4A00" if _CUR_THEME != "light" else "#FFE9A8"))
            grad.setColorAt(1, QColor("#2A1C00" if _CUR_THEME != "light" else "#FFD979"))
        painter.setBrush(grad)
        pen = QPen(color, 2.8 if status == "step_active" else 1.6)
        # 训练/推理开关: 激活路径金色边框, 未激活灰显 (mode_off → 全灰)
        if mode_off:
            color = QColor("#57606a")
            pen = QPen(QColor("#57606a"), 1.2)
        # 激活的数据源节点 (CICD 主控台): 金色加粗边框 + ▶ 徽章
        params = self.node.get("params", {})
        is_active_src = params.get("source") and params.get("active")
        if is_active_src:
            pen = QPen(QColor("#ffd700"), 2.6)
        if self.isSelected():
            pen.setWidthF(2.4)
            pen.setStyle(Qt.DashLine)
        # 引导高亮 (ACT-Meta 训练完成 → 金色粗框指引下一步节点)
        if self.node.get("hl"):
            pen = QPen(QColor("#ffd700"), 3.2)
        # ♻ 复用节点 (ACT vs SmolVLA 对比): 紫色粗框 + 复用徽章, 让用户清晰感知被两模型共用
        shared = self.node.get("params", {}).get("shared")
        if shared:
            pen = QPen(QColor("#a371f7"), 2.8)
        painter.setPen(pen)
        painter.drawRoundedRect(QRectF(0, 0, self.w, self.h), 6, 6)
        if is_core:
            # 核心金框: 只在"无状态/未选中/无引导"时加粗描金 (状态语义色优先, 不抢)
            if status == "idle" and not mode_off and not is_active_src and not self.isSelected() \
                    and not self.node.get("hl") and not shared:
                painter.setPen(QPen(QColor("#FFC53D"), 3.0))
                painter.drawRoundedRect(QRectF(0, 0, self.w, self.h), 6, 6)
            # ◉核心 徽章 (右上角, 金底黑字) —— 一眼标识"这是系统的中心"
            _bw, _bh2 = 54.0, 18.0
            _bx, _by = self.w - _bw - 6.0, 4.0
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor("#FFC53D")))
            painter.drawRoundedRect(QRectF(_bx, _by, _bw, _bh2), 9, 9)
            painter.setPen(QColor("#1A1200"))
            painter.setFont(_node_font(8, bold=True))
            painter.drawText(QRectF(_bx, _by, _bw, _bh2), Qt.AlignCenter, "◉ 核心")
            painter.setPen(pen)          # 还原, 别把金笔漏给后续分支
        # 🌉 桥接安全开关 (plan 节点底部, 2026-10-18 老倪: 「做的大一些, 明显提示, 这是个需要注意的安全开关」)
        #   设计: ① 高 34px 整条 + 2px 描边 (关=红 / 开=绿) ② 左侧实体拨杆 (灰/绿滑块 + 轨道)
        #        ③ 状态文字加粗: "已断开·不驱动" / "已接通·输出≤10mm/s" ④ 关着时右侧写"点此接通"
        #   唯一依据 = params.bridge_vff / bridge_vff_cap_mms / bridge_vff_deadband_mms
        if "bridge_vff" in params:
            # 🌉🛰 两个同样的开关 (老倪 2026-10-25): 左 = v_ff 桥接 · 右 = station 通道
            #   文字就是他要的两句: 「v_ff 连接 / v_ff 断开」「station 连接 / station 断开」, 绿=连接 红=断开
            #   唯一依据 = params.bridge_vff (桥接) / params.station_link (station 入口闸, 缺省连接)
            _swr = _bridge_sw_rects(self.w, self.h)
            _st_on = bool(params.get("station_link", True))
            for _k in BRIDGE_SW_KEYS:
                _rect = _swr[_k]
                if _k == "vff":
                    _sw_on = bool(params.get("bridge_vff"))
                    _t_on, _t_off = "v_ff 连接", "v_ff 断开"
                else:
                    _sw_on = _st_on
                    _t_on, _t_off = "station 连接", "station 断开"
                _edge = QColor("#3fb950") if _sw_on else QColor("#e05252")
                # 外发光 (连=绿雾 / 断=红雾) —— 画布上远远就能找到
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(QColor(_edge.red(), _edge.green(), _edge.blue(), 44 if _sw_on else 24)))
                painter.drawRoundedRect(_rect.adjusted(-2, -2, 2, 2), 9, 9)
                # 壳体
                painter.setPen(QPen(_edge, 2.0))
                painter.setBrush(QBrush(QColor("#0f2a1a") if _sw_on else QColor("#231417")))
                painter.drawRoundedRect(_rect, 7, 7)
                # 拨杆轨道 (半宽, 比原来窄一档, 给文字留位置)
                _trk = QRectF(_rect.left() + 5, _rect.center().y() - 8, 32, 16)
                painter.setPen(QPen(_edge if _sw_on else QColor("#8b949e"), 1.2))
                painter.setBrush(QBrush(QColor("#12351f") if _sw_on else QColor("#1a1f24")))
                painter.drawRoundedRect(_trk, 8, 8)
                _kx = _trk.right() - 9 if _sw_on else _trk.left() + 9
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(QColor("#3fb950") if _sw_on else QColor("#e05252")))
                painter.drawEllipse(QPointF(_kx, _trk.center().y()), 6.0, 6.0)
                # 文字: 主行 = 用户要的那句话 (放不下就省略, 不挤不裁); 次行 = 生效值/操作提示
                _tx = _trk.right() + 6
                _tw = _rect.right() - 5 - _tx
                _font1 = _node_font(NODE_SUB_PT, bold=True)
                painter.setFont(_font1)
                painter.setPen(QColor("#e6edf3") if _sw_on else QColor("#ff9f9f"))
                _t1 = _t_on if _sw_on else _t_off
                _fm1 = QFontMetrics(_font1)
                if _fm1.horizontalAdvance(_t1) > _tw:
                    _t1 = _fm1.elidedText(_t1, Qt.ElideRight, int(_tw))
                painter.drawText(QRectF(_tx, _rect.top() + 3, _tw, 14), Qt.AlignVCenter | Qt.AlignLeft, _t1)
                # 老倪 2026-10-25: 「点此接通 / 轨迹可下发 这几个字去掉, 太多了」⇒ 只留一句主文案, 不加次行

        # 🎛 AR / 真机 两个开关 (🤖 机器人执行器节点底部, 2026-10-27 老倪)
        #   左 = AR 场景: 绿=进 AR 场景控左右臂 · 红=AR 关(直接控制机器人)
        #   右 = 真机:   绿=已授权可下发     · 红=关(不发出真正指令, **默认关**)
        #   唯一依据 = params.ar_scene / params.real_auth (画布 JSON)
        if params.get("ar_real_sw"):
            _swr2 = _ar_real_sw_rects(self.w, self.h)
            for _k in AR_REAL_SW_KEYS:
                _rect = _swr2[_k]
                if _k == "ar":
                    _sw_on = bool(params.get("ar_scene"))
                    _t_on, _t_off = "AR 场景·控左右臂", "AR 关·控真机"
                else:
                    _sw_on = bool(params.get("real_auth"))
                    _t_on, _t_off = "真机 已授权·可下发", "真机 关·不发出"
                _edge = QColor("#3fb950") if _sw_on else QColor("#e05252")
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(QColor(_edge.red(), _edge.green(), _edge.blue(), 44 if _sw_on else 24)))
                painter.drawRoundedRect(_rect.adjusted(-2, -2, 2, 2), 9, 9)
                painter.setPen(QPen(_edge, 2.0))
                painter.setBrush(QBrush(QColor("#0f2a1a") if _sw_on else QColor("#231417")))
                painter.drawRoundedRect(_rect, 7, 7)
                _trk = QRectF(_rect.left() + 5, _rect.center().y() - 8, 26, 16)
                painter.setPen(QPen(_edge if _sw_on else QColor("#8b949e"), 1.2))
                painter.setBrush(QBrush(QColor("#12351f") if _sw_on else QColor("#1a1f24")))
                painter.drawRoundedRect(_trk, 8, 8)
                _kx = _trk.right() - 8 if _sw_on else _trk.left() + 8
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(QColor("#3fb950") if _sw_on else QColor("#e05252")))
                painter.drawEllipse(QPointF(_kx, _trk.center().y()), 5.5, 5.5)
                _tx2 = _trk.right() + 5
                _tw2 = _rect.right() - 4 - _tx2
                _font2 = _node_font(NODE_SUB_PT, bold=True)
                painter.setFont(_font2)
                painter.setPen(QColor("#e6edf3") if _sw_on else QColor("#ff9f9f"))
                _t2 = _t_on if _sw_on else _t_off
                _fm2 = QFontMetrics(_font2)
                if _fm2.horizontalAdvance(_t2) > _tw2:
                    _t2 = _fm2.elidedText(_t2, Qt.ElideRight, int(_tw2))
                painter.drawText(QRectF(_tx2, _rect.top() + 3, _tw2, 14), Qt.AlignVCenter | Qt.AlignLeft, _t2)

        # 🧭 能力档位开关 (2026-09-09 重新设计: 数据源层 radio 三档 L2/L3/L4,
        #   单击圆钮直选 / 双击循环 — 档位存 params.cap_level + module._cap_level)
        # 🧿 2026-09-28 老倪: 增加 **L5 档** (大模型视觉语言自动标注 → L2/L3/L4 监督 + 自动训练)
        #   → 四档 radio; 单选钮几何/hit-test/set 三处必须同步 (canvas_add_l5_node.py 有断言)
        if params.get("cap_switch"):
            _cap_cur = str(params.get("cap_level", "L2") or "L2").upper()
            # 🎯 2026-09-10: L4D 档并入 L4 (90° 抗干扰演示); 2026-09-28 增 L5
            _cap_cur = {"L4D": "L4"}.get(_cap_cur, _cap_cur if _cap_cur in ("L2", "L3", "L4", "L5") else "L2")
            # 🎨 2026-09-29 老倪:「能力档位 这个节点的字太多了, 太挤了 … 像这样的情况, 不要出现, 看不清的情况」
            #   原来标题预先固定 16 字「🧭 能力档位 (数据源层 · 单击直选/双击循环)」+ 9pt Arial(无中文字形)
            #   ⇒ 一行画不下被硬裁 + 和下面的 radio 挤在一起。现在:
            #   ① 标题只用**短标签**(走 node_display_name, ≤10 字, 与全画布同一套字体/规格);
            #   ② 括号里的操作提示搬进 tooltip (节点悬停能看), 不在框里挤;
            #   ③ 档位说明压到 ≤10 字 (一行放得下, 不再省略号);
            #   ④ 子标签放不下就不画 (宁可少画, 不可挤/裁)。
            _cap_lab = node_display_name(self.node.get("name") or "🧭 能力档位",
                                         NODE_LABEL_MAX_PX) or "🧭 能力档位"
            painter.setPen(QColor(pal["title"]))
            painter.setFont(_node_font(NODE_TITLE_PT, bold=True))
            painter.drawText(QRectF(12, 4, self.w - 24, 20), Qt.AlignVCenter | Qt.AlignLeft, _cap_lab)
            # 🎯 2026-09-10: L4 = 抗干扰 90° 演示全链; 🧿 2026-09-28: L5 = 大模型标注+自动训练
            _caps = [("L2", "插装"), ("L3", "全链"), ("L4", "抗干扰"), ("L5", "标注训")]
            _cw = (self.w - 24) / 4.0
            for _i, (_k, _kd) in enumerate(_caps):
                _on = (_k == _cap_cur)
                _cc = QColor("#ffd700") if _on else QColor("#57606a")
                _cx = 12 + _i * _cw
                # radio 圆钮
                painter.setBrush(QColor("#ffd700") if _on else QColor("#0d1117"))
                painter.setPen(QPen(_cc, 1.4))
                painter.drawEllipse(QPointF(_cx + 8, 37), 7, 7)
                if _on:
                    painter.setBrush(QColor("#ffd700"))
                    painter.drawEllipse(QPointF(_cx + 8, 37), 2.8, 2.8)
                painter.setPen(QColor("#e6edf3") if _on else QColor("#8b949e"))
                painter.setFont(_node_font(NODE_TITLE_PT, bold=bool(_on)))
                painter.drawText(QRectF(_cx + 20, 28, _cw - 16, 18), Qt.AlignVCenter | Qt.AlignLeft, _k)
                # 子标签: 量过放得下才画 (放不下不画, 避免"看不清")
                _kfm = QFontMetrics(_node_font(NODE_SUB_PT))
                _kw = _cw - 16
                _ks = _kd
                if _kfm.horizontalAdvance(_ks) > _kw:
                    _ks = _kfm.elidedText(_ks, Qt.ElideRight, int(_kw))
                if _kfm.horizontalAdvance(_ks) <= _kw:
                    painter.setFont(_node_font(NODE_SUB_PT))
                    painter.setPen(QColor("#8b949e"))
                    painter.drawText(QRectF(_cx + 20, 44, _kw, 14), Qt.AlignVCenter | Qt.AlignLeft, _ks)
            # 🧿 2026-09-28 老倪: **L5 档的运行进度直接画在"能力档位"节点上**
            #   他点的就是这个节点 → 不打开任何日志就能看见阶段在动。
            #   (只写 /tmp/simulink_log.txt = 他眼里"点了没反应" —— 现场实锤过)
            _l5l = [str(x)[:58] for x in (params.get("l5_lines") or [])][:2]
            if _l5l:
                _st = params.get("l5_state")
                for _i, _tx in enumerate(_l5l):
                    _c = (QColor("#ff7b72") if (_st == "error" and _i == 0) else
                          QColor("#ffd700") if (_i == 0 and _st == "running") else
                          QColor("#3fb950") if (_i == 0 and _st == "ok") else QColor("#8b949e"))
                    painter.setPen(_c)
                    painter.setFont(_node_font(NODE_SUB_PT, bold=(_i == 0)))
                    # 🎨 2026-09-29: 进度行是**运行期**文本 → 按框宽省略 (原来不省略 = 画到框外)
                    _fit_text(painter, QRectF(12, 58 + _i * 15, self.w - 24, 15),
                              _tx, Qt.AlignVCenter | Qt.AlignLeft)
            # desc (当前档说明, 底部小字) — 🎨 2026-09-29 老倪「字太多太挤」: 每档压到 ≤10 字, 一行放得下
            #   (原 L4/L5 说明 30~50 字 ⇒ 只能靠省略号, 现场看就是"看不清"; 详细链路在 tooltip/文档)
            _capdesc = {"L2": "插装即完成 · 8 段",
                        "L3": "全链: 插→拔→AOI→放回",
                        "L4": "抗干扰 90° 全链 · 真物理",
                        "L5": "自动标注 → 自动训练"}.get(_cap_cur, "")
            # 🎨 2026-09-29: 有运行进度行时, 矮框 (h<130) 不再挤一行说明 —— 宁可少一行, 不要叠字
            if (not _l5l) or self.h >= 130:
                painter.setFont(_node_font(NODE_SUB_PT))
                painter.setPen(QColor("#8b949e"))
                _fit_text(painter, QRectF(12, self.h - 22, self.w - 24, 16),
                          _capdesc, Qt.AlignVCenter | Qt.AlignLeft)
            return
        # 标题 (统一 9pt Bold, 超宽拆两行完整显示, 垂直居中 — 不截断/不逐节点降字号)
        # 🐛 2026-08-22 老倪: 原 9→8→7 逐节点降字号导致"大小不一", elidedText 截断"显示不全",
        #   固定 y=4 贴顶"不居中" → 统一 9pt + 拆两行 + 垂直居中
        painter.setPen(QColor(pal["title"]))
        name = self.node["name"]
        # 🔀 2026-09-18 三态模式开关: 节点标题**显示当前模式** (📷推理 / 🚀训练 / 🎯真机数据L2训练)
        #   — 画布上该节点 type=mode_switch, 标题若只显示节点名, 用户看不到自己选了什么模式
        _md = params.get("mode")
        if _md in MODE_ORDER:
            name = f"🔀 {MODE_LABEL.get(_md, _md)}"
        # 2026-08-25 老倪"字太挤": 右留 52px (原 36 → 字贴徽章), 允许拆到三行 (原最多两行硬塞)
        # 🐛 2026-08-28 老倪"字体大, 挤": 12/11/10 → 10/9/8 (192DPI 下 32px→27px)
        # 🐛 2026-09-09 老倪"还是大, 挤": 10/9/8 → 9/8/7 (27px→24px)
        # 🎨 2026-09-12 老倪: 标题统一规格 —— 固定 9pt Bold + 最多两行 + 超出省略号 + 悬停看全名
        #   (原实现: 逐节点 9→8→7 自适应降字号 → 大小不一; 无省略号 → 尾部字被静默裁掉=显示不全)
        avail = max(40, self.w - NODE_PAD_R)
        painter.setFont(_node_font(NODE_TITLE_PT, bold=True))
        _fm = painter.fontMetrics()
        # 🎨 2026-09-29 老倪「不要太多字数 · 要显示完整 · 不要被遮挡」:
        #   框里画的是**短显示名** (去括号补充 + 只留放得下的段), 数据名一字不改 ⇒ 零回归;
        #   短名一般单行放得下 ⇒ 不再"两行小字挤在框里", 观感=字少但更完整。
        paint_name = node_display_name(name, NODE_LABEL_MAX_PX)
        _lines, _trunc = _wrap_title(paint_name, _fm, avail)
        disp = "\n".join(_lines)
        try:      # 短名/省略号时用 tooltip 补全 (鼠标悬停即可看到完整节点名)
            if _trunc or str(paint_name) != str(name):
                self.setToolTip(f"{name}\n(框内显示短标签, 悬停可见完整名称)")
            elif str(self.toolTip() or "").startswith(str(name)):
                self.setToolTip("")
        except Exception:
            pass
        _draw_lines = _lines if _lines else [paint_name]
        # 🧩 2026-09-27 老倪: 节点里有实时帧时也按"视频节点"排版 (名字落左下, 画面居中不压字)
        _has_live_frame = (self.video_pixmap is not None and not self.video_pixmap.isNull())
        if params.get("video") or _has_live_frame:
            # 🎮 视频/推理节点: 名字放节点左下角 (像图片说明) — 统一 9pt + 省略号, 不压到画面
            painter.setPen(QColor(pal["title"]))
            painter.setFont(_node_font(NODE_TITLE_PT, bold=True))
            _fm2 = painter.fontMetrics()
            painter.drawText(QRectF(6, self.h - 18, self.w - 12, 14), Qt.AlignVCenter | Qt.AlignLeft,
                             _fm2.elidedText(str(paint_name), Qt.ElideRight, self.w - 12))
        else:
            _gfx = t in ("yolo_gate", "train_gate", "mode_switch", "switch", "coord_overlay")
            painter.setPen(QColor(pal["title"]))
            painter.setFont(_node_font(NODE_TITLE_PT, bold=True))
            _fm2 = painter.fontMetrics()
            _lh = _fm2.height() + 1                     # 固定行高 (字号固定 → 行距一致, 不再挤)
            _top, _box_h = (8.0, self.h - 16.0) if _gfx else (10.0, self.h - 26.0)
            # 🎨 2026-09-29: L5 闭环节点下半部分被 3 行运行状态占用 (h-62 起) —— 标题只占
            #   上面那块, 不再"垂直居中"压到状态行上 (现场: 紫字/白字上下叠 = 只看到一半)
            if params.get("l5_loop"):
                _top = 8.0
                _box_h = max(20.0, (self.h - 62.0) - _top - 6.0)
            _n = len(_draw_lines)
            _y0 = _top + max(0.0, (_box_h - _n * _lh) / 2.0)     # 多行也垂直居中
            for _i, _ln in enumerate(_draw_lines):
                painter.drawText(QRectF(NODE_PAD_L, _y0 + _i * _lh, self.w - NODE_PAD_R, _lh),
                                 Qt.AlignVCenter | Qt.AlignLeft, _ln)
        # 🎥 2026-08-18: 画布内嵌视频帧 — 操作视频节点 (视频画面画在节点主体内)
        if self.video_pixmap is not None and not self.video_pixmap.isNull():
            try:
                vw, vh = self.w - 8, self.h - 34
                if vw > 20 and vh > 20:
                    pm = self.video_pixmap
                    if pm.width() > vw or pm.height() > vh:
                        pm = pm.scaled(int(vw), int(vh), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    px = (self.w - pm.width()) / 2
                    py = 4 + (vh - pm.height()) / 2
                    painter.setPen(Qt.NoPen)
                    painter.drawPixmap(QRectF(px, py, pm.width(), pm.height()), pm,
                                       QRectF(0, 0, pm.width(), pm.height()))
                    if self.video_overlay:
                        painter.setPen(QColor("#8b949e"))
                        painter.setFont(_node_font(NODE_SUB_PT))
                        painter.drawText(QRectF(6, 4, self.w - 12, 12),
                                         Qt.AlignLeft | Qt.AlignTop, self.video_overlay)
            except Exception:
                pass
        # ⚙️ 2026-08-14 老倪: Z700 内部模块 — 前馈PD 标定层 (Kp/K_ff/Kd/限幅/阈值)
        # 🐛 2026-08-15 老倪: "字都重叠了" — 原参数一行拼接 + desc 不画 + h=50 太矮 →
        # 重排三区: 标题 / desc(2行) / 参数(每行一个, 变量名彩色+值白色)
        if params.get("z700_internal"):
            # ── 第一区: 类型标签 (模块角色) ──
            painter.setPen(QColor(pal["label"]))
            painter.setFont(_node_font(NODE_SUB_PT))
            role = {"感知链": "前馈·观测", "双脑": "前馈·预测",
                    "状态机": "串联·P", "动作": "串联·D"}.get(name.replace("🎯 ", "").replace("🧠 ", "").replace("❖ ", "").replace("🎮 ", ""), "")
            if role:
                painter.drawText(QRectF(12, 24, self.w - 20, 14), Qt.AlignVCenter | Qt.AlignLeft,
                                 f"▸ {role}")
            # ── 第二区: desc (最多 2 行, 超长省略) ──
            desc = params.get("desc", "")
            if desc:
                painter.setPen(QColor("#8b949e"))
                painter.setFont(_node_font(NODE_SUB_PT))
                _fm = painter.fontMetrics()
                _avail = self.w - 20
                _d1 = _fm.elidedText(desc, Qt.ElideRight, _avail)
                painter.drawText(QRectF(12, 40, self.w - 20, 13), Qt.AlignVCenter | Qt.AlignLeft, _d1)
            # ── 第三区: 参数 (每行一个, 变量名青色 + 值白色) ──
            _pkeys = [k for k in ("Kp", "K_ff", "Kd", "thresh") if k in params]
            if "limit" in params:
                _pkeys.append("limit")
            _py = 55
            _ph = 15
            for _k in _pkeys:
                _v = params[_k]
                if isinstance(_v, list):
                    _vs = "[" + ", ".join(f"{x:g}" for x in _v) + "]"
                elif isinstance(_v, float):
                    _vs = f"{_v:g}"
                else:
                    _vs = str(_v)
                # 变量名 (青色)
                painter.setPen(QColor("#58a6ff"))
                painter.setFont(_node_mono(NODE_SUB_PT, bold=True))
                painter.drawText(QRectF(12, _py, self.w - 20, _ph), Qt.AlignVCenter | Qt.AlignLeft, _k)
                # 值 (白色, 右对齐)
                painter.setPen(QColor("#e6edf3"))
                painter.setFont(_node_mono(NODE_SUB_PT))
                painter.drawText(QRectF(12, _py, self.w - 24, _ph), Qt.AlignVCenter | Qt.AlignRight, _vs)
                _py += _ph
        # 🤖 2026-08-09 老倪: 场景节点 — 右上角画小机器人图标 (参考半导体产线机器人)
        if t == "scene":
            try:
                _rx = self.w - 26
                _ry = 2
                _rc = QColor("#00d4aa")
                painter.setRenderHint(QPainter.Antialiasing)
                # 天线
                painter.setPen(QPen(_rc, 1.2))
                painter.drawLine(QPointF(_rx + 8, _ry - 1), QPointF(_rx + 8, _ry + 4))
                painter.drawEllipse(QPointF(_rx + 8, _ry - 3), 2.5, 2.5)
                # 头 (圆角矩形)
                painter.setBrush(QColor(0, 212, 170, 60))
                painter.drawRoundedRect(QRectF(_rx, _ry + 4, 16, 13), 3, 3)
                # 眼睛
                painter.setPen(QPen(_rc, 1.1))
                painter.drawPoint(QPointF(_rx + 5, _ry + 9))
                painter.drawPoint(QPointF(_rx + 11, _ry + 9))
                # 身体
                painter.drawRoundedRect(QRectF(_rx + 3, _ry + 19, 10, 9), 2, 2)
                # 手臂
                painter.drawLine(QPointF(_rx + 1, _ry + 21), QPointF(_rx - 2, _ry + 26))
                painter.drawLine(QPointF(_rx + 15, _ry + 21), QPointF(_rx + 18, _ry + 26))
            except Exception:
                pass
        # 🌐 2026-08-08 老倪: 画布节点全局 ID — 🐛 2026-08-12 老倪: 仅悬停显示
        # (右上角青色粗体 9px) — 常显占视觉, 用户要求鼠标放上才显示
        try:
            if getattr(self, "_hover", False) and self.node.get("type") != "row_bg":
                # 🐛 2026-08-12 老倪: ID 显示在右下角 (用户要求, 不遮挡标题/desc 主区)
                painter.setPen(QColor("#e6edf3"))
                painter.setFont(_node_font(NODE_SUB_PT, bold=True))
                nid = self.node.get("nid") or str(self.node.get("id", ""))
                painter.drawText(QRectF(8, self.h - 16, self.w - 16, 14), Qt.AlignRight | Qt.AlignVCenter, nid)
        except Exception:
            pass
        # 🐛 2026-08-22 老倪: 删除灰色小字(类型标签/状态文字) — 方块只留白色名称+状态徽章,
        #   保留 checkbox/圆点/加号等图形状态指示 (switch 数据源看端口颜色, train_gate 看 checkbox)
        if t == "yolo_gate":
            # 🎯 YOLO 感知开关 checkbox (勾选=开 39D)
            en = params.get("yolo_enabled", True)
            gate_col = QColor("#d4a800") if en else QColor("#8b949e")
            cb = QRectF(12, 24, 13, 13)
            painter.setBrush(QColor("#0d1117"))
            painter.setPen(QPen(gate_col, 1.4))
            painter.drawRect(cb)
            if en:
                painter.setPen(QPen(gate_col, 1.8))
                painter.drawLine(QPointF(cb.x()+2, cb.y()+7), QPointF(cb.x()+5, cb.y()+10))
                painter.drawLine(QPointF(cb.x()+5, cb.y()+10), QPointF(cb.x()+11, cb.y()+3))
        elif t == "coord_overlay":
            # 🧩 结构条件: 画 + 号 (叠加标志)
            px, py = 18, 30
            painter.setPen(QPen(QColor("#58a6ff"), 1.8))
            painter.drawLine(QPointF(px-6, py), QPointF(px+6, py))
            painter.drawLine(QPointF(px, py-6), QPointF(px, py+6))
        elif params.get("src_switch"):
            # 🔀 数据源切换 (2026-09-16 老倪: 真机 → 插拔场景 → 摆盘场景, 就做在 📦 数据源节点上, 不加连线)
            _st = _src_norm(params.get("src_state"))
            _on = _src_is_real(_st)
            _col = QColor("#3fb950" if _on else "#d29922")     # 真机=绿, 插拔/摆盘场景=琥珀 (一眼看出在哪个源)
            _r = QRectF(8, self.h - 26, self.w - 16, 20)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(QBrush(QColor("#0d1117")))
            painter.setPen(QPen(_col, 1.3))
            painter.drawRoundedRect(_r, 10, 10)
            painter.setBrush(QBrush(_col))
            painter.drawEllipse(QRectF(_r.x() + 5, _r.y() + 6, 8, 8))
            painter.setPen(QPen(_col, 1.0))
            painter.drawText(_r.adjusted(18, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft,
                             f"数据源: {_st}")
        elif params.get("l5_loop"):
            # 🧿 2026-09-28 L5 标注→训练闭环节点: **把闭环进度画在画布上**
            #   (老倪口径: 点运行后用户正看的界面必须变 —— 只写日志 = 用户眼里"没反应")
            _lines = [str(x) for x in (params.get("l5_lines") or [])][:3]
            if not _lines:
                _lines = ["待启动: 选 L5 档 → 点 ▶运行", "(双击本节点看闭环状态/产物)"]
            _bad = params.get("l5_state") == "error"
            painter.setRenderHint(QPainter.Antialiasing)
            for _i, _tx in enumerate(_lines):
                painter.setPen(QColor("#ff7b72") if (_bad and _i == 0) else
                               (QColor("#a371f7") if _i == 0 else QColor("#8b949e")))
                painter.setFont(_node_font(NODE_SUB_PT, bold=(_i == 0)))
                # 🎨 2026-09-29 老倪「VEH.5.006 框里字只能看到一半」根因一行:
                #   原 `str(x)[:64]` 只按**字数**截, 64 个中文字 ≈ 850px 塞进 406px 的框里,
                #   drawText 的矩形不裁剪 ⇒ 直接画到框外 (邻居/色带压住 → 现场看到"半个字")。
                #   改成按**框宽**省略 (elide), 完整串进 tooltip。
                _shown = _fit_text(painter, QRectF(12, self.h - 62 + _i * 18, self.w - 24, 16),
                                   _tx, Qt.AlignVCenter | Qt.AlignLeft)
                if _i == 0 and _shown != str(_tx):
                    try:
                        self.setToolTip(str(self.node.get("name")) + "\n" + "\n".join(str(x) for x in _lines))
                    except Exception:
                        pass
        elif t == "mode_switch":
            # 🔀 训练/推理模式开关: 圆点指示 (绿=训练 蓝=推理 橙=真机数据 L2 训练)
            md = params.get("mode", "train")
            md_col = QColor(MODE_COLOR.get(md, "#3fb950"))
            painter.setBrush(QColor("#0d1117"))
            painter.setPen(QPen(md_col, 1.4))
            painter.drawEllipse(QRectF(14, 26, 13, 13))
            painter.setBrush(QColor(md_col))
            painter.drawEllipse(QRectF(17.5, 29.5, 6, 6))
        elif t == "train_gate":
            # ☑ 训练开关 checkbox (勾选=训练)
            en = params.get("train_enabled", True)
            gate_col = QColor("#3fb950") if en else QColor("#f85149")
            cb = QRectF(12, 24, 13, 13)
            painter.setBrush(QColor("#0d1117"))
            painter.setPen(QPen(gate_col, 1.4))
            painter.drawRect(cb)
            if en:
                painter.setPen(QPen(gate_col, 1.8))
                painter.drawLine(QPointF(cb.left() + 2.5, cb.top() + 6.5),
                                 QPointF(cb.left() + 5.5, cb.top() + 9.5))
                painter.drawLine(QPointF(cb.left() + 5.5, cb.top() + 9.5),
                                 QPointF(cb.left() + 10.5, cb.top() + 3.5))
        # 状态徽章 (右上角: ● 运行中 / ✓ 成功 / ✕ 失败)
        st_icon = {"running": "●", "success": "✓", "error": "✕"}.get(status, "")
        if is_active_src:
            st_icon = "▶"  # 激活数据源
        if shared:
            st_icon = "♻"  # 复用节点 (被两模型共用, 紫框)
        if st_icon:
            painter.setPen(color)
            painter.setFont(_node_font(NODE_SUB_PT, bold=True))
            painter.drawText(QRectF(self.w - 22, 2, 20, 16), Qt.AlignRight | Qt.AlignVCenter, st_icon)
        # 端口: Switch 双输入 (左上下) + 单输出 (右中); 其他节点单进单出
        if t == "switch":
            sel = params.get("switch", "orin")
            for idx, key in ((0, "orin"), (1, "metaworld")):
                py = 12 + idx * 26  # 上: in1(orin) 下: in2(metaworld)
                active = (key == sel)
                painter.setBrush(QColor("#3fb950") if active else color)
                painter.setPen(QPen(QColor(pal["port_edge"]), 1))
                r = 7 if active else 5
                painter.drawEllipse(QPointF(0, py), r, r)
            painter.setBrush(color)
            painter.setPen(QPen(QColor(pal["port_edge"]), 1))
            painter.drawEllipse(QPointF(self.w, self.h / 2), 6, 6)
        else:
            # 📐 端口垂直分布 (2026-08-07): 多入/多出节点端口散开, 与连线终点对齐;
            # 无连线保持中间单端口 (拖线起点/终点交互不变)
            nid = self.node["id"]
            n_in = sum(1 for l in self.scene_ref.links if l["t"] == nid)
            n_out = sum(1 for l in self.scene_ref.links if l["f"] == nid)
            if n_in:
                for i in range(n_in):
                    py = self.h * (i + 1) / (n_in + 1)
                    painter.setBrush(color)
                    painter.setPen(QPen(QColor(pal["port_edge"]), 1))
                    painter.drawEllipse(QPointF(0, py), 6, 6)
            else:
                painter.setBrush(color)
                painter.setPen(QPen(QColor(pal["port_edge"]), 1))
                painter.drawEllipse(QPointF(0, self.h / 2), 6, 6)
            if n_out:
                for i in range(n_out):
                    py = self.h * (i + 1) / (n_out + 1)
                    painter.setBrush(color)
                    painter.setPen(QPen(QColor(pal["port_edge"]), 1))
                    painter.drawEllipse(QPointF(self.w, py), 6, 6)
            else:
                painter.setBrush(color)
                painter.setPen(QPen(QColor(pal["port_edge"]), 1))
                painter.drawEllipse(QPointF(self.w, self.h / 2), 6, 6)
        # 🐛 2026-08-22 老倪: 删除参数摘要灰色小字 ("steps=4000"/"policy=act" 等) — 方块只留白色名称+状态徽章
        # 📥 Excel 导出按钮 (2026-08-20 老倪: 🛠技能编排器 / 🎯YOLO 节点右下角)
        if params.get("skill_composer") or params.get("detection_targets"):
            try:
                # 🎨 2026-09-29: 原来 34px 宽的按钮里塞 43px 的「📥 导出」9pt Arial ⇒ 字被按钮裁掉
                #   (老倪: 不要"看不清"的情况)。统一字体 + 加宽按钮 + 量过再画(必要时省略号)。
                btn = QRectF(self.w - 52, self.h - 22, 48, 18)
                painter.setPen(QPen(QColor("#a371f7"), 1))
                painter.setBrush(QColor("#2d1b4e"))
                painter.drawRoundedRect(btn, 4, 4)
                painter.setPen(QColor("#e6edf3"))
                _bfm = QFontMetrics(_node_font(NODE_SUB_PT, bold=True))
                painter.setFont(_node_font(NODE_SUB_PT, bold=True))
                _btxt = "📥 导出"
                _bw = btn.width() - 6
                if _bfm.horizontalAdvance(_btxt) > _bw:
                    _btxt = _bfm.elidedText(_btxt, Qt.ElideRight, int(_bw))
                painter.drawText(btn, Qt.AlignCenter, _btxt)
            except Exception:
                pass

    # ── ⚙️ Z700 内部模块独立绘制 (2026-08-15 老倪: "字还是重叠" 最终方案) ──
    # 完全自包含: 背景/标题/角色/desc/参数/端口 全在本方法, 不依赖通用 paint 路径
    def _paint_internal(self, painter, pal, color, status):
        p = self.node.get("params", {})
        name = self.node.get("name", "?")
        w, h = self.w, self.h
        # 🐛 2026-08-15: 独立分支在 paint 的 pal 定义之前 → 自取 (THEMES 是模块常量)
        if pal is None:
            pal = THEMES[_CUR_THEME]
        # 背景 (与通用一致的渐变+边框)
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0, QColor(pal["node_top"]))
        grad.setColorAt(1, QColor(pal["node_bot"]))
        painter.setBrush(grad)
        pen = QPen(QColor(color), 1.6)
        painter.setPen(pen)
        painter.drawRoundedRect(QRectF(0, 0, w, h), 6, 6)
        # 标题 (顶部, 9px Bold)
        painter.setPen(QColor(pal["title"]))
        painter.setFont(_node_font(NODE_TITLE_PT, bold=True))
        _disp = name
        _fm = painter.fontMetrics()
        if _fm.horizontalAdvance(_disp) > w - 20:
            _disp = _fm.elidedText(_disp, Qt.ElideRight, w - 20)
        painter.drawText(QRectF(10, 2, w - 20, 20), Qt.AlignVCenter | Qt.AlignLeft, _disp)
        # 角色标签 (y=24, 7px, 蓝)
        role = {"感知链": "前馈·观测", "双脑": "前馈·预测",
                "状态机": "串联·P", "动作": "串联·D"}.get(
            name.replace("🎯 ", "").replace("🧠 ", "").replace("❖ ", "").replace("🎮 ", ""), "")
        painter.setPen(QColor("#58a6ff"))
        painter.setFont(_node_font(NODE_SUB_PT))
        if role:
            painter.drawText(QRectF(10, 22, w - 20, 13), Qt.AlignVCenter | Qt.AlignLeft, f"▸ {role}")
        # desc (y=38, 7px 灰, 单行省略)
        desc = p.get("desc", "")
        if desc:
            painter.setPen(QColor("#8b949e"))
            painter.setFont(_node_font(NODE_SUB_PT))
            _fm = painter.fontMetrics()
            painter.drawText(QRectF(10, 37, w - 20, 12), Qt.AlignVCenter | Qt.AlignLeft,
                             _fm.elidedText(desc, Qt.ElideRight, w - 20))
        # 参数区 (y=52 起, 每行 15px: 变量名青左 + 值白右)
        # 🐛 2026-08-15: 感知链 Kp→K_obs (观测增益 y=Cx, 非比例增益 — 与状态机 Kp 区分)
        _pkeys = [k for k in ("Kp", "K_obs", "K_ff", "Kd", "thresh") if k in p]
        if "limit" in p:
            _pkeys.append("limit")
        _py = 52
        _ph = 15
        for _k in _pkeys:
            _v = p[_k]
            if isinstance(_v, list):
                _vs = "[" + ", ".join(f"{x:g}" for x in _v) + "]"
            elif isinstance(_v, float):
                _vs = f"{_v:g}"
            else:
                _vs = str(_v)
            painter.setPen(QColor("#58a6ff"))
            painter.setFont(_node_mono(NODE_SUB_PT, bold=True))
            painter.drawText(QRectF(10, _py, w - 20, _ph), Qt.AlignVCenter | Qt.AlignLeft, _k)
            painter.setPen(QColor("#e6edf3"))
            painter.setFont(_node_mono(NODE_SUB_PT))
            painter.drawText(QRectF(10, _py, w - 22, _ph), Qt.AlignVCenter | Qt.AlignRight, _vs)
            _py += _ph
        # 端口锚点 (in1 左 / out1 右 — 连线依赖, 不能省)
        painter.setBrush(color)
        painter.setPen(QPen(QColor(pal["port_edge"]), 1))
        painter.drawEllipse(QPointF(0, h / 2), 6, 6)
        painter.drawEllipse(QPointF(w, h / 2), 6, 6)

    def _mw_badge(self, painter):
        """🧩 2026-10-17 老倪: 「状态空间每个模块, 要在每个 node 里显示加载」——

        每个画布节点在 src/lerobot/middleware/nodes/ 里都有一个模块; 右下角显示它**加载在哪条总线上**:
            绿 ◉DDS  = 550B 标定版 (DDS 总线)
            灰 ◉内存 = 550A / 550C (共享内存总线)
        没有规格的节点 (背景色带/装饰) 不画, 不干扰画面。
        """
        try:
            if self.node.get("type") in ("row_bg", "bg"):
                return
            _mw = _mw_status_map()
            _sp = _mw["by_id"].get(self.node.get("id") or "")
            if _sp is None:
                return
            w, h = self.w, self.h
            _on = bool(_mw["enabled"])
            painter.save()
            painter.setPen(QColor("#3fb950") if _on else QColor("#8b949e"))
            painter.setFont(_node_font(max(6, NODE_SUB_PT - 1)))
            painter.drawText(QRectF(max(6, w - 68), h - 15, 62, 12),
                             Qt.AlignVCenter | Qt.AlignRight, "◉" + ("DDS" if _on else "内存"))
            painter.restore()
            _tip = ("%s\n🧩 中间件模块: %s\n输入 %s → 输出 %s\n实现: %s\n总线: %s"
                    % (self.node.get("name", ""), _sp.module_name + ".py",
                       ",".join(_sp.inputs) or "-", ",".join(_sp.outputs) or "-",
                       _sp.impl_key or "(未绑定)", _mw["bus"]))
            if getattr(self, "_mw_tip", "") != _tip:
                self._mw_tip = _tip
                self.setToolTip(_tip)
        except Exception:                                                      # noqa: BLE001
            pass

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange:
            self.node["x"] = round(value.x())
            self.node["y"] = round(value.y())
            self.scene_ref.on_node_moved(self)
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, e):
        # CICD 主控台: 双击节点 → 数据源切换 / 运行环节 / 参数框
        self.scene_ref.on_node_activated(self.node)
        e.accept()

    # ⚠️ 无 contextMenuEvent — 右键统一走 SimCanvas.mousePressEvent(RightButton) 分支:
    #   系统 QContextMenuEvent 的 screenPos 在 WSLg 虚拟屏坐标异常(菜单弹出屏幕外=没反应),
    #   且与 canvas 分支会双弹. 菜单用 viewport().mapToGlobal(e.pos()) 坐标最可靠.


# ════════════════════════════════════════════════════════════════
# 连线 (贝塞尔, 与 web 同款)
# ════════════════════════════════════════════════════════════════
class SimLinkItem(QGraphicsObject):
    def __init__(self, link, src, dst, scene_ref):
        super().__init__()
        self.link = link
        self.src = src
        self.dst = dst
        self.scene_ref = scene_ref
        self.setZValue(5)
        self.setFlags(QGraphicsItem.ItemIsSelectable)
        self.setAcceptHoverEvents(True)
        self._hover = False
        self._flow_offset = 0.0   # 流动动画偏移 (运行中)
        self._ss_hl = False       # 🎯 状态空间变量监控高亮 (选中右侧变量 → 金色加粗)
        # 🐛 2026-08-15 老倪: "启动狂闪黑条" — 原无条件 start(80) 每 80ms 全画布连线重绘,
        #   VcXsrv 网络合成下闪成黑条。改惰性: 平时不启动, 仅在真正流动时由外部唤醒。
        self._anim_timer = _tq(self)   # 🐛 2026-08-18 挂 parent
        self._anim_timer.timeout.connect(self._tick_flow)
        # 不 start — 需要动画时由 _wake_flow_anim() 启动

    def _switch_active(self):
        """链路流入 Switch 节点时, 是否被当前路由选中:
        选中 → 正常(可流动); 未选中 → 停流+暗灰 (老倪 2026-08-02: '选metaworld, orin那条线不该流动')"""
        dst = self.dst.node
        if dst.get("type") != "switch":
            return True
        sel = dst.get("params", {}).get("switch", "orin")
        src = self.src.node
        side = src.get("params", {}).get("source")
        if side:
            return side == sel
        nm = src.get("name", "").lower()
        if "orin" in nm:
            return sel == "orin"
        if "metaworld" in nm:
            return sel == "metaworld"
        return True

    def _wake_flow_anim(self):
        """外部唤醒: 节点状态变化/加载画布后调用
        🐛 2026-08-15: dash 动画已改静态高亮 — 无需 timer, 只重绘一次反映流动状态"""
        if self._anim_timer.isActive():
            self._anim_timer.stop()
        self.update()

    def _tick_flow(self):
        """🐛 2026-08-15: dash 动画已废弃 (VcXsrv 黑条) — 不再推进偏移, 只停表"""
        self._anim_timer.stop()
        if self._flow_offset != 0:
            self._flow_offset = 0
            self.update()

    # 🐛 2026-08-15 老倪: "屏幕还是闪烁" — 无 switch 画布 (ff_pd_top) _switch_active
    #   恒 True, 运行后节点 success → 连线动画永不停 → 每 80ms 全画布重绘 (VcXsrv 狂闪)。
    #   运行结束必须显式停所有连线动画 (模拟 Simulink 运行完信号流静止)。
    def stop_all_flow(self):
        if self._anim_timer.isActive():
            self._anim_timer.stop()
        if self._flow_offset != 0:
            self._flow_offset = 0
            self.update()

    def boundingRect(self):
        """动态覆盖实际路径区域 (Simulink 连线命中区), 避免固定矩形"""
        path = self._path()
        r = path.boundingRect()
        return r.adjusted(-12, -12, 12, 12)

    def shape(self):
        """连线命中区域 = 路径本身 (细长), 避免巨大矩形误吞点击"""
        stroker = QPainterPathStroker()
        stroker.setWidth(14)
        return stroker.createStroke(self._path())

    def _path(self):
        a = self.src.scenePos()
        b = self.dst.scenePos()
        # 📐 端口垂直分布 (2026-08-07): 按 _draw_links 预分配的序号/总数,
        #   switch 特殊双输入端口保持固定位置
        if self.src.node.get("type") == "switch":
            ax, ay = a.x() + self.src.w, a.y() + self.src.h / 2
        else:
            fo, no = self.link.get("_fo", 0), self.link.get("_no", 1)
            ax = a.x() + self.src.w
            ay = a.y() + self.src.h * (fo + 1) / (no + 1)
        if self.dst.node.get("type") == "switch":
            bx, by = b.x(), b.y() + self.dst.h / 2
        else:
            ti, mi = self.link.get("_ti", 0), self.link.get("_mi", 1)
            bx = b.x()
            by = b.y() + self.dst.h * (ti + 1) / (mi + 1)
        c1x, c2x = ax + (bx - ax) * .5, bx - (bx - ax) * .5
        # 贝塞尔曲线 (Simulink 风格) — 2026-08-19 曾临时改折线排查连线消失,
        # 真根因=mode_switch KeyError 加载中断 (已修), 曲线本身无问题, 恢复
        path = QPainterPath(QPointF(ax, ay))
        path.cubicTo(c1x, ay, c2x, by, bx, by)
        return path

    def paint(self, painter, opt, widget=None):
        t = self.src.node["type"]
        color = QColor(COLORS.get(t, "#58a6ff"))
        painter.setRenderHint(QPainter.Antialiasing)
        path = self._path()
        active = self._switch_active()
        # 未选中链路 (switch 未选该输入): 暗灰实线, 永不流动 — 与选中链路明显区分
        # 🐛 2026-08-06 修复: 原 pal["inactive"] 引用已删除的主题字典 → NameError 反复崩溃
        if not active:
            color = QColor("#8b949e")  # 未选中暗灰
        pen = QPen(color, 2.5 if self._hover or self.isSelected() else 1.8)
        # 数据流动画: 链路被 switch 选中 且 源节点成功/运行中 → 虚线流动
        # 🐛 2026-08-15 老倪: "黑色条纹闪烁" — VcXsrv 网络合成下 dash 动画每 80ms 重绘
        #   整条线 → 渲染成移动黑条。根治: 流动不再用 dash 动画 (timer 全停),
        #   改静态高亮 (加粗 + 亮色) 表达"数据流过", 信号流状态一眼可辨且零闪烁。
        flowing = active and self.src.node.get("status") in ("success", "running")
        if flowing:
            pen.setWidthF(3.2)               # 流动 = 加粗
            color = color.lighter(135)       # + 提亮 (青/绿色系更亮)
            pen.setColor(color)
        elif self.isSelected():
            pen.setStyle(Qt.DashLine)
        # 🎯 状态空间变量监控高亮 (2026-08-20 老倪): 选中右侧变量 → 金色加粗实线, 优先级最高
        if self._ss_hl:
            pen = QPen(QColor("#ffd700"), 4.2)
            pen.setStyle(Qt.SolidLine)
        painter.setPen(pen)
        painter.drawPath(path)
        # 🏷 数据流标签 (2026-08-05 老倪: 数据节点三路输出 图像/状态/动作 要标清楚)
        # 画在贝塞尔中点, 半透明底 + 主题色文字, 不干扰连线
        lbl = self.link.get("label", "")
        if lbl:
            mid = path.pointAtPercent(0.5)
            painter.setFont(_node_mono(NODE_SUB_PT))
            fm = painter.fontMetrics()
            lw = fm.horizontalAdvance(lbl) + 8
            lh = fm.height() + 2
            lr = QRectF(mid.x() - lw / 2, mid.y() - lh / 2, lw, lh)
            painter.setBrush(QColor(0, 0, 0, 160))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(lr, 3, 3)
            painter.setPen(QColor("#e6edf3"))
            painter.drawText(lr, Qt.AlignCenter, lbl)
        # 箭头 (指向输入, 2026-08-07: 与端口分布一致)
        b = self.dst.scenePos()
        if self.dst.node.get("type") == "switch":
            bx, by = b.x(), b.y() + self.dst.h / 2
        else:
            ti, mi = self.link.get("_ti", 0), self.link.get("_mi", 1)
            bx = b.x()
            by = b.y() + self.dst.h * (ti + 1) / (mi + 1)
        painter.setBrush(color)
        painter.setPen(Qt.NoPen)
        tri = QPolygonF([QPointF(bx - 3, by - 4), QPointF(bx - 3, by + 4), QPointF(bx + 4, by)])
        painter.drawPolygon(tri)

    def hoverEnterEvent(self, e):
        self._hover = True; self.update(); e.accept()

    def hoverLeaveEvent(self, e):
        self._hover = False; self.update(); e.accept()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            # 🎯 左键 = 选择数据接口 (2026-08-21 老倪: 不再左键删除, 删除改右键菜单)
            # 选中连线 + 联动右侧数据空间高亮显示该连线承载的数据类型/数值
            self.setSelected(True)
            try:
                mod = getattr(self.scene_ref, "module", None)
                if mod is not None and hasattr(mod, "_on_link_selected"):
                    mod._on_link_selected(self)
            except Exception:
                pass
            e.accept()
        else:
            super().mousePressEvent(e)


# ════════════════════════════════════════════════════════════════
# 画布视图
# ════════════════════════════════════════════════════════════════
# 🔀 2026-10-11 老倪: 「状态空间的数据源, 原来是 真机/仿真; 现在改成 真机/插拔场景/摆盘场景」
#   真机     = Orin 远程只读 (原样, _data_source="bypass_real"), 场景唯一依据不动
#   插拔场景 = 原来的「仿真」那条算路 (metaworld 前馈/演示数据) + 全局场景唯一依据切 SS-EPI-CORNER
#   摆盘场景 = 同一套仿真算路 + 全局场景唯一依据切 SS-TRAY-PLACE
#   🥽 2026-10-12 老倪: 「任务1 FW 对应插拔场景; 任务6 TRAY 对应摆盘场景; 任务7 AOI 对应 AR场景」⇒ 数据源多一态:
#     AR场景 = 底图就是**状态空间工程的视频数据源**(4 台相机实拍同一场景) + AOI/空间点位/TCP 叠加, 没有仿真场景目录。
SRC_CYCLE = ("真机", "插拔场景", "摆盘场景", "AR场景")
SRC_SCENE_ID = {"插拔场景": "SS-EPI-CORNER", "摆盘场景": "SS-TRAY-PLACE"}
SRC_DESC = {"真机": "📡 真机 (Orin 远程只读: TCP位姿/关节/力/夹爪/图像)",
            "插拔场景": "🧩 插拔场景 (SS-EPI-CORNER)",
            "摆盘场景": "🧩 摆盘场景 (SS-TRAY-PLACE)",
            "AR场景": "🥽 AR场景 (状态空间工程视频源实拍 + AOI/空间点位叠加) · 8793/ar"}


def _lan_host():
    """本机在局域网上的出口地址 (给浏览器 URL 用; 取不到就 127.0.0.1)。"""
    import socket as _sk
    try:
        _s = _sk.socket(_sk.AF_INET, _sk.SOCK_DGRAM)
        _s.connect(("10.255.255.255", 1))       # 不真发包, 只为取出口网卡地址
        _h = _s.getsockname()[0]
        _s.close()
        return _h or "127.0.0.1"
    except Exception:                                                    # noqa: BLE001
        return "127.0.0.1"


def _dl_page_url(page):
    """tools/web/dl/<page> 的浏览器地址 —— 8799 是只读静态服务, 静态页改了立刻生效。"""
    return os.environ.get("ZMAX_DL_BASE") or ("http://%s:8799/dl/%s" % (_lan_host(), page))


def open_render_stream_window(url=None, log_path=None):
    """🎥 打开 8802 渲染帧直播窗口(浏览器新窗口) —— 老倪 2026-11-09:
    「旁路实时可视化节点右键打开 http://10.163.146.76:8802/video，不是打开之前的窗口」。
    返回 (ok, how, url)。为什么不用 webbrowser: snap/chromium 下它常只往已有窗口塞个后台标签,
    看着像"没打开"; 这里直接 `chromium --new-window` 再 `wmctrl -a` 抬到前台, 失败才退 xdg-open。
    """
    import shutil as _sh
    import socket as _sk
    import subprocess as _sp
    if not url:
        _host = "127.0.0.1"
        try:
            _s = _sk.socket(_sk.AF_INET, _sk.SOCK_DGRAM)
            _s.connect(("10.255.255.255", 1))          # 不真发包, 只为取出口网卡地址(10.163.146.76)
            _host = _s.getsockname()[0]
            _s.close()
        except Exception:                                                # noqa: BLE001
            pass
        url = os.environ.get("ZMAX_RENDER_URL") or ("http://%s:8802/video" % _host)   # 默认 fps=12
    how = ""
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        for _c in ("chromium", "chromium-browser", "google-chrome", "chrome", "microsoft-edge"):
            _p = _sh.which(_c)
            if not _p:
                continue
            try:
                _sp.Popen([_p, "--new-window", url], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,
                          start_new_session=True)
                how = "%s --new-window" % _c
                break
            except Exception:                                            # noqa: BLE001
                continue
        if how:                                    # 抬到前台(新窗口可能开在别的虚拟桌面/后面)
            try:
                _wm = _sh.which("wmctrl")
                if _wm:
                    _sp.Popen([_wm, "-a", "video"], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,
                              start_new_session=True)
            except Exception:                                            # noqa: BLE001
                pass
        if not how:
            try:
                import webbrowser as _wb
                if _wb.open(url, new=2):
                    how = "webbrowser"
            except Exception:                                            # noqa: BLE001
                pass
        if not how:
            _p = _sh.which("xdg-open")
            if _p:
                try:
                    _sp.Popen([_p, url], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, start_new_session=True)
                    how = "xdg-open"
                except Exception:                                        # noqa: BLE001
                    pass
    try:                                   # 落一条日志: 点了没开也能查(无图形会话也留证)
        if not log_path:
            log_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__)))), "zmax_data", "logs", "ar3d_video_open.log")
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as _f:
            _f.write("%s\tok=%s\thow=%s\tdisplay=%s\turl=%s\n"
                     % (time.strftime("%Y-%m-%d %H:%M:%S"), bool(how), how or "FAILED",
                        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or "-", url))
    except Exception:                                                    # noqa: BLE001
        pass
    return (bool(how), how or "FAILED", url)


def _src_norm(v):
    """数据源状态归一: 老工程里存的是 '仿真' ⇒ 插拔场景 (与原来那条仿真路一字不动, 不回退)。"""
    v = str(v or "").strip()
    if v in SRC_CYCLE:
        return v
    if v in ("AR", "ar", "AR场景", "ar场景", "增强现实", "augmented"):
        return "AR场景"
    if v in ("仿真", "sim", "metaworld"):
        return "插拔场景"
    return "真机"


def _src_is_real(state):
    """这一态走**真机算路**吗? 真机 = 真机; AR场景 底图也是真相机 ⇒ 同属真机侧(不吃 metaworld 演示数据)。

    单一判据, 别再各处手写 `== "真机"`(漏一处就会让 AR 场景偷偷去跑仿真)。
    """
    return _src_norm(state) in ("真机", "AR场景")


def _src_scene_dir(state):
    """插拔/摆盘 对应的场景目录 (唯一依据 = data/scene/scenes/<ID>, 与 3D视图/场景编辑同一份)。"""
    sid = SRC_SCENE_ID.get(_src_norm(state))
    if not sid:
        return None
    try:
        import dreamview_scene_edit as _dse
        return os.path.join(getattr(_dse, "ROOT", "") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "scene", "scenes", sid)
    except Exception:                                                      # noqa: BLE001
        return None


def _apply_src_scene(state):
    """切数据源时把**全局场景唯一依据**也切过去 (ZMAX_SCENE_DIR + 已开场景窗 + 已导入模块的全局)。

    返回 (ok, 说明串) —— 照实说切到哪、场景几个对象; 切不动就说切不动, 不装。
    """
    st = _src_norm(state)
    if _src_is_real(st):
        return True, "%s: 场景唯一依据不动 (ZMAX_SCENE_DIR=%s)" % (st, os.environ.get("ZMAX_SCENE_DIR") or "默认")
    d = _src_scene_dir(st)
    if not d or not os.path.isdir(d):
        return False, "%s: 场景目录不存在 (%s)" % (st, d)
    os.environ["ZMAX_SCENE_DIR"] = d                 # ← 全局唯一依据: 3D视图/场景编辑/上下料视图都读它
    n = -1
    try:
        with open(os.path.join(d, "objects3d.json"), encoding="utf-8") as _f:
            n = len((json.load(_f) or {}).get("objects") or [])
    except Exception:                                                      # noqa: BLE001
        n = -1
    _win = None
    try:                                             # 已导入过 → 连模块内全局一起更新 (后开的窗口才不会拿到旧场景)
        import sys as _sys
        _m = _sys.modules.get("dreamview_scene_edit")
        if _m is not None:
            _m.SCENE_DIR = d
            _m.OBJECTS3D = os.path.join(d, "objects3d.json")
            _wcls = getattr(_m, "SceneEditWindow", None)
            for _attr in ("_cur", "_window", "instance", "_singleton"):
                _w = getattr(_wcls, _attr, None) if _wcls is not None else None
                if _w is not None and hasattr(_w, "switch_to_dir"):
                    _win = _w
                    break
    except Exception:                                                      # noqa: BLE001
        pass
    ok, why = True, ""
    if _win is not None:
        try:
            ok = bool(_win.switch_to_dir(d, label=st))
        except Exception as _e:                                            # noqa: BLE001
            ok, why = False, " switch_to_dir: %s" % _e
    return ok, "%s: ZMAX_SCENE_DIR → %s (对象 %s)%s%s" % (
        SRC_DESC[st], d, ("?" if n < 0 else n),
        (" · 场景窗已跟随" if _win is not None else " · 场景窗未开, 下次打开即生效"), why)


def _canvas_src_state(module):
    """画布当前输入源状态 → '真机' | '插拔场景' | '摆盘场景' (老工程的 '仿真' 归一成 '插拔场景')

    🎥 2026-09-17 老倪: 「调了仿真模式, 右键打开输入图像还是现场视频」的根因 ——
    打开窗口时 source 预先固定 "real", 没跟画布「🔀 数据源切换」(📦 数据源节点 params.src_state) 走。
    这里统一取画布状态, 供右键菜单/窗口跟随使用; 画布上没有该节点时与画布自身默认一致 (= 👻仿真)。
    """
    try:
        for n in getattr(module, "nodes", None) or []:
            st = (n.get("params") or {}).get("src_state")
            if st is not None:
                return _src_norm(st)                                        # 真机 / 插拔场景 / 摆盘场景
    except Exception:                                                      # noqa: BLE001
        pass
    return "真机" if getattr(module, "_data_source", "") == "bypass_real" else "插拔场景"


class SimCanvas(QGraphicsView):
    flow_changed = pyqtSignal()
    log = pyqtSignal(str)

    def __init__(self, module):
        super().__init__()
        self.module = module
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        # 📚 2026-10-09: 接模块库拖拽 (模块库条目拖进来 → 在鼠标落点建节点)
        self.setAcceptDrops(True)
        self.setRenderHint(QPainter.Antialiasing)
        self.setBackgroundBrush(QColor(THEMES[_CUR_THEME]["canvas"]))
        # 🐛 2026-08-12 老倪: 必须开 mouseTracking — 否则无按键时 QGraphicsView
        # 不分发 hover 事件给节点 → _hover 永远 False → 悬停 ID 不显示
        self.setMouseTracking(True)
        # NoDrag: 让 ItemIsMovable 的节点可自由拖动 (RubberBandDrag 会拦截节点移动)
        self.setDragMode(QGraphicsView.NoDrag)
        # 空格键临时平移 (Simulink 习惯: 按住空格拖动画布)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        # 🐛 2026-08-18 老倪"上边一小部分动" — VcXsrv (HC-Consult 12014000) 处理大
        # XPutImage 请求有 bug (max request 16MB, Qt 单块上传整个窗口 ~5MB, VcXsrv 只画
        # 顶部一点)。FullViewportUpdate 全量重绘 = 大 XPutImage = 必踩 bug!
        # → 恢复默认 MinimalViewportUpdate: 滚动走 XCopyArea 位块移动(服务器端单请求, 正常)
        #   + 只重绘露出小条(小 XPutImage, 正常)。分割条/窗口 resize 仍会全量重绘
        #   (VcXsrv bug 绕不开, 需升级 VcXsrv 或换显示方案)。PyQt5 枚举错位:
        #   NoViewport=3 Minimal=1 Full=0 Bounding=4 Smart=2 (传 1 = C++ Minimal ✓)
        self.setViewportUpdateMode(1)   # C++ QGraphicsView::MinimalViewportUpdate
        self._drag_from = None       # 连线起点 (SimNodeItem)
        self._tmp_line = None        # 临时连线
        self._drag_node = None       # 手动拖动的节点 (只移动它, 绕开scene多选)
        self._drag_offset = QPointF()  # 按下点与节点原点的偏移
        self._drag_start = None      # 拖动起始 (id, x, y) — Ctrl+Z 回退用 (2026-08-07)
        self._panning = False
        self._pan_start = None
        self._hover_items = set()  # 🐛 2026-08-12 老倪: hover 节点集合
        # 🐛 2026-08-12 老倪: 悬停轮询 — VcXsrv 下无按键 mouseMove 事件不达画布
        # (点击才有响应) → QCursor 150ms 轮询; 鼠标不动不重绘 (防狂闪); parent=this 防关闭崩溃
        self._hover_timer = _tq(self)
        self._hover_timer.timeout.connect(self._poll_hover)
        # 🐛 2026-08-18: 150ms → 300ms 降频 — Qt5.15 activateTimers 批处理碰撞
        # (timer 回调改 timer 表 → NULL receiver SIGSEGV), 高频 timer 降频减碰撞
        self._hover_timer.start(300)
        self._last_hover_pos = None
        self._scale = 1.0  # 🐛 2026-08-22 修正: QSS px→pt 已放大字体(随DPI), _scale 再放大40%→双重放大字体过大挤爆节点/方块. 回 1.0 (Ctrl+滚轮可再调)
        self.scale(self._scale, self._scale)  # 应用初始缩放; Ctrl+滚轮仍可再调(0.2~3.0)
        # 🎨 2026-09-29 老倪「没有横向拖动的拖动条」: 画布滚动条加粗+高对比 (见 CANVAS_SCROLLBAR_QSS)
        try:
            self.setStyleSheet(CANVAS_SCROLLBAR_QSS)
        except Exception:
            pass
        # ↩️ Ctrl+Z 撤销 (2026-08-07 老倪: 挪动背景行回不去上一步)
        # WidgetWithChildrenShortcut: 焦点在画布内才触发, 不抢搜索框/输入框的原生撤销
        from PyQt5.QtWidgets import QShortcut
        self._sc_undo = QShortcut(QKeySequence("Ctrl+Z"), self)
        self._sc_undo.setContext(Qt.WidgetWithChildrenShortcut)
        self._sc_undo.activated.connect(self.module.undo)
        # 🗑 2026-10-09 老倪: 工具栏删掉的 4 个能力 → 快捷键保留 (状态空间工程直接键盘调, 不占按钮)
        for _key, _cb, _what in (("Ctrl+L", self.module.locate_current_node, "📍 跳到当前单步节点"),
                                 ("Ctrl+0", self.module.fit_all_nodes, "🏠 全览 (缩到看得见 89 节点)"),
                                 ("Ctrl+Shift+A", self.module.audit_node_impls, "🧾 节点实现审计 (5-10s)"),
                                 ("Ctrl+Alt+P", self.module.open_pipeline_panel, "🎯 数据闭环控制台"),
                                 ("Ctrl+Shift+C", self.module.center_on_core_node, "🧮 居中系统核心 (流形引擎)")):
            _sc = QShortcut(QKeySequence(_key), self)
            _sc.setContext(Qt.WidgetWithChildrenShortcut)
            _sc.setWhatsThis(_what)
            _sc.activated.connect(_cb)
        # ── 🟡🟢🔴 「L5 运行状态」通栏横幅 (2026-09-28 老倪现场实锤) ──────────────
        #   起因: 「选 L5 后点运行没反应」。功能实际在跑 (闭环 pid 真起来了), 但状态只画在
        #   87 节点密集画布里的**节点小字**上 —— 老倪自己看截图都读不出来 ⇒ 小字方案不成立。
        #   做法: 横幅 = **viewport 的子控件** (不是场景项) ⇒ 永远贴在可视区顶部居中,
        #   **任何缩放/平移都不动** (viewport 坐标), 且 grab()/截屏一定带上它。
        #   鼠标穿透 (WA_TransparentForMouseEvents) 不挡画布拖拽/点选; 未运行时 hide() 不占地方。
        self._banner = QLabel(self.viewport())
        self._banner.setAlignment(Qt.AlignCenter)
        self._banner.setWordWrap(False)
        self._banner.setTextInteractionFlags(Qt.NoTextInteraction)
        self._banner.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._banner.setFont(QFont(BANNER_FONT_FAMILY, BANNER_FONT_PT, QFont.Bold))
        self._banner.hide()

    # ───────── 🟡🟢🔴 画布顶部通栏状态横幅 ─────────
    BANNER_STYLE = {
        "running": ("#3a2a00", "#ffd700", "#ffb000"),   # 黄 = 运行中
        "ok":      ("#0a2612", "#3fb950", "#2ea043"),   # 绿 = 完成
        "error":   ("#3a0e0e", "#ff7b72", "#f85149"),   # 红 = 失败
        "note":    ("#14243a", "#79c0ff", "#1f6feb"),   # 蓝 = 提示 (已在运行等)
    }

    def set_banner(self, text, kind="running"):
        """设置顶部通栏横幅。text 为空 → 隐藏 (未运行时不占地方)"""
        try:
            b = getattr(self, "_banner", None)
            if b is None:
                return False
            _t = str(text or "")
            if not _t:
                b.hide()
                return True
            bg, fg, bd = self.BANNER_STYLE.get(kind, self.BANNER_STYLE["running"])
            b.setFont(QFont(BANNER_FONT_FAMILY, BANNER_FONT_PT, QFont.Bold))
            b.setStyleSheet(
                "QLabel{background:%s; color:%s; border:3px solid %s; border-radius:10px;"
                " padding:6px 22px;}" % (bg, fg, bd))
            if b.text() != _t:
                b.setText(_t)
            b.show()
            self.banner_place()
            b.raise_()
            return True
        except Exception:                                                       # noqa: BLE001
            return False

    def banner_place(self):
        """横幅定位 (viewport 坐标, 顶部居中; 缩放/平移/滚动都不影响)"""
        try:
            b = getattr(self, "_banner", None)
            if b is None or not b.isVisible():
                return
            vp = self.viewport()
            vw, vh = max(1, vp.width()), max(1, vp.height())
            fm = b.fontMetrics()
            w = int(fm.horizontalAdvance(b.text()) + 64)
            w = max(360, min(w, vw - 20))
            h = int(fm.height() + 22)
            b.setGeometry(int((vw - w) / 2), 10, w, min(h, max(40, vh - 20)))
        except Exception:                                                       # noqa: BLE001
            pass

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.banner_place()

    def drawBackground(self, painter, rect):
        # 网格点 (Simulink 画布风格) — 颜色走主题 (2026-08-05 修复: 硬编码 #f0f2f5 浅色
        # 每次重绘盖住深色 backgroundBrush → 画布永远白色, palette 设置无效)
        # 🔴 2026-12-04 老倪「控制台卡死」: 原来是双重 for 循环逐点 drawPoint,
        # 画布缩到 0.1 倍时一次重绘要画 8 万多个点(224×156 格以上), 主线程 75% 钉在
        # drawBackground 里 → 整个控制台假死。改为「缓存点位图 + drawTiledPixmap」,
        # 单次重绘开销恒定 (与视口大小/缩放无关)。
        pal = THEMES[_CUR_THEME]
        painter.fillRect(rect, QColor(pal["canvas"]))
        grid = 40
        sc = float(painter.transform().m11()) or 1.0
        step = grid * sc
        if step < 4:
            return  # 缩得太远: 点距 <4 屏幕像素已看不清, 不画 (这一步省掉全部开销)
        while step < 8 and grid < 4000:  # 点距过小 → 合并成稀疏网格, 屏幕间距 ≥8px
            grid *= 2
            step = grid * sc
        cache = getattr(self, "_grid_pm_cache", None)
        if cache is None:
            cache = self._grid_pm_cache = {}
        key = (pal["canvas"], pal["grid"], grid)
        pm = cache.get(key)
        if pm is None:
            dpr = 1.0
            try:
                dpr = float(painter.device().devicePixelRatioF())
            except Exception:                                            # noqa: BLE001
                pass
            pm = QPixmap(int(grid * dpr), int(grid * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(QColor(pal["canvas"]))
            p2 = QPainter(pm)
            p2.setPen(QPen(QColor(pal["grid"]), 1))
            p2.drawPoint(0, 0)  # 每格左上角一个点 → 平铺后就是整片网格
            p2.end()
            if len(cache) > 24:
                cache.clear()
            cache[key] = pm
        ox = -int(rect.left()) % grid
        oy = -int(rect.top()) % grid
        painter.drawTiledPixmap(rect, pm, QPointF(ox, oy))

    # 🎯 2026-10-09 老倪: 单步跟随 —— 画布太大, "单步到底跑到哪个节点了"必须自动跳过去
    def focus_node(self, node_id, min_scale=0.45, max_scale=1.6):
        """把视口平移到指定节点 (必要时调缩放, 保证看得清)。返回 (ok, 说明)。"""
        it = (getattr(self.module, "_items", None) or {}).get(node_id)
        if it is None:
            return False, f"节点项 {node_id} 不在画布上"
        sc = float(self.transform().m11()) or 1.0
        if sc < min_scale or sc > max_scale:
            target = min_scale if sc < min_scale else max_scale
            f = target / sc
            self._scale = max(0.2, min(3.0, self._scale * f))
            self.scale(f, f)
            try:
                self.module.on_zoom(self._scale)
            except Exception:
                pass
        r = it.sceneBoundingRect()
        self.centerOn(r.center())
        try:
            self.viewport().update()      # 滚动后强制重绘 (VcXsrv 搬运区残留、见 scrollContentsBy 注释)
        except Exception:
            pass
        return True, "中心 x=%d y=%d · 缩放 %.2f" % (int(r.center().x()), int(r.center().y()), self._scale)

    def fit_all(self, margin=240):
        """🏠 全览: 缩放到能看见全部节点 (留边距)。返回 (ok, 说明)。"""
        items = (getattr(self.module, "_items", None) or {})
        rect = None
        for it in items.values():
            r = it.sceneBoundingRect()
            rect = r if rect is None else rect.united(r)
        if rect is None:
            return False, "画布上没有节点"
        rect = rect.adjusted(-margin, -margin, margin, margin)
        self.fitInView(rect, Qt.KeepAspectRatio)
        self._scale = max(0.2, min(3.0, float(self.transform().m11())))
        try:
            self.module.on_zoom(self._scale)
        except Exception:
            pass
        try:
            self.viewport().update()
        except Exception:
            pass
        return True, "%d 节点全览 · 缩放 %.2f" % (len(items), self._scale)

    def wheelEvent(self, e):
        # Ctrl+滚轮 = 缩放 (对标 web)
        if e.modifiers() & Qt.ControlModifier:
            factor = 1.1 if e.angleDelta().y() > 0 else 0.9
            self._scale = max(0.2, min(3.0, self._scale * factor))
            self.scale(factor, factor)
            self.module.on_zoom(self._scale)
        else:
            super().wheelEvent(e)

    # 🐛 2026-08-18: 不重写 scrollContentsBy — MinimalViewportUpdate 默认滚动
    # = XCopyArea 位块移动(服务器端, 正常) + 露出小条重绘(小 XPutImage, 正常)。
    # 任何全量 repaint/update 都会触发 VcXsrv 大 XPutImage bug (只画顶部一点)
    # 🐛 2026-08-19 复现: VcXsrv 会话状态变化后 XCopyArea 搬运也坏 —
    #   滚动时上半部(露出重绘)正常、下半部(搬运区)残留不动。
    # → 滚动后分块强制同步重绘 (400px 高一块 = 小 XPutImage, 绕开大图 bug;
    #   repaint 同步绘制不合并 region, 逐块立即生效)
    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        try:
            vp = self.viewport()
            w, h = vp.width(), vp.height()
            if w > 20 and h > 20:
                _step = 400
                for _y in range(0, h, _step):
                    vp.repaint(0, _y, w, min(_step, h - _y))
        except Exception:
            pass

    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self._panning = True
            self._pan_start = e.pos()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if e.button() == Qt.RightButton:
            # 🆕 右键节点 → 查看/编辑节点逻辑.
            # ⚠️ 不用 QGraphicsSceneContextMenuEvent.screenPos() (WSLg 虚拟屏下坐标异常, 菜单弹出屏幕外=没反应)
            # 用 viewport 事件坐标 mapToGlobal, WSLg 可靠.
            item = self.itemAt(e.pos())
            if isinstance(item, SimNodeItem):
                self._show_node_menu(item, e.pos())
                return
            if isinstance(item, SimLinkItem):
                self._show_link_menu(item, e.pos())
                return
            super().mousePressEvent(e)
            return
        if e.button() == Qt.LeftButton:
            item = self.itemAt(e.pos())
            # 点击节点
            if isinstance(item, SimNodeItem):
                p = self.mapToScene(e.pos())
                n = item
                # 🌉 2026-10-18 老倪「用鼠标点击没反映」根因:
                #   SimCanvas.mousePressEvent 对**节点上的左键按下**一律拦截 (端口拖线/档位/拖动),
                #   而且直接 return ⇒ SimNodeItem.mousePressEvent 里那段桥接命中**永远不执行**。
                #   所以桥接开关的命中必须做在**这里**(canvas 层), 且排在"拖动节点"之前。
                if "bridge_vff" in (n.node.get("params") or {}):
                    _rects = _bridge_sw_rects(n.w, n.h)
                    _hit_key = None
                    for _k in BRIDGE_SW_KEYS:
                        if _rects[_k].translated(n.scenePos()).contains(p):
                            _hit_key = _k
                            break
                    print("[plan/sw] 画布点击 节点=%s 命中=%s scene=(%.0f,%.0f)"
                          % (n.node.get("id"), _hit_key, p.x(), p.y()), flush=True)
                    if _hit_key == "vff":
                        self.module.on_toggle_bridge(n.node)
                        return
                    if _hit_key == "station":
                        self.module.on_toggle_station(n.node)
                        return
                # 🎛 AR / 真机 开关 (🤖 机器人执行器节点底部两个) —— 命中必须在 canvas 层, 见上
                if (n.node.get("params") or {}).get("ar_real_sw"):
                    _rects = _ar_real_sw_rects(n.w, n.h)
                    _hit_key = None
                    for _k in AR_REAL_SW_KEYS:
                        if _rects[_k].translated(n.scenePos()).contains(p):
                            _hit_key = _k
                            break
                    print("[ssact/sw] 画布点击 节点=%s 命中=%s scene=(%.0f,%.0f)"
                          % (n.node.get("id"), _hit_key, p.x(), p.y()), flush=True)
                    if _hit_key == "ar":
                        self.module.on_toggle_ar(n.node)
                        return
                    if _hit_key == "real":
                        self.module.on_toggle_real(n.node)
                        return
                rp = n.scenePos()
                out_x = rp.x() + n.w
                mid_y = rp.y() + n.h / 2
                # 输出端口 → 连线模式
                if abs(p.x() - out_x) < 12 and abs(p.y() - mid_y) < 12:
                    self._drag_from = n
                    self._tmp_line = self._scene.addLine(0, 0, 0, 0,
                        QPen(QColor(COLORS.get(n.node["type"], "#58a6ff")), 2, Qt.DashLine))
                    return
                # 🧭 能力档位 radio: 单击圆钮直选 L2/L3/L4/L5 (2026-09-09 老倪: 要有开关可选择;
                #   🧿 2026-09-28 增 L5 — 几何必须与 paint 完全一致: _cw=(w-24)/4, 圆心 x=+12+i*_cw+8)
                if n.node.get("params", {}).get("cap_switch"):
                    rp = n.scenePos()
                    _cw = (n.w - 24) / 4.0
                    for _i, _k in enumerate(("L2", "L3", "L4", "L5")):
                        _cx = rp.x() + 12 + _i * _cw + 8
                        _cy = rp.y() + 37
                        if abs(p.x() - _cx) < 14 and abs(p.y() - _cy) < 14:
                            self.module._toggle_cap(n.node, _k)
                            return
                # 节点主体 → 手动拖动 (只移动它, 绕开 scene 多选联动)
                # 🐛 2026-08-12 老倪: 双击检测 — 本分支 return 拦截 press, item 收不到
                # 双击事件 (SimNodeItem.mouseDoubleClickEvent 永不触发) → 手动检测
                import time as _t
                _now = _t.time()
                if (getattr(self, "_last_dbl", None) and _now - self._last_dbl[0] < 0.4
                        and self._last_dbl[1] is item):
                    self._last_dbl = None
                    self.module.on_node_activated(item.node)
                    return
                self._last_dbl = (_now, item)
                if not (e.modifiers() & Qt.ControlModifier):
                    for it in self._scene.selectedItems():
                        if it is not item:
                            it.setSelected(False)
                    item.setSelected(True)
                self._drag_node = item
                self._drag_offset = p - rp
                self._drag_start = (item.node["id"], rp.x(), rp.y())  # ↩️ 撤销起点
                return
        super().mousePressEvent(e)
        # 点击空白处 (非Ctrl): 清除所有选中
        if e.button() == Qt.LeftButton and not (e.modifiers() & Qt.ControlModifier):
            item = self.itemAt(e.pos())
            if not isinstance(item, (SimNodeItem, SimLinkItem)):
                self._scene.clearSelection()

    def _show_node_menu(self, item, view_pos):
        """右键节点菜单 (viewport 全局坐标, WSLg 可靠; 深色QSS防黑字)
        🐛 2026-08-10 老倪: 菜单跑到另外屏幕 — mapToGlobal 在 WSLg 多屏下屏幕归属错位
        → 用 QCursor.pos() 跟随系统光标真实位置, 菜单必在鼠标处弹出"""
        menu = QMenu()
        # 🐛 2026-08-12 老倪: 深色 QSS 在 VcXsrv 下渲染成黑屏无字 (border-radius 或
        # 背景色合成失败) → 完全去掉 QSS 用系统默认菜单; 菜单项去 emoji (字体缺字形→黑块)
        # 🎯 2026-10-17 老倪「右键打开，删除 查看/编辑节点逻辑 查看数据集 运行 等功能；
        #    保留和修改 打开源代码(直接打开模块源代码)；打开 node(打开中间件的 node, 看输入输出)」
        #   ⇒ 菜单只留两个"看代码"入口 + 参数, 其余"跑一下/看面板"的项全部删掉
        #     (查看/编辑节点逻辑 → 双击节点即可; 运行 → 画布 ⏭ 单步/▶ 运行; 查看数据集 → 打开 node 里的连线)
        a_src = menu.addAction("打开源代码 (模块实现)")
        a_node = menu.addAction("打开 node (中间件 · 输入输出)")
        a_param = menu.addAction("节点参数")
        # 2026-08-05 老倪: 训练节点右键 → 训练配置 (步数/batch/lr)
        a_train = None
        if "训练" in item.node.get("name", ""):
            a_train = menu.addAction("训练配置 (步数/batch/lr)")
        # 📂 打开源代码 / 打开 node 已提到菜单最前面 (2026-10-17)
        # 📊 查看数据集 · 运行节点 · 打开 VSCode 调试 —— 2026-10-17 老倪要求删除
        # 🎥 2026-09-17 老倪: YOLO 目标检测节点右键 → 打开输入图像 (实时原始视频流)
        #   真机链路 = Orin UVC取帧+JPEG压缩(服务端) → ROS2 srv /zmax/live_frame
        #             → 本机 Docker 客户端落盘 → 本窗口轮询显示 (GUI 无需 rclpy)
        a_input = None
        a_seen = None
        if item.node.get("params", {}).get("detection_targets") or "YOLO" in item.node.get("name", ""):
            # 🎥 2026-09-17 老倪: 标签带当前输入源, 一眼看出这菜单会开哪一路 (原来只写"实时原始视频流")
            _cs = _canvas_src_state(self.module)
            a_input = menu.addAction("打开输入图像 (%s)"
                                     % ("🧪 仿真 metaworld" if _cs == "仿真" else "🎥 真机 RealSense"))
            # 🖼 2026-11-10 老倪: 「当前看到的单帧图片」做成右键入口 —— 不是"再推一路视频",
            #   而是 YOLO 节点**这一拍实际喂进网络的那一帧** (引擎每拍落盘 yolo_seen.jpg/json),
            #   窗口只读文件+画框: 不抢相机、不重复推理、看一眼零副作用。
            a_seen = menu.addAction("当前看到的单帧 → 浏览器打开 (YOLO 实际输入那一帧)")
        # 🎥 2026-11-08 老倪: 旁路实时可视化节点 (viz_kind=bypass) 右键 → 视频输入
        #   要看的是「实际送进 YOLO 的那一帧渲染图」: ▶运行中 = 引擎当前步渲染帧 (与 detect_3d 同帧),
        #   引擎 idle = 静态初始帧 + 画面压横幅如实标注 (不假动)
        a_bypin = None
        a_bypvid = None
        if str(item.node.get("params", {}).get("viz_kind") or "") == "bypass":
            # 🎥 2026-11-09 老倪: 「右键打开 http://10.163.146.76:8802/video，不是打开之前的窗口」
            #   直播流走 8802 服务端 MJPEG (/video, 960×720, 与 /frame.png 同一份帧源), 浏览器直接开;
            #   想调帧率就 ?fps=1..15。之前的 Qt 单帧窗口保留成第二项, 不再占主入口。
            a_bypvid = menu.addAction("🎥 视频输入 → 8802 直播 /video (浏览器)")
            a_bypin = menu.addAction("渲染帧单帧 → 浏览器打开 (喂给 YOLO 的那一帧)")
        # 🔍 2026-09-24 老倪: 外观质量检测节点右键 → 打开**质量检测汇总终端**
        #   (金手指检查 / 外观划伤 / 光口端面 / 全帧扫描 · 图像定位+拉伸 · 缺陷框选标定 · 在线增量训练)
        #   与「打开输入图像」同款入口: 帧源跟随画布「🔀 数据源切换」
        a_aoi = None
        a_guide = None
        if ("光学质量检测" in item.node.get("name", "") or "外观质量检测" in item.node.get("name", "")
                or item.node.get("params", {}).get("aoi_quality")):
            a_aoi = menu.addAction("打开质量检测终端 (金手指/外观/标定/在线训练)")
            # 🎯 AOI 3D 位姿引导: 10082 触发检测 → 19 根定位 → 偏差 → 目标位姿(只算不下发)
            a_guide = menu.addAction("🎯 AOI 3D 位姿引导 (金手指居中 → 目标位姿)")
        # 🔀 2026-09-16 老倪: 📦 数据源节点上的「仿真/真机」切换
        a_srcsw = None
        if item.node.get("params", {}).get("src_switch"):
            a_srcsw = menu.addAction("切换数据源: 真机 → 插拔场景 → 摆盘场景 (当前 %s)"
                                     % _src_norm(item.node["params"].get("src_state")))
        # 🚀 「打开 VSCode 调试」2026-10-17 删除: 上面「打开源代码」「打开 node」本身就是进 VSCode
        # 📥 Excel 导出 (2026-08-20 老倪: 🛠技能编排器 / 🎯YOLO 节点)
        a_export = None
        if item.node.get("params", {}).get("skill_composer") or item.node.get("params", {}).get("detection_targets"):
            a_export = menu.addAction("导出 Excel (全部任务)")
        # 🎥 操作视频节点右键: 转正/切换 (2026-08-18 老倪: 视频文字反 → 转正; 内容不对 → 切换)
        a_rot = a_next = a_prev = None
        if item.node.get("params", {}).get("state_space_rollout"):
            a_rot = menu.addAction("转正 180 度 (文字反)")
            a_next = menu.addAction("下一个视频")
            a_prev = menu.addAction("上一个视频")
        # 🧮 标定层节点右键 (2026-09-02 老倪: 打开可编辑标定表格, 交互编辑引力/斥力参数;
        #    2026-09-03: 三域 — 含潜空间几何行 latent_dim/force_ch/prior_A)
        a_calib = None
        if item.node.get("params", {}).get("calib_layer"):
            a_calib = menu.addAction("标定表格 (引力/斥力/潜空间 编辑)")
        # 🧩 验证层 Feature/Test 节点右键 (2026-09-04 老倪: 清单/结果 + 导出 Excel;
        #    2026-09-04 v2: 右键同时可开「功能清单」「需求规格书 RFP」— 同一个对话框
        #    不同初始 Tab, 由 name 判定)
        a_verif = None
        a_rfp = None
        a_auto = None
        a_viz = None
        if item.node.get("params", {}).get("verif_layer"):
            _is_test = "Test" in item.node.get("name", "") or "用例" in item.node.get("name", "")
            a_verif = menu.addAction("Test 用例结果 (含导出)" if _is_test
                                     else "功能清单 (技术树/产品分级/用例/导出)")
            a_rfp = menu.addAction("需求规格书 RFP (客户指标→作业→功能)")
            if _is_test:
                a_auto = menu.addAction("⚡ 一键自动测试 (环境→用例→报告 PDF/Excel)")
        # 🧿 DeepSeek 视觉语言节点右键 (2026-09-19 老倪: 「这个节点右键可以打开视觉语言大模型的输出结果,
        #    设计输出给用户的结果显示 UI, 要实现清晰的理解场景」)
        a_vlm = None
        if item.node.get("params", {}).get("vlm_llm") or item.node.get("params", {}).get("vlm_panel"):
            a_vlm = menu.addAction("视觉语言判读结果 (场景理解/标定引导)")
        # 🔭 可视化层节点右键 (2026-09-05 老倪: 双击依赖时序/位置, 右键是可靠入口)
        if item.node.get("params", {}).get("viz_kind"):
            a_viz = menu.addAction("🔭 打开显示窗口 (波形/直方图/视图)")
        from PyQt5.QtGui import QCursor
        chosen = menu.exec_(QCursor.pos())  # 🐛 2026-08-10: 光标真实位置, 多屏不跑偏
        if chosen == a_src:
            self.module.open_node_source(item.node)          # 直接打开模块真实实现源码
        elif chosen == a_node:
            self.module.open_middleware_node(item.node)      # 打开中间件 node (输入输出/连线/compute)
        elif chosen == a_param:
            self.module.on_node_params(item.node)
        elif a_srcsw is not None and chosen == a_srcsw:
            self.module.on_toggle_src(item.node)
        elif a_train is not None and chosen == a_train:
            self.module.on_train_config(item.node)
        elif a_export is not None and chosen == a_export:
            self.module.on_export_tasks(item.node)
        elif a_rot is not None and chosen == a_rot:
            self.module._mlp_rot180()
        elif a_next is not None and chosen == a_next:
            self.module._mlp_next()
        elif a_prev is not None and chosen == a_prev:
            self.module._mlp_prev()
        elif a_calib is not None and chosen == a_calib:
            self.module.on_open_calib_table(item.node)
        elif a_auto is not None and chosen == a_auto:
            self.module._run_auto_test(item.node)
        elif a_vlm is not None and chosen == a_vlm:
            try:
                from vlm_panel import open_vlm_panel
                open_vlm_panel(self, module=self.module, node=item.node)
            except Exception as _ve:                                       # noqa: BLE001
                try:
                    self.module._log(f"⚠️ 打开视觉判读窗口失败: {type(_ve).__name__}: {_ve}")
                except Exception:                                          # noqa: BLE001
                    pass
        elif a_viz is not None and chosen == a_viz:
            self.module.on_node_activated(item.node)
        elif a_verif is not None and chosen == a_verif:
            self.module._open_verif_dialog(item.node)
        elif a_rfp is not None and chosen == a_rfp:
            self.module._open_verif_dialog(item.node, tab="rfp")
        elif a_input is not None and chosen == a_input:
            # 🎥 2026-09-17 老倪: 打开输入图像 — **输入源跟随画布「🔀 数据源切换」**
            #   (原来预先固定 source="real" → 画布切到仿真, 窗口还是现场视频, 老倪当场抓出)
            #   真机: Orin srv → Docker → 本地文件轮询 ‖ 仿真: metaworld corner2 渲染帧
            try:
                from yolo_input_viewer import open_input_viewer
                _src = "real" if _src_is_real(_canvas_src_state(self.module)) else "sim"
                open_input_viewer(self, module=self.module, source=_src)
            except Exception as _e:                                        # noqa: BLE001
                try:
                    self.module._log(f"⚠️ 打开输入图像失败: {type(_e).__name__}: {_e}")
                except Exception:                                          # noqa: BLE001
                    pass
        elif a_seen is not None and chosen == a_seen:
            # 🖼 2026-11-10 老倪: 「当前看到的单帧图片」→ 浏览器打开, **不要单独窗口**。
            #   引擎每拍落盘 yolo_seen.jpg/json (含 tools/web/dl/ 副本), 8799 只读静态服务
            #   直接供 seen.html (自动刷新 + 横幅标源/拍照时间/帧龄/检出), 与在役进程无关。
            try:
                _ok, _how, _url = open_render_stream_window(url=_dl_page_url("seen.html"))
                self.module._log(("🖼 当前看到的单帧已开: %s  (方式 %s)" % (_url, _how)) if _ok else
                                 ("⚠️ 没能开浏览器; 地址给你, 手动打开: %s" % _url))
            except Exception as _e:                                        # noqa: BLE001
                try:
                    self.module._log(f"⚠️ 打开当前单帧失败: {type(_e).__name__}: {_e}")
                except Exception:                                          # noqa: BLE001
                    pass
        elif a_bypvid is not None and chosen == a_bypvid:
            # 🎥 2026-11-09 老倪: 「右键打开 http://10.163.146.76:8802/video，不是打开之前的窗口」
            #   8802 服务端 MJPEG 直播流, 用浏览器**新窗口**开(webbrowser 在 snap/chromium 里
            #   常常只往已有窗口塞个后台标签, 人看着像"没打开") ⇒ 直接 chromium --new-window + 抬到前台。
            try:
                _ok, _how, _url = open_render_stream_window()
                self.module._log(("📺 8802 直播已开: %s  (方式 %s · 渲染帧 MJPEG, 与 /frame.png 同源)"
                                  % (_url, _how)) if _ok else
                                 ("⚠️ 没能开浏览器; 地址给你, 手动打开: %s" % _url))
            except Exception as _e:                                    # noqa: BLE001
                try:
                    self.module._log(f"⚠️ 打开 8802 直播失败: {type(_e).__name__}: {_e}")
                except Exception:                                      # noqa: BLE001
                    pass
        elif a_bypin is not None and chosen == a_bypin:
            # 🎥 2026-11-08 老倪: 旁路可视化节点「视频输入」= **AR 场景渲染帧**
            #   (8802 ArMujocoEnv 渲染 → _mod3_worker 解码 → yolo_ar_peg)
            #   2026-11-10 老倪: 「渲染单帧也用浏览器打开, 不用单独窗口」⇒ 改开 render.html
            #   (静态页轮询 8802 /frame.png?cam=close, 就是喂 YOLO 的那一路 close 机位),
            #   不再起 Qt 窗口; 8802 没帧时页面横幅如实说"渲染帧已停"。
            try:
                _ok, _how, _url = open_render_stream_window(url=_dl_page_url("render.html"))
                self.module._log(("🖼 渲染帧单帧已开: %s  (方式 %s · 8802 /frame.png cam=close)"
                                  % (_url, _how)) if _ok else
                                 ("⚠️ 没能开浏览器; 地址给你, 手动打开: %s" % _url))
            except Exception as _e:                                        # noqa: BLE001
                try:
                    self.module._log(f"⚠️ 打开渲染帧单帧失败: {type(_e).__name__}: {_e}")
                except Exception:                                          # noqa: BLE001
                    pass
        elif a_guide is not None and chosen == a_guide:
            # 🎯 AOI 3D 位姿引导: 只做「测量 → 目标位姿」, 不下发运动
            try:
                from aoi_pose_guide_dialog import open_pose_guide
                open_pose_guide(self, module=self.module)
            except Exception as _e:                                        # noqa: BLE001
                try:
                    self.module._log(f"⚠️ 打开 AOI 3D 位姿引导失败: {type(_e).__name__}: {_e}")
                except Exception:                                          # noqa: BLE001
                    pass
        elif a_aoi is not None and chosen == a_aoi:
            # 🔍 2026-09-24 老倪: 质量检测汇总终端 (帧源同样跟随画布数据源切换)
            try:
                from aoi_inspect_console import open_aoi_console
                _src = "real" if _src_is_real(_canvas_src_state(self.module)) else "sim"
                open_aoi_console(self, module=self.module, source=_src)
            except Exception as _e:                                        # noqa: BLE001
                try:
                    self.module._log(f"⚠️ 打开质量检测终端失败: {type(_e).__name__}: {_e}")
                except Exception:                                          # noqa: BLE001
                    pass

    def _show_link_menu(self, item, view_pos):
        """右键连线菜单 (2026-08-21 老倪: 连线删除改右键, 左键保留给选择数据接口)
        仿节点右键菜单 — 无深色 QSS (VcXsrv 黑屏坑) + 菜单项去 emoji (字体缺字形黑块)"""
        menu = QMenu()
        a_data = menu.addAction("查看连线数据")
        a_del = menu.addAction("删除连线")
        from PyQt5.QtGui import QCursor
        chosen = menu.exec_(QCursor.pos())  # 光标真实位置, 多屏不跑偏
        if chosen == a_data:
            try:
                self.module._on_link_selected(item)
            except Exception:
                pass
        elif chosen == a_del:
            self.module.delete_link(item.link)

    def on_node_export(self, node):
        """📥 节点右下角导出按钮 (🛠技能编排器 / 🎯YOLO) → 导出 Excel"""
        try:
            self.module.on_export_tasks(node)
        except Exception:
            pass

    def _poll_hover(self):
        """🐛 2026-08-12 老倪: 150ms 轮询鼠标位置 → 悬停显示 ID (VcXsrv 无按键 mouseMove 不达)"""
        try:
            # 🐛 2026-08-18: 滚动条拖动中跳过 hover — 减重绘竞争 + 减 timer 碰撞
            if self.verticalScrollBar().isSliderDown() or self.horizontalScrollBar().isSliderDown():
                return
            from PyQt5.QtGui import QCursor
            gp = QCursor.pos()
            if gp == self._last_hover_pos:
                return  # 鼠标没动 → 不重绘 (防狂闪)
            self._last_hover_pos = gp
            if not self.isVisible() or not self.underMouse():
                self._clear_hover()
                return
            vp = self.mapFromGlobal(gp)
            if not self.viewport().rect().contains(vp):
                self._clear_hover()
                return
            self._update_hover_at(vp)
        except Exception:
            pass

    def _clear_hover(self):
        for it in list(self._hover_items):
            try:
                from PyQt5 import sip
                if sip.isdeleted(it):
                    continue   # 🐛 2026-08-18: 已删 item wrapper → 跳过 (防 C 层崩)
                if it.scene() is not None:
                    it._hover = False
                    it.update()
            except Exception:
                pass
        self._hover_items = set()

    def _update_hover_at(self, vp_pos):
        """根据 viewport 坐标更新 hover 状态 (mouseMove 与轮询共用)"""
        item = self.itemAt(vp_pos)
        node_item = item if isinstance(item, SimNodeItem) and item.node.get("type") != "row_bg" \
            and item.scene() is not None else None
        for it in list(self._hover_items):
            if it is node_item:
                continue
            try:
                from PyQt5 import sip
                if sip.isdeleted(it):
                    continue   # 🐛 2026-08-18: 已删 item wrapper → 跳过
                if it.scene() is None:
                    it._hover = False
                    it.update()
            except Exception:
                pass
        if node_item is not None and not node_item._hover:
            node_item._hover = True
            node_item.update()
        self._hover_items = {node_item} if node_item is not None else set()

    # 📚 2026-10-09 老倪: 「模块库的每个模块节点可以交互式拖进画布」 —— 落点即节点位置
    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(LIB_MIME):
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(LIB_MIME):
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if not e.mimeData().hasFormat(LIB_MIME):
            super().dropEvent(e)
            return
        try:
            d = json.loads(bytes(e.mimeData().data(LIB_MIME)).decode("utf-8"))
            self.module.add_node_from_lib(d, self.mapToScene(e.pos()))
            e.acceptProposedAction()
        except Exception as _ex:                                                  # noqa: BLE001
            try:
                self.module._log(f"❌ 拖入节点失败: {type(_ex).__name__}: {_ex}")
            except Exception:                                                     # noqa: BLE001
                pass

    def mouseMoveEvent(self, e):
        # 🐛 2026-08-12 老倪: hover 状态由鼠标位置直接驱动 (QGraphicsItem hover 事件
        # 在 VcXsrv 下迟钝/不触发 → ID 显示异常; itemAt 实时检测, 反应即时)
        try:
            self._update_hover_at(e.pos())
        except Exception:
            pass
        if self._panning:
            delta = e.pos() - self._pan_start
            self._pan_start = e.pos()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            return
        if self._drag_from and self._tmp_line:
            p = self.mapToScene(e.pos())
            s = self._drag_from.scenePos()
            self._tmp_line.setLine(s.x() + self._drag_from.w, s.y() + self._drag_from.h / 2, p.x(), p.y())
            return
        if self._drag_node:
            # 手动拖动: 只移动按下的节点
            p = self.mapToScene(e.pos())
            self._drag_node.setPos(p - self._drag_offset)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._panning:
            self._panning = False
            self.setCursor(Qt.ArrowCursor)
            return
        if self._drag_from and self._tmp_line:
            self._scene.removeItem(self._tmp_line)
            self._tmp_line = None
            item = self.itemAt(e.pos())
            if isinstance(item, SimNodeItem) and item is not self._drag_from:
                self.module.add_link(self._drag_from, item)
            self._drag_from = None
            return
        if self._drag_node:
            nid, ox, oy = self._drag_start or (None, 0, 0)
            self._drag_node = None
            self._drag_start = None
            # ↩️ 位置变了才入撤销栈 (2026-08-07: 拖动结束回退一步)
            if nid is not None:
                it = self.module._items.get(nid) if self.module else None
                if it is not None and (abs(it.scenePos().x() - ox) > 0.5
                                       or abs(it.scenePos().y() - oy) > 0.5):
                    self.module._push_undo(("move", [(nid, ox, oy)]))
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Delete:
            self.module.delete_selected()
            return
        if e.modifiers() & Qt.ControlModifier and e.key() == Qt.Key_D:
            self.module.duplicate_selected()
            return
        super().keyPressEvent(e)


# ════════════════════════════════════════════════════════════════
# 模块库面板 (左侧, 对标 Simulink Library Browser)
# ════════════════════════════════════════════════════════════════
# 📚 2026-10-09 老倪: 「模块库的每个模块节点, 可以交互式拖进画布, 或者删除, 可以保存为新的工程文件」
#   → 模块库按钮支持拖拽 (QDrag + 自定义 MIME), 画布 SimCanvas 接 drop 落点建节点。
LIB_MIME = "application/x-zmax-lib-item"


class LibButton(QToolButton):
    """📚 模块库条目按钮 — 可拖进画布 (拖 = 落在鼠标处; 单击 = 落在画布中心, 老行为不变)

    拖拽载荷: {type, name, params, group} (JSON, MIME=LIB_MIME)
    """

    def __init__(self, item, ntype, group, panel):
        super().__init__()
        self._item = dict(item)
        self._ntype = item.get("type", ntype)
        self._group = group
        self._panel = panel
        self._press = None
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip((self.toolTip() + "\n🖱 拖到画布 = 落在鼠标处 · 单击 = 落在画布中心").strip())

    def mousePressEvent(self, e):
        self._press = e.pos()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if (e.buttons() & Qt.LeftButton) and self._press is not None:
            if (e.pos() - self._press).manhattanLength() >= 8:
                self._press = None
                self._start_drag()
                return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._press = None
        super().mouseReleaseEvent(e)

    def drag_payload(self):
        """📚 拖拽载荷 (判据用: 不跑 QDrag 循环也能验证按钮这一端的语义)"""
        return {"type": self._ntype, "name": self._item.get("name"),
                "params": self._item.get("params") or {}, "group": self._group}

    def drag_mime(self):
        mime = QMimeData()
        mime.setData(LIB_MIME, QByteArray(json.dumps(self.drag_payload(), ensure_ascii=False).encode("utf-8")))
        mime.setText(self._item.get("name") or "")
        return mime

    def _start_drag(self):
        try:
            payload = self.drag_payload()
            mime = QMimeData()
            mime.setData(LIB_MIME, QByteArray(json.dumps(payload, ensure_ascii=False).encode("utf-8")))
            mime.setText(self._item.get("name") or "")
            drag = QDrag(self)
            drag.setMimeData(mime)
            self.setCursor(Qt.ClosedHandCursor)
            drag.exec_(Qt.CopyAction)
        except Exception as _e:                                                   # noqa: BLE001
            try:
                self._panel.module._log(f"❌ 拖拽失败: {type(_e).__name__}: {_e}")
            except Exception:                                                    # noqa: BLE001
                pass
        finally:
            self.setCursor(Qt.OpenHandCursor)


class LibraryPanel(QFrame):
    # 📚 模块库左侧栏折叠信号 (2026-08-06 老倪: 太占地方, 可缩到左边)
    collapse_requested = pyqtSignal()
    expand_requested = pyqtSignal()
    LIB_W = 560       # 📚 展开宽度 (2026-08-25 老倪: 360→560, 模块名不再被切)
    LIB_W_COLLAPSED = 20

    def __init__(self, module):
        super().__init__()
        self.module = module
        # 🐛 2026-08-25 老倪: "模块库太窄了, 里面的字太挤了" — 实测 360px 下 434 个模块
        #   按钮里 270 个 (62.2%) 文字被切 (模块名+VEH编号 P95=472px);
        #   加宽到 560px → 被切降到 4 个 (0.9%)。展开/折叠共用 LIB_W 常量。
        self.setFixedWidth(self.LIB_W)
        self.setStyleSheet("background:#f6f8fa; border-right:1px solid #d0d7de;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(4)

        # 标题行: 📚 模块库 + 折叠按钮 ◀ (2026-08-06 老倪: 隐藏左侧栏省地方;
        #   v2 2026-08-06: 按钮加大加醒目 + 双击标题也可折叠)
        head = QHBoxLayout()
        self._title_lbl = QLabel("📚 模块库")
        self._title_lbl.setStyleSheet("color:#1f2328; font-size:14pt; font-weight:700; padding:4px;")
        head.addWidget(self._title_lbl)
        head.addStretch()
        # 💾 2026-10-09 老倪: 「模块库的每个模块节点...可以保存为新的工程文件」
        #    在库面板里直接给一个出口 (拖/删/存 三件事都在模块库这一栏里闭环)
        self._btn_save_new = QPushButton("💾 存为新工程")
        self._btn_save_new.setToolTip("把当前画布另存为一个新的工程文件 (JSON, 含节点/连线/位置)\n"
                                      "= 菜单「画布(C) → 💾 另存为 JSON…」(Ctrl+Shift+S)")
        self._btn_save_new.setStyleSheet("""
            QPushButton{background:#e9edf2; color:#1f6feb; border:1px solid #d0d7de;
                        border-radius:4px; font-size:12pt; font-weight:700; padding:4px 8px;}
            QPushButton:hover{border-color:#1f6feb; background:#dbe9ff;}
        """)
        self._btn_save_new.ensurePolished()
        self._btn_save_new.setMinimumWidth(self._btn_save_new.sizeHint().width() + 6)
        self._btn_save_new.clicked.connect(lambda: self.module.export_flow())
        head.addWidget(self._btn_save_new)
        self._btn_collapse = QPushButton("◀")
        self._btn_collapse.setToolTip("收起模块库")
        self._btn_collapse.setToolTip("隐藏模块库左侧栏, 画布占满 (再点左缘 ▶ 展开)")
        # 🎨 用浅底样式 (switch_theme 会正确转深色; 之前 #1f6feb 蓝底白字被
        # switch_theme 把白字替换成深色 → 蓝底深字看不清, 老倪反馈找不到)
        self._btn_collapse.setStyleSheet("""
            QPushButton{background:#e9edf2; color:#1f6feb; border:1px solid #d0d7de;
                        border-radius:4px; font-size:13pt; font-weight:700; padding:4px 8px;}
            QPushButton:hover{border-color:#1f6feb; background:#dbe9ff;}
        """)
        # 2026-08-25 老倪: 原 setFixedWidth(72) 装不下 13pt 的「◀ 收起」(字被切) →
        #   样式生效后按 sizeHint 自适应 (必须在 setStyleSheet 之后算, 否则用的是默认字号)
        self._btn_collapse.ensurePolished()
        self._btn_collapse.setMinimumWidth(self._btn_collapse.sizeHint().width() + 6)
        self._btn_collapse.clicked.connect(self.collapse_requested.emit)
        head.addWidget(self._btn_collapse)
        lay.addLayout(head)
        # 双击「📚 模块库」标题也可折叠 (2026-08-06 v2: 更易发现)
        self._title_lbl.mousePressEvent = self._title_clicked

        # ▶ 展开按钮 (折叠态显示, 2026-08-22 老倪: 去掉独立的 16px 空扩展条, 折叠自收窄)
        self._btn_expand = QPushButton("▶")
        self._btn_expand.setToolTip("展开模块库左侧栏")
        self._btn_expand.setStyleSheet("""
            QPushButton{background:#e9edf2; color:#1f6feb; border:1px solid #d0d7de;
                        border-radius:4px; font-size:13pt; font-weight:700; padding:4px 0;}
            QPushButton:hover{border-color:#1f6feb; background:#dbe9ff;}
        """)
        self._btn_expand.clicked.connect(self.expand_requested.emit)
        self._btn_expand.hide()
        lay.addWidget(self._btn_expand)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.inner = QWidget()
        self.v = QVBoxLayout(self.inner)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(2)

        # 工作流标签页 → 显示全部
        self._current_wf = None
        self._rebuild()

        self.scroll.setWidget(self.inner)
        lay.addWidget(self.scroll)

        self._hint_lbl = QLabel("🖱 拖进画布 (落点即位置) · 单击=加在画布中心\n右键=加入画布/移除 · 输出→输入连线 · 点线删除")
        self._hint_lbl.setWordWrap(True)
        self._hint_lbl.setStyleSheet("color:#57606a; font-size:11pt; padding:4px;")
        lay.addWidget(self._hint_lbl)

    def _lib_button_menu(self, btn, it, gname, special=False):
        """📚 模块库条目右键菜单: 加入画布 / 从模块库移除 (写入 config/library_curation.json, 可还原)"""
        try:
            m = QMenu(self)
            if not special:
                m.addAction("➕ 加入画布 (画布中心)", lambda: self.module.add_node_at_center(
                    it.get("type", "model"), it["name"], dict(it.get("params") or {})))
            m.addAction("🖱 拖到画布 = 落在鼠标处")
            m.addSeparator()
            m.addAction("⛔ 从模块库移除 (写 curation 名单, 可还原)", lambda: self._remove_entry(gname, it))
            m.exec_(btn.mapToGlobal(btn.rect().bottomLeft()))
        except Exception as _e:                                                   # noqa: BLE001
            try:
                self.module._log(f"⚠️ 模块库菜单异常: {type(_e).__name__}: {_e}")
            except Exception:                                                     # noqa: BLE001
                pass

    def _remove_entry(self, gname, it):
        """⛔ 移除库条目 → 重建面板 (画布节点不受影响)"""
        try:
            remove_library_entry(gname, it["name"], "用户从模块库右键移除")
            self.module.refresh_library(force=True)
            self.module._log(f"⛔ 已从模块库移除: {it['name']}  (分组 {gname}) — 名单 config/library_curation.json")
        except Exception as _e:                                                   # noqa: BLE001
            self.module._log(f"❌ 移除失败: {type(_e).__name__}: {_e}")

    def _title_clicked(self, ev):
        """双击标题 → 折叠左侧栏 (2026-08-06 v2: 用户反馈找不到 ◀ 按钮)"""
        import time as _t
        now = _t.time()
        last = getattr(self, "_title_click_ts", 0.0)
        self._title_click_ts = now
        if now - last < 0.4:  # 双击
            self.collapse_requested.emit()

    def _elide_lib_text(self, btn):
        """✂️ 2026-08-25 老倪: 极少数超长模块名 (>506px, 434 条里 4 条) 仍超出 560px 面板
        → 中间省略 (ElideMiddle: 保留开头模块名 + 结尾 VEH.5.xxx 编号), 完整名留在 tooltip。
        必须 ensurePolished() 后取 fontMetrics, 否则拿到的是默认字号不是 QSS 的 13pt。"""
        try:
            usable = self.LIB_W - 16 - 14 - 26   # 面板宽 - 边距 - 滚动条 - QToolButton padding
            btn.ensurePolished()
            fm = btn.fontMetrics()
            full = btn.text()
            if fm.horizontalAdvance(full) > usable:
                btn.setText(fm.elidedText(full, Qt.ElideMiddle, usable))
        except Exception:
            pass

    def set_collapsed(self, collapsed):
        """📚 折叠/展开左侧栏 (2026-08-22 老倪: 去掉独立 16px 空扩展条, 折叠自收窄到 20px)"""
        self._collapsed = collapsed
        if collapsed:
            self._title_lbl.hide()
            self._btn_collapse.hide()
            self.scroll.hide()
            self._hint_lbl.hide()
            self._btn_expand.show()
            self.setFixedWidth(self.LIB_W_COLLAPSED)
        else:
            self._btn_expand.hide()
            self._title_lbl.show()
            self._btn_collapse.show()
            self.scroll.show()
            self._hint_lbl.show()
            self.setFixedWidth(self.LIB_W)

    def _rebuild(self):
        """重建模块库列表 (按工作流过滤)"""
        # 清空
        while self.v.count():
            item = self.v.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._lib_btns = {}  # 模块名 → 按钮 (引导高亮用)
        # 📚 分组折叠状态 (2026-08-06 老倪: System2/SYS1/SYS0 列表栏也要能隐藏 —
        #   点击分组标题 折叠/展开 该组模块按钮, ▾ 展开 / ▸ 收起)
        if not hasattr(self, "_group_collapsed"):
            self._group_collapsed = {}
        for ntype, gname, items in LIBRARY:
            # 工作流过滤: 按节点类型匹配
            wf_of = {t: wf for wf, t in WORKFLOW_TYPES.items()}
            if self._current_wf and wf_of.get(ntype) != self._current_wf:
                continue
            collapsed = self._group_collapsed.get(gname, False)
            marker = "▸ " if collapsed else "▾ "
            lab = QLabel(f"{marker}{gname}")
            lab.setStyleSheet(f"color:{COLORS[ntype]}; font-size:13pt; font-weight:700; padding:6px 2px 2px;")
            lab.setToolTip("点击 折叠/展开 该分组")
            lab.setCursor(Qt.PointingHandCursor)
            # 点击标题 → toggle 该组按钮可见性
            lab.mousePressEvent = lambda ev, gn=gname, lbl=lab: self._toggle_group(gn, lbl)
            self.v.addWidget(lab)
            for it in items:
                # 📚 2026-10-09 老倪: 能建节点的条目 = LibButton (可拖进画布); 载 flow/模板/场景/原子入口保持 QToolButton
                _ps = it.get("params") or {}
                _special = bool(_ps.get("scene_id") or _ps.get("atomic_gate")
                                or it.get("flow") or it.get("template"))
                btn = QToolButton() if _special else LibButton(it, ntype, gname, self)
                _seq = lib_seq_of(it['name'])
                btn.setText(f"⬡  {it['name']}" + (f"  ·  VEH.5.{_seq:03d}" if _seq else ""))
                btn.setToolTip((f"VEH.5.{_seq:03d} — " if _seq else "") + f"{it['name']} (与画布节点 ID 一致)")
                btn.setStyleSheet(f"""
                    QToolButton {{ background:#e9edf2; color:#24292f; border:1px solid #d0d7de;
                    border-radius:5px; padding:7px 12px; font-size:13pt; text-align:left; }}
                    QToolButton:hover {{ border-color:{COLORS[ntype]}; color:#1f2328; }}
                """)
                if it.get("params", {}).get("scene_id"):
                    # 🏭 场景 (2026-08-09 老倪: 点击 → 只打开 3D 链接, 不建子模块)
                    btn.clicked.connect(lambda _, sid=it["params"]["scene_id"]: self.module.open_scene_link(sid))
                elif it.get("params", {}).get("atomic_gate"):
                    # 🧩 原子 (2026-08-09 老倪: 打开原子技能 → 结构条件 → SYS1 → action)
                    btn.clicked.connect(lambda _, nm=it["name"]: self.module.open_atomic_skill_flow(nm))
                elif it.get("flow"):
                    # 🐛 2026-08-09 老倪: 点击加载保存的工作流 JSON (总系统)
                    btn.clicked.connect(lambda _, fl=it["flow"]: self.module.load_flow_file(fl))
                elif it.get("template"):
                    # 完整模型条目: 点击加载模板
                    btn.clicked.connect(lambda _, tpl=it["template"]: self.module.load_reference_app_by_name(tpl))
                else:
                    # 🧮 2026-08-18 老倪: 条目级 type 覆盖组类型 (状态空间混合类型组: model/system/hardware/row_bg)
                    btn.clicked.connect(lambda _, t=it.get("type", ntype), nm=it["name"], ps=it["params"]:
                                        self.module.add_node_at_center(t, nm, ps))
                self._lib_btns[it["name"]] = btn
                btn.setVisible(not collapsed)  # 分组折叠时隐藏组内按钮
                self._elide_lib_text(btn)      # 超长模块名中间省略 (头名字+尾VEH编号都保留)
                # 右键: 加入画布 / 从模块库移除 (老倪: 可以删除)
                btn.setContextMenuPolicy(Qt.CustomContextMenu)
                btn.customContextMenuRequested.connect(
                    lambda _pos, b=btn, i=it, g=gname, sp=_special: self._lib_button_menu(b, i, g, sp))
                self.v.addWidget(btn)
        # 📦 数据集组 (2026-08-07 老倪: 功能块同步显示已有数据集 — 光模块/套环/Orin)
        root = self.module._repo_root() if hasattr(self.module, "_repo_root") else os.path.expanduser("~/zmax/external/lerobot-smolvla-lew")
        _dset_cands = [
            ("metaworld_peg", "光模块插拔 (lerobot)", "metaworld"),
        ]
        _exists = [c for c in _dset_cands if os.path.isdir(_data_dir(root, c[0]))]
        if _exists:
            lab = QLabel(f"▾ 📦 数据集 (已有 {len(_exists)})")
            lab.setStyleSheet("color:#d29922; font-size:13pt; font-weight:700; padding:6px 2px 2px;")
            lab.setToolTip("已有训练数据集 (光模块/套环/Orin) — 点击拖入画布作为数据源")
            self.v.addWidget(lab)
            for d, desc, src in _exists:
                btn = QToolButton()
                btn.setText(f"📦 {d}")
                btn.setStyleSheet("QToolButton { background:#e9edf2; color:#24292f; border:1px solid #d0d7de;"
                                  " border-radius:4px; padding:4px 8px; font-size:13pt; text-align:left; }"
                                  "QToolButton:hover { border-color:#d29922; color:#1f2328; }")
                btn.setToolTip(f"{desc} — 双击画布数据源节点可切换")
                btn.clicked.connect(lambda _, dd=d, ds=desc, ss=src:
                                    self.module.add_node_at_center(
                                        "data", f"📦 {dd} 数据",
                                        {"source": ss, "data_dir": dd, "frames": "?", "active": True,
                                         "desc": f"{ds} · data/{dd} (功能块同步显示)"}))
                self.v.addWidget(btn)
        # 🏭 场景分组 (2026-08-09 老倪: 数据集分组下面 — 三场景 node, 点击打开 ECS 链接 + 建节点链)
        try:
            import json as _j
            _sp = os.path.join(_repo_root_path(), "flows", "scene_skills_3scenarios.json")
            _scenes = _j.load(open(_sp, encoding="utf-8")).get("scenes", [])
        except Exception:
            _scenes = []
        if _scenes:
            lab = QLabel("▾ 🏭 场景 (光模块工厂三大工艺)")
            lab.setStyleSheet("color:#00d4aa; font-size:13pt; font-weight:700; padding:6px 2px 2px;")
            lab.setToolTip("光模块工厂真实场景 — 点击打开 ECS 可视化链接 + 建场景节点链")
            self.v.addWidget(lab)
            _ICON = {"SCN-01": "🔌", "SCN-02": "🤖", "SCN-03": "🔍"}
            for s in _scenes:
                _perf = s.get("performance", {})
                btn = QToolButton()
                btn.setText(f"{_ICON.get(s['id'], '🏭')} {s['id']} {s['name'][:14]} · {_perf.get('operation_success_rate', '')}")
                btn.setStyleSheet("QToolButton { background:#0d1117; color:#e6edf3; border:1px solid #0d3b33;"
                                  " border-radius:4px; padding:4px 8px; font-size:13pt; text-align:left; }"
                                  "QToolButton:hover { border-color:#00d4aa; color:#00d4aa; }")
                btn.setToolTip(f"{s['name']} — 成功率{_perf.get('operation_success_rate','')} · 节拍{_perf.get('cycle_time','')} · 点击打开 ECS 链接 + 建节点链")
                btn.clicked.connect(lambda _, sid=s["id"]: self.module.open_scene_link(sid))
                self.v.addWidget(btn)
        # 🤝 合作闭环 (2026-08-09 老倪: 供应商底座→实验室微调→数据不出实验室 — 加载合作JSON画布)
        try:
            _cp = os.path.join(_repo_root_path(), "flows", "cooperation_closed_loop.json")
            if os.path.exists(_cp):
                lab = QLabel("▾ 🤝 合作闭环 (供应商·数据合规)")
                lab.setStyleSheet("color:#a371f7; font-size:13pt; font-weight:700; padding:6px 2px 2px;")
                lab.setToolTip("供应商提供底座模型 → 实验室微调专有模型 → 数据闭环不出实验室 (点击加载画布)")
                self.v.addWidget(lab)
                btn = QToolButton()
                btn.setText("🤝 合作数据闭环流程")
                btn.setStyleSheet("QToolButton { background:#0d1117; color:#e6edf3; border:1px solid #a371f733;"
                                  " border-radius:4px; padding:4px 8px; font-size:13pt; text-align:left; }"
                                  "QToolButton:hover { border-color:#a371f7; color:#a371f7; }")
                btn.setToolTip("加载合作合规数据闭环画布: 供应商底座→SYS2微调→评估→SYS1/SYS0, 数据不出实验室")
                btn.clicked.connect(lambda _, fl=_cp: self.module.load_flow_file(fl))
                self.v.addWidget(btn)
        except Exception:
            pass
        self.v.addStretch()

    def _toggle_group(self, gname, lab):
        """📚 点击分组标题 → 折叠/展开该组 (2026-08-06 老倪: System2/SYS1/SYS0 列表栏可隐藏)"""
        self._group_collapsed[gname] = not self._group_collapsed.get(gname, False)
        collapsed = self._group_collapsed[gname]
        # 更新标题 marker
        lab.setText(f"{'▸ ' if collapsed else '▾ '}{gname}")
        # 该组的按钮 → 显示/隐藏
        group_items = []
        for ntype, g, items in LIBRARY:
            if g == gname:
                group_items = items
                break
        for it in group_items:
            btn = self._lib_btns.get(it["name"])
            if btn is not None:
                btn.setVisible(not collapsed)

    def set_filter(self, wf_key):
        """按工作流过滤模块库 (None=全部)"""
        self._wf_key = wf_key
        self._current_wf = wf_key
        self._rebuild()


# ════════════════════════════════════════════════════════════════
# Simulink 模式主模块
# ════════════════════════════════════════════════════════════════
class FloatingCanvasDialog(QDialog):
    """⛶ 浮动画布窗口 (2026-08-05 老倪: "节点操作和显示的窗口变成独立浮动窗口, 可最大化, 看得范围更大")
    非模态 show() + 标题栏最大化/拖边缩放; 关闭时自动把画布还原回主界面 split。
    """

    def __init__(self, module, canvas, parent=None):
        super().__init__(parent)
        self._module = module
        self._canvas = canvas
        self.setWindowTitle("⛶ Simulink 画布 · 浮动窗口 (关闭自动还原)")
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint
                            | Qt.WindowMinimizeButtonHint)
        self.setStyleSheet("QDialog{background:#f6f8fa;}")
        self.resize(1280, 820)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(canvas)  # 画布 reparent 到浮动窗口

    def closeEvent(self, ev):
        self._module._restore_canvas()
        super().closeEvent(ev)


# 🎨 风格主题 (2026-08-05 老倪: "增加风格切换功能, UI操作你设计, 放在哪里你根据软件惯例, 在配置setting里改")
# light = 对标 MATLAB Simulink / CANoe 浅色; dark = 原版深色。主窗口配置中心可切换。
THEMES = {
    "light": {
        "node_top": "#ffffff", "node_bot": "#ffffff", "title": "#000000",
        "label": "#333333", "port_edge": "#000000", "inactive": "#9aa4b2",
        # 🎨 九版: 背景灰度统一 #e0e0e0 (CANoe 同款)
        "canvas": "#e0e0e0", "bg": "#e0e0e0", "bg2": "#e0e0e0", "panel": "#ffffff",
        "input": "#ffffff", "border": "#000000", "border2": "#000000",
        "btn": "#ffffff", "text": "#000000", "text2": "#333333", "hover": "#d9d9d9",
        "scope_top": "#ffffff", "scope_bot": "#f6f8fa", "grid": "#d0d7de",
        "grid_major": "#b6bdc7",
    },
    "dark": {
        "node_top": "#1a1f2b", "node_bot": "#111318", "title": "#ddd",
        "label": "#8b949e", "port_edge": "#0a0a0f", "inactive": "#3a3f4b",
        "canvas": "#0a0a0f", "bg": "#0d1117", "bg2": "#0a0e14", "panel": "#161b22",
        "input": "#14181f", "border": "#1e2740", "border2": "#30363d",
        "btn": "#21262d", "text": "#c9d1d9", "text2": "#8b949e", "hover": "#1a2230",
        "scope_top": "#161b22", "scope_bot": "#0d1117", "grid": "#1e2740",
        "grid_major": "#30363d",
    },
}
_CUR_THEME = "dark"  # 当前主题 (🎨 switch_theme 切换; 默认深色 — 老倪 2026-08-05: 还是用暗色调风格)


class _LogBox(QTextEdit):
    """终端日志框 — 标准右键菜单 (复制/全选) + 追加「清除输出」 (2026-08-30 老倪)
    ⚠️ 菜单项不带 emoji (VcXsrv 字体缺字形 → 黑块, 2026-08-12 教训);
    深色 QSS 与界面统一 (当前 Xorg 环境实测正常)"""
    _MENU_QSS = ("QMenu { background:#161b22; color:#e6edf3; border:1px solid #30363d; } "
                 "QMenu::item { color:#e6edf3; padding:6px 22px; } "
                 "QMenu::item:selected { background:#1f6feb; color:#ffffff; }")

    def contextMenuEvent(self, e):
        try:
            menu = self.createStandardContextMenu()
            menu.setStyleSheet(self._MENU_QSS)
            menu.addSeparator()
            act = menu.addAction("清除输出")
            act.triggered.connect(self.clear)
            menu.exec_(e.globalPos())
            menu.deleteLater()
        except Exception:
            super().contextMenuEvent(e)


class _CodeEdit(QPlainTextEdit):
    """可编辑代码/JSON 框 — 标准右键菜单 + 显式深色 QSS (2026-08-30 老倪:
    右键菜单全黑 → 与 _LogBox/_CodeEditor 同款深色菜单)"""
    _MENU_QSS = ("QMenu { background:#161b22; color:#e6edf3; border:1px solid #30363d; } "
                 "QMenu::item { color:#e6edf3; padding:6px 22px; } "
                 "QMenu::item:selected { background:#1f6feb; color:#ffffff; }")

    def contextMenuEvent(self, e):
        try:
            menu = self.createStandardContextMenu()
            menu.setStyleSheet(self._MENU_QSS)
            menu.exec_(e.globalPos())
            menu.deleteLater()
        except Exception:
            super().contextMenuEvent(e)


class _DatasetInfoDialog(QDialog):
    """📊 数据集信息对话框 (2026-08-30 老倪: 右键数据源节点 → 查看数据集)
    直接链接真实数据源头: 路径/属性表/特征/大小 + 打开目录/浏览内容/跳转数据集管理"""

    def __init__(self, name, dp, info, src_label, parent=None):
        super().__init__(parent)
        self._dp = dp
        self._info = info or {}
        self.setWindowTitle(f"📊 数据集 · {name}")
        self.setWindowFlags(Qt.Window | Qt.WindowMaximizeButtonHint
                            | Qt.WindowMinimizeButtonHint | Qt.WindowCloseButtonHint)
        self.setMinimumSize(620, 560)
        self.setStyleSheet("QDialog { background:#0d1117; color:#e6edf3; }")
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)
        # 标题 + 来源标签
        head = QHBoxLayout()
        t = QLabel(f"📊 数据集 · {name}")
        t.setStyleSheet("color:#e6edf3; font-size:16px; font-weight:700;")
        head.addWidget(t)
        tag = QLabel(src_label)
        tag.setStyleSheet("background:#1f6feb; color:#fff; border-radius:8px; padding:2px 10px; font-size:11px;")
        head.addWidget(tag)
        head.addStretch(1)
        root.addLayout(head)
        # 路径行 (真实数据源头)
        path_row = QHBoxLayout()
        pth = QLabel("📂 路径:")
        pth.setStyleSheet("color:#8b949e; font-size:12px;")
        path_row.addWidget(pth)
        self.lbl_path = QLabel(dp)
        self.lbl_path.setStyleSheet("color:#58a6ff; font-size:12px; font-family:DejaVu Sans Mono;")
        self.lbl_path.setWordWrap(True)
        self.lbl_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        path_row.addWidget(self.lbl_path, 1)
        btn_copy = QPushButton("📋 复制")
        btn_copy.setStyleSheet("QPushButton { background:#21262d; color:#e6edf3; border:1px solid #30363d;"
                               " border-radius:4px; padding:3px 12px; font-size:11px; }"
                               "QPushButton:hover { border-color:#58a6ff; }")
        btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(dp))
        path_row.addWidget(btn_copy)
        root.addLayout(path_row)
        # 属性网格 (特征合并 "特征 xxx" 前缀 key)
        feat_parts = [f"{k[3:]}: {v}" for k, v in info.items() if k.startswith("特征 ")]
        feat_str = "; ".join(feat_parts) if feat_parts else info.get("特征", "—")
        grid = QGridLayout()
        grid.setSpacing(8)
        rows = [("总帧数", "总帧数", "帧"), ("episodes", "episodes", "集"),
                ("fps", "fps", ""), (feat_str, "特征", ""),
                ("视频文件", "视频文件", "个"), ("npz 文件", "npz 文件", "个"),
                ("大小", "大小", "MB"), ("修改时间", "修改时间", "")]
        for i, (v, label, unit) in enumerate(rows):
            if i == 3:
                val = v
            else:
                val = info.get(v, "—")
                if v == "大小" and isinstance(val, (int, float)):
                    val = f"{val:.0f} MB"
            r, c = divmod(i, 2)
            l1 = QLabel(f"{label}:")
            l1.setStyleSheet("color:#8b949e; font-size:12px;")
            l2 = QLabel(str(val))
            l2.setStyleSheet("color:#e6edf3; font-size:12px; font-weight:600;")
            l2.setWordWrap(True)
            if label == "特征":
                l2.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(l1, r, c * 2)
            grid.addWidget(l2, r, c * 2 + 1)
        root.addLayout(grid)
        # 说明区
        note = QLabel("💡 该路径就是训练/推理的真实数据源头 — 状态空间数据集从这里逐帧读取,\n"
                      "计算归一化 mean/std 后经 DataLoader 按 batch 送进模型。")
        note.setStyleSheet("color:#57606a; font-size:11px;")
        note.setWordWrap(True)
        root.addWidget(note)
        # 按钮
        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.btn_open = QPushButton("📂 打开数据目录")
        self.btn_view = QPushButton("🎬 浏览内容")
        self.btn_goto = QPushButton("🚀 跳转数据集管理")
        self.btn_refresh = QPushButton("🔄 刷新")
        for b in (self.btn_open, self.btn_view, self.btn_goto, self.btn_refresh):
            b.setStyleSheet("QPushButton { background:#21262d; color:#e6edf3; border:1px solid #30363d;"
                            " border-radius:4px; padding:6px 14px; font-size:12px; }"
                            "QPushButton:hover { border-color:#58a6ff; }")
            btns.addWidget(b)
        btns.addStretch(1)
        root.addLayout(btns)
        self.btn_open.clicked.connect(self._open_dir)
        self.btn_view.clicked.connect(self._browse)
        self.btn_goto.clicked.connect(self._goto_manager)
        self.btn_refresh.clicked.connect(self._refresh)

    def _open_dir(self):
        """打开数据目录 (环境自适应: WSL explorer / 容器 xdg-open)"""
        import subprocess as _sp, shutil as _sh
        try:
            if _sh.which("explorer.exe") and os.path.isdir("/mnt/c"):
                _sp.Popen(["explorer.exe", self._dp.replace("/", "\\")],
                          stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
            else:
                _sp.Popen(["xdg-open", self._dp], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
        except Exception as ex:
            self._log_msg(f"⚠️ 打开目录失败: {ex}")

    def _browse(self):
        """🎬 DatasetViewer 浏览数据集内容 (episodes/帧/图片/state)"""
        try:
            from dataset_viewer import DatasetViewer
            dlg = DatasetViewer("local", "", self, local_root=self._dp)
            dlg.show()
        except Exception as ex:
            self._log_msg(f"⚠️ 浏览失败: {ex}")

    def _goto_manager(self):
        """🚀 跳转主窗口「数据集管理」模块页 (module_clicked 信号链)"""
        try:
            mw = self.window()
            home = getattr(mw, "home", None)
            if home is not None and hasattr(home, "module_clicked"):
                home.module_clicked.emit("dataset")
            else:
                self._log_msg("⚠️ 未找到数据集管理页入口 (主窗口未就绪)")
        except Exception as ex:
            self._log_msg(f"⚠️ 跳转失败: {ex}")

    def _refresh(self):
        """🔄 重新探测数据集属性"""
        try:
            if hasattr(self.parent(), "_probe_dataset"):
                self._info = self.parent()._probe_dataset(self._dp)
                self.lbl_path.setText(self._dp)
                self._log_msg("🔄 已刷新")
        except Exception:
            pass

    def _log_msg(self, msg):
        try:
            mw = self.window()
            if mw is not None and hasattr(mw, "_log"):
                mw._log(msg)
        except Exception:
            pass


def _dump_ss_traj_true_source(tr, max_rows: int = 400) -> str | None:
    """💾 状态空间工程运行轨迹 → **落盘唯一依据** (老倪 2026-10-14)

    「常驻循环在周期性调，由状态空间工程调用，流形引擎是全系统的核心，怎么只是调用一次呢？改」

    改前的事実: 轨迹只在控制台进程内存里 (`self._ss_tr`) ⇒ 任何**常驻**服务/线程都拿不到状态
    ⇒ 流形引擎这条核心回路"只有在人手点 ▶ 运行的那一刻存在一次"。
    落盘后: 工程一跑, tools/ss_engine_loop.py (常驻周期循环) 立刻按周期吃真轨迹调 eng.step()。

    路径: data/database/zmax/sources/canvas/ss_traj_last.json   (单文件覆盖 + 原子写 + 回读校验)
    只写真有的量 (obs 末 N 行 / u_exec_vec / t / 标识), 取不到就如实写 null —— 不补造。
    """
    try:
        import json as _j2
        import os as _o2
        import time as _t2
        o = getattr(tr, "get", lambda *_: None)
        obs = o("obs")
        if obs is None:
            return None
        rows = [[round(float(x), 6) for x in row] for row in list(obs)[-int(max_rows):]]
        if not rows:
            return None
        u = o("u_exec_vec")
        uu = [[round(float(x), 6) for x in row] for row in list(u)[-int(max_rows):]] if u else None
        tt = o("t")
        meta = {}
        try:
            _b = _j2.load(open(_o2.path.join(_o2.path.dirname(_o2.path.dirname(
                _o2.path.dirname(_o2.path.abspath(__file__)))), "config", "ss_task_binding.json"),
                encoding="utf-8"))
            meta["task_id"] = str(_b.get("active_task") or "")
            meta["scene"] = str(_b.get("scene") or "")
        except Exception:                                    # noqa: BLE001
            meta = {}
        out = {"saved_at": _t2.strftime("%F %T"), "src": "状态空间工程 ▶ 运行 · 控制台 _ss_tr 落盘",
               "n": len(rows), "obs_dim": len(rows[0]), "task_id": meta.get("task_id") or "",
               "scene": meta.get("scene") or "", "obs": rows,
               "u_exec_vec": uu, "t": (list(tt)[-int(max_rows):] if tt is not None else None)}
        d = _o2.path.join(_o2.path.dirname(_o2.path.dirname(_o2.path.dirname(
            _o2.path.abspath(__file__)))), "data", "database", "zmax", "sources", "canvas")
        _o2.makedirs(d, exist_ok=True)
        p = _o2.path.join(d, "ss_traj_last.json")
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            _j2.dump(out, fh, ensure_ascii=False)
        _o2.replace(tmp, p)
        back = _j2.load(open(p, encoding="utf-8"))           # 回读校验: 行数一致才算落盘成功
        return p if len(back.get("obs") or []) == len(rows) else None
    except Exception:                                        # noqa: BLE001
        return None


def _vscode_launch_cfg(root: str) -> dict:
    """🧩 `.vscode/launch.json` 的**唯一模板** (右键「打开 VSCode」用它重写该文件)。

    ⚠️ 教训 (2026-10-14 实测): 只手改 `.vscode/launch.json` 会被本模板覆盖掉 —— 早先加的
      🌀 流形引擎 ×4 / 🧮 配置导入 ×2 就是这样消失的 (18:44 被重写)。**要加调试配置, 只改这里。**
    """
    import os as _os
    _py = lambda: _os.path.join(root, "gui-venv311", "bin", "python")          # noqa: E731
    return {
        "version": "0.2.0",
        "configurations": [
            # 🚀 默认 F5 = **整个 GUI** (老倪 2026-10-31: 「调试的配置, 不要 loop, 要启动整个 GUI」)
            #   原来这条是 🧪 ss_canvas_loop (画布常驻循环)。他要在调试器里看到的是**界面本体**:
            #   主窗口/配置中心/状态空间工程/信号分析这些页面的代码, 而不是一个后台 10Hz 循环。
            #   启动口径照 tools/gui/launch_studio.sh 抄 (不许凭记忆重建 argv):
            #     cwd=tools/gui · program=studio.py · DISPLAY=:0 · QT_QPA_PLATFORM=xcb
            #   550B 单线程: ZMAX_SINGLE_THREAD=1 (studio.py 早期本来也会自己灌同一份, 这里写明便于肉眼核对;
            #     要跑基准/批量推理改 ZMAX_MULTI_THREAD=1)。
            #   ⚠️ 不设 ZMAX_DEBUG_MODE: 它会让 GUI 建完窗口再自动跑一遍状态空间引擎 (页面建完 25~36s),
            #     调试界面本身时不需要; 真要看引擎就单独跑 node_debug/单拍入口。
            #   frozen_modules=off: Python 3.11+ 不给它, debugpy 会对 frozen modules 漏断点。
            #   HF_HUB_OFFLINE/TRANSFORMERS_OFFLINE: 本机 HF 常不通, 在线加载会卡在 list_repo_tree (SYN-SENT)
            #     ⇒ 调试会话在启动阶段就僵住, 表现为"断点根本不进"。
            {"name": "🖥 前端 GUI · 控制台可视化 (studio.py)", "type": "python", "request": "launch",
             "program": _os.path.join(root, "tools", "gui", "studio.py"), "python": _py(),
             "pythonArgs": ["-X", "frozen_modules=off"],
             "cwd": _os.path.join(root, "tools", "gui"), "console": "integratedTerminal",
             "justMyCode": False,
             "env": {"DISPLAY": ":0", "QT_QPA_PLATFORM": "xcb",
                     "ZMAX_SINGLE_THREAD": "1",
                     "PYTHONUNBUFFERED": "1", "PYDEVD_DISABLE_FILE_VALIDATION": "1",
                     "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}},
            # 🧠 工程正式入口 (老倪 2026-11-14: 「start.py … 是真正的工程正式入口, 切记」)
            #    这条是**生产链**: 入口 start.py → DispatchFSM 13 状态 → 10Hz 引擎逐节点 → 215 点真机全流程。
            #    前端授权(8793「授权真动」→ 30 分钟 / 调试无限)后 F5 即自动从第 1 点走到第 215 点;
            #    断点可打在任意节点/任意技能上 (justMyCode=false)。
            {"name": "🧠 后端工程 · 调度状态机 (start.py)",
             "type": "python", "request": "launch",
             "program": _os.path.join(root, "src", "lerobot", "engineering", "start.py"),
             "python": _py(), "pythonArgs": ["-X", "frozen_modules=off"],
             "cwd": root, "console": "integratedTerminal",
             "justMyCode": False, "stopOnEntry": False,
             "env": {"PYTHONPATH": _os.path.join(root, "src") + ":" + _os.path.join(root, "tools"),
                     "PYTHONUNBUFFERED": "1", "PYDEVD_DISABLE_FILE_VALIDATION": "1",
                     "ZMAX_FSM": "1", "ZMAX_ORCH": "1",
                     # ⚡ 2026-11-14: CHUNK=1 ⇒ 断点停在任意节点时, 臂最多再多走 1 点;
                     #    SPEED=40 是老倪要的快档。调试档的重节点跳过/离线护栏在 start.py
                     #    的 _debug_defaults/_offline_guard 里自带, 这里不必重复列(但列了也无害)。
                     "ZMAX_AUTO_TRAJ": "1", "ZMAX_TRAJ_CHUNK": "1", "ZMAX_TRAJ_SPEED": "40",
                     "ZMAX_DISPATCH_INPROC": "0",
                     "ZMAX_SINGLE_THREAD": "1", "ZMAX_LLM_OFF": "1", "ZMAX_AOI_OFF": "1",
                     "ZMAX_FULL_EVERY": "999999", "SS_VLM_TIMEOUT": "8",
                     "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}},
        ],
    }



# ════════ 🎥 2026-10-25 中央相机 (Intel USB) 与「谁负责起推流」 ════════
def _cam_central_args():
    """GUI 自动起推流时**必须**带上的中央相机三件套。

    为什么: --local2-url/label/fps 只写在 systemd 单元里, GUI 自己 spawn 的实例没有这三项
    ⇒ 页面第三格「🎥 中央相机」永远空白 (老倪 2026-10-25:「中央相机怎么没有图像了?」)。
    """
    return ["--local2-url", os.environ.get("ZMAX_CENTRAL_CAM_URL", "http://127.0.0.1:8812/snap.jpg"),
            "--local2-label", "🎥 中央相机", "--local2-fps", "10"]


def _spawn_cam_stream(cmd, cwd):
    """起推流: **有 systemd 单元就以单元为准**, 单元拉不起来才按 cmd 自己 spawn。

    为什么: GUI 直接 Popen 会先抢到 :8791/:8793, 之后单元每次启动都
    `OSError: [Errno 98] Address already in use` ⇒ 实测空转 760 次, 而真正服务的那个
    实例是 GUI 起的旧参数版 (无中央相机、arm 直连 8792) —— 页面看着"服务在跑", 实际少两路。
    返回 "unit" | "spawn" | "" (失败)。
    """
    try:
        r = subprocess.run(["systemctl", "start", "zmax-cam-live-stream"],
                           capture_output=True, text=True, timeout=20)
        if r.returncode == 0:
            return "unit"
    except Exception:                                                       # noqa: BLE001
        pass
    try:
        logf = open("/tmp/zmax_scene_overlay.log", "ab")
        subprocess.Popen(cmd, cwd=cwd, stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)
        return "spawn"
    except Exception:                                                       # noqa: BLE001
        return ""


class SimulinkModule(QWidget):
    # 信号 (类级声明, worker 线程 → 主线程)
    log_signal = pyqtSignal(str)
    progress_signal = pyqtSignal(int)   # 🆕 训练进度% (worker线程→主线程, 更新 Model Engine 进度条)
    _mlp_frames_ready = pyqtSignal(str)   # 🎥 2026-08-18: 后台抽帧完成 → 主线程刷新
    _ov_live_start_sig = pyqtSignal(bool)  # 🐛 2026-09-27: 后台线程请求开画布实时帧 → 排队回主线程
    flow_synced = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("simulink")  # 🌐 2026-08-09 老倪: Simulink 页识别 (VEH-5 功能卡编号 — VEH.5.xx)
        self.nodes = []    # [{id,type,name,x,y,w,params,inputs,outputs,actions}]

        # 🔢 2026-12-04 老倪「单步运行, 从节点1到节点86, 你来自动运行, 我看着」
        #   ZMAX_AUTOSTEP_MS=1500 → 画布载入后每隔 1.5s 自动点一次「⏭ 单步」, 走完自动停
        if _os_mod.environ.get("ZMAX_AUTOSTEP_MS"):
            try:
                _as = QTimer(self)
                _as.setInterval(2000)

                def _as_wait():
                    if len([n for n in self.nodes if n.get("type") != "row_bg"]) >= 10:
                        _as.stop()
                        self._autostep_start()
                _as.timeout.connect(_as_wait)
                _as.start()
            except Exception:
                pass
        self.links = []    # [{id,f,t,f_port,t_port}]
        self._items = {}   # node_id -> SimNodeItem
        self._link_items = []
        self._sim_running = False
        self._sim_t = 0.0
        self._sim_dt = 0.01
        # 🐛 2026-08-12 老倪: 单步执行状态 (仿 Simulink — 每次一步一节点, 高亮+终端输出)
        self._step_order = None
        self._step_idx = 0
        self._sim_signals = {}  # 单步数据流: node_id → 输出 (上游传给下游)
        self._sim_t_end = 10.0
        self._timer = _tq(self)
        self._timer.timeout.connect(self._tick)
        # 教程状态
        self._tutorial_active = False
        self._tutorial_step = -1
        self._tutorial_hl = None      # 当前高亮 widget
        self._tutorial_orig_ss = {}   # 原样式表备份
        self._tutorial_timer = _tq(self)
        self._tutorial_timer.timeout.connect(self._tutorial_pulse)
        self._tutorial_pulse_on = False
        # CI/CD 后台线程信号 (worker 线程 → 主线程日志)
        self.log_signal.connect(self._log)
        self._worker = None
        # 🧩 2026-09-27 老倪: 画布节点实时帧 (「场景叠加」按钮的结果必须落在画布上)
        #   后台线程拉 8791 单帧快照 → 主线程 QTimer 转 QPixmap → 节点 video_pixmap → update()
        self.OV_LIVE_PORT = 8791
        self._ov_live = {"on": False}     # 运行状态 (含最新帧字节/真值带信息)
        self._ov_live_stop = None
        self._ov_live_thread = None
        self._ov_live_timer = None
        self._ov_live_pending = None      # 后台线程请求开帧时的参数 (见 _ov_live_start_sig)
        self._ov_live_start_sig.connect(self._ov_live_start_slot)
        # CI/CD 环节状态: 0未开始 1运行中 2成功 3失败
        self._cicd_state = {"validate": 0, "train": 0, "integrate": 0, "deploy": 0}
        # 🐛 2026-08-26: Mac 黑屏诊断打点 (写文件, 定位构造崩溃段)
        # 🐛 2026-08-28: Windows exe 无 /tmp → tempfile.gettempdir() (同 studio.py 根因)
        try:
            with open(os.path.join(tempfile.gettempdir(), "zmax_simulink_init.log"), "a") as _f:
                _f.write(f"{time.time():.1f} SimulinkModule init: pre-_build\n")
        except Exception:
            pass
        self._build()
        try:
            with open(os.path.join(tempfile.gettempdir(), "zmax_simulink_init.log"), "a") as _f:
                _f.write(f"{time.time():.1f} SimulinkModule init: post-_build\n")
        except Exception:
            pass
        self._seed_default_flow()
        self._model_engine = None  # 🌐 Model Engine 中枢 (2026-08-08: 训练走 GPU 引擎选择)

    def _veh5_apply(self):
        """🌐 VEH.5 (Simulink 页) 控件编号 (2026-08-09 老倪: 所有可见控件 VEH.5.xx 悬浮显示)
        独立窗口 — 不走 studio 全局循环, 自身遍历编号"""
        try:
            from PyQt5.QtWidgets import QLabel, QScrollArea, QScrollBar, QFrame
            ws = []
            _lib_btn_ids = set()
            try:
                _lib = getattr(self, "library", None)
                if _lib is not None:
                    _lib_btn_ids = set(id(b) for b in getattr(_lib, "_lib_btns", {}).values())
            except Exception:
                pass
            for w in self.findChildren(QWidget):
                if w is self:
                    continue
                if id(w) in _lib_btn_ids:
                    continue  # 🐛 2026-08-09: 模块库按钮跳过 (用 lib_seq 编号, 与画布一致)
                if isinstance(w, (QScrollArea, QScrollBar)):
                    continue
                from PyQt5.QtWidgets import QGraphicsView
                if isinstance(w, QGraphicsView) or isinstance(w, QGraphicsView.viewport().__class__):
                    continue  # 🐛 画布/场景不编号 (节点 ID 由 paint 常显)
                if isinstance(w, QFrame) and (w.layout() is not None or w.children()):
                    continue  # 容器卡片
                if isinstance(w, QLabel):
                    txt = (w.text() or "").strip()
                    if not txt:
                        continue
                    if txt.startswith("VEH."):
                        continue
                ws.append(w)
            def _ay(w):
                try:
                    return w.mapTo(self, w.rect().topLeft()).y()
                except Exception:
                    return 0
            def _ax(w):
                try:
                    return w.mapTo(self, w.rect().topLeft()).x()
                except Exception:
                    return 0
            ws.sort(key=lambda w: (_ay(w), _ax(w)))
            self._veh5_ids = {}
            for i, w in enumerate(ws, 1):
                h_id = f"VEH.5.{i:02d}"
                w.setToolTip(f"{h_id} — {w.__class__.__name__}")
                self._veh5_ids[id(w)] = h_id
        except Exception:
            pass

    def showEvent(self, ev):
        """🌐 窗口显示时编号 (VEH.5)"""
        super().showEvent(ev)
        try:
            if not getattr(self, "_veh5_done", False):
                self._veh5_apply()
                self._veh5_done = True
        except Exception:
            pass
        # 🧮 2026-10-10 保障: 显示时若还没居中过核心 → 居中一次 (工程可能在工具栏建成前就加载了)。
        #   ⚠️ 只在**视口已真正布局**(宽>200)时才算数: 早显示 (隐藏栈/未布局, 视口 0~几十 px) 时
        #   centerOn 会算到错的位置 ⇒ 不置标志, 等真正可见那一次再居中 (切到画布页也能补上)。
        try:
            _cc = getattr(self, "chk_core_center", None)
            _vw = self.canvas.viewport().width() if hasattr(self, "canvas") else 0
            if (_cc is None or _cc.isChecked()) and _vw > 200 \
                    and not getattr(self, "_core_centered_once", False):
                self._core_centered_once = True
                self._log(f"🧮 画布可见 (视口 {_vw}px) → 居中系统核心")
                QTimer.singleShot(120, lambda: self.center_on_core_node(quiet=True))
        except Exception:
            pass

    def set_model_engine(self, engine):
        """🌐 绑定 Model Engine (studio 传入 — 训练节点双击 → 引擎选择/启动训练)"""
        self._model_engine = engine

    # ── 右栏 (主参数 M 页) 宽度: 落盘 / 恢复 / 双击切换 ──────────────────────────
    def _split_state_path(self):
        return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "zmax_data", "ui_layout.json")

    def _save_main_split(self):
        try:
            sp = getattr(self, "_main_splitter", None)
            if sp is None:
                return
            _p = self._split_state_path()
            os.makedirs(os.path.dirname(_p), exist_ok=True)
            _d = {}
            try:
                if os.path.isfile(_p):
                    _d = json.load(open(_p, encoding="utf-8")) or {}
            except Exception:                                                    # noqa: BLE001
                _d = {}
            _d["main_split"] = [int(x) for x in sp.sizes()]
            _tmp = _p + ".tmp"
            open(_tmp, "w", encoding="utf-8").write(json.dumps(_d, ensure_ascii=False))
            os.replace(_tmp, _p)
        except Exception:                                                        # noqa: BLE001
            pass

    def _restore_main_split(self):
        """恢复上次拖到的两栏宽度 (窗口宽度变了就按比例缩放, 且右栏不小于 1080)。"""
        sp = getattr(self, "_main_splitter", None)
        if sp is None or sp.count() < 2:
            return
        try:
            _d = json.load(open(self._split_state_path(), encoding="utf-8")) if \
                os.path.isfile(self._split_state_path()) else {}
        except Exception:                                                        # noqa: BLE001
            _d = {}
        _sz = _d.get("main_split")
        _tot = max(1, sp.width())
        if isinstance(_sz, list) and len(_sz) == 2 and sum(_sz) > 0:
            _k = _tot / float(sum(_sz))
            _right = max(1080, min(int(_sz[1] * _k), _tot - 320))
            sp.setSizes([max(320, _tot - _right), _right])
        else:
            # 没有历史档时的默认宽度: 1250 (老倪 2026-10-19「现在的窗口太小」); 仍受 1080 下限与窗口宽度约束
            _right = min(max(1250, int(_tot * 0.45)), max(1080, _tot - 320))
            sp.setSizes([max(320, _tot - _right), _right])

    def _hook_split_dblclick(self, split):
        """双击分隔手柄: 主参数栏在「上次的宽 / 宽屏 (占 62%)」之间切换。"""
        try:
            _h = split.handle(1)
            if _h is None:
                return
            _h.setToolTip("拖我 = 调主参数窗口大小 · 双击 = 宽屏/常规")
            _h.setCursor(Qt.SplitHCursor)

            class _F(QObject):
                def __init__(self_, owner, sp, handle):
                    super().__init__(handle)
                    self_.owner, self_.sp = owner, sp
                    self_.prev = None

                def eventFilter(self_, obj, ev):
                    try:
                        if ev.type() == QEvent.MouseButtonDblClick:
                            _t = max(1, self_.sp.width())
                            _cur = self_.sp.sizes()
                            if self_.prev is None:
                                _wide = max(1080, int(_t * 0.62))
                                self_.prev = list(_cur)
                                self_.sp.setSizes([max(320, _t - min(_wide, _t - 320)),
                                                   min(_wide, _t - 320)])
                            else:
                                self_.sp.setSizes(self_.prev)
                                self_.prev = None
                            self_.owner._save_main_split()
                            return True
                    except Exception:                                            # noqa: BLE001
                        pass
                    return False

            self._split_filter = _F(self, split, _h)
            _h.installEventFilter(self._split_filter)
        except Exception:                                                        # noqa: BLE001
            pass

    def closeEvent(self, ev):
        """🛡 关闭时清理所有 QThread + 定时器 (2026-08-05 崩溃修复#3:
        SimulinkModule 主类原本无 closeEvent → _worker(CICDWorker QThread)/_acq_worker/
        _rec_timer 在窗口关闭时未清理 → QThread: Destroyed while thread is still running
        exit 134 SIGABRT (用户在录屏/训练/评估中关闭窗口必崩)"""
        for attr in ("_timer", "_remote_timer", "_acq_timer", "_rec_timer", "_tutorial_timer", "_rec_blink", "_flow_clock"):
            t = getattr(self, attr, None)
            if t is not None:
                try:
                    t.stop()
                except Exception:
                    pass
        for attr in ("_worker", "_acq_worker"):
            w = getattr(self, attr, None)
            if w is not None and hasattr(w, "isRunning") and w.isRunning():
                try:
                    # 2026-08-05 崩溃修复#5: 训练中关闭窗口 → CICDWorker(阻塞训练 subprocess)
                    # wait(3000) 不够 → 先终止训练子进程让 worker 快速结束再 wait
                    # 2026-08-12: 训练走 sudo docker run → 统一 sudo pkill + docker kill
                    self._kill_train_processes()
                    # 2026-08-05 崩溃修复#9: wait 超时若置 None → worker 被 GC 时线程还在跑
                    # → QThread destroyed SIGABRT; 改 pkill -9 强杀 + wait 15s, 失败保留引用
                    if not w.wait(15000):
                        # 仍没结束: 保留引用防 GC (不置 None), 由 Qt 进程退出时统一处理
                        self._keep_worker = w
                except Exception:
                    pass
        self._worker = None
        self._acq_worker = None
        self._rec_timer = None
        super().closeEvent(ev)

    # ── UI ──
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Hero 标题条 (对标 MathWorks 解决方案页 Hero) ──
        # (2026-08-06 老倪: 「Z-MAX 具身智能 · Simulink 模式」大标题行太黑看不清且占
        #  64px → 删除, 标题提升到主窗口菜单栏 (studio.py); 顶部直接是工具栏, 更紧凑)

        # ── 工作流导航条 (对标 MathWorks 6 大功能分区) ──
        # (2026-08-06 老倪: 工作流过滤按钮行「① 访问·标注数据…」白色按钮没用占地方 → 删除;
        #  set_filter/_filter_library 方法保留, 无 UI 入口不影响任何功能)
        # 工具栏 (对标 Simulink 工具条)
        # 🔍 2026-08-25 老倪: "画布上面的按钮太小了, 里面的字都挤在一起了" —
        #   实测 20 个按钮挤在固定 44px 高单行里: 按钮高 35px / 字高 22px / padding 5x14,
        #   在 3200x2000 (物理 236DPI) 面板上物理只有 3.8mm 高 → 又小又挤。
        #   改法: 字 11pt→15pt, padding 5x14→10x20, 最小高 46px, 容器换 FlowBar
        #   (自动换行 + 高度自适应), 放大后单行放不下自动折第二行, 永不压扁文字。
        try:
            from ui_flowlayout import FlowBar
            # 2026-09-29 老倪「上边的按钮整理一下, 紧凑点」→ 间距/边距各收一档 (字号不动, 防再嫌小)
            tb = FlowBar(margin=(10, 6, 10, 6), h_spacing=9, v_spacing=6)
            tl = tb.flow()
        except Exception:      # 保障: 布局模块缺失退回旧单行
            tb = QFrame()
            tb.setFixedHeight(44)
            tl = QHBoxLayout(tb)
            tl.setContentsMargins(10, 4, 10, 4)
            tl.setSpacing(8)
        tb.setStyleSheet("background:#f6f8fa; border-bottom:1px solid #d0d7de;")

        def _style_chk(c, color="#c9d1d9"):
            """顶部工具栏复选框统一样式 — 老倪 2026-09-29「中间有一大块空白」

            实测(像素取证): 这 6 个勾选框**一直都在**, 但 Qt 默认给 QCheckBox 黑字, 画在
            深色工具栏 (13,17,23) 上对比度只有 1.11:1 ⇒ 像素上"看不见", 视觉上就成了
            「左边 3 个按钮 → 一片空 → 右边 2 个按钮」(空档 x782-2655 = 顶宽 61%)。
            这里给成与 mk_btn 同一套的深色 pill (同 padding 6x12 ⇒ 同高), 勾选态用绿字。
            """
            # 🔴 2026-09-29 像素质检+离屏实测: 只给样式不给最小高度 ⇒ 勾选框 h=55 而按钮 h=70,
            #   同一行里矮 15px、下方留一条 17px 暗带(就是老倪说的"中间一大块空白"的残影)。
            #   与 mk_btn 用同一个最小高度 (30) ⇒ 同高。
            c.setMinimumHeight(30)
            try:
                c.setStyleSheet(
                    # ⚠️ 纵向 padding 必须是 14 而不是按钮的 6: FlowLayout 按 sizeHint 排布,
                    #   勾选框的 sizeHint 天生比按钮矮 (实测 55 vs 70) ⇒ 同一行里矮 15px、下方留
                    #   一条 17px 暗带(像素质检实测)。离屏扫描 pad=14 → h=71 (按钮 70), 差 1px 可接受。
                    "QCheckBox{background:#14181f;color:%s;border:1px solid #30363d;border-radius:5px;"
                    "padding:14px 12px;font-size:10pt;font-weight:700;spacing:8px}"
                    "QCheckBox:hover{border-color:#58a6ff}"
                    "QCheckBox:checked{color:#7ee787;border-color:#2ea043;background:#0d1f14}"
                    "QCheckBox::indicator{width:14px;height:14px}"
                    "QCheckBox::indicator:unchecked{border:1px solid #6e7681;border-radius:3px;background:#0d1117}"
                    "QCheckBox::indicator:checked{border:1px solid #3fb950;border-radius:3px;background:#3fb950}"
                    % color)
            except Exception:
                pass
            return c

        def mk_btn(text, tip, fn, color="#58a6ff"):
            b = QPushButton(text)
            b.setToolTip(tip)
            # 2026-08-25 老倪"按钮和字太大了, 同比例缩小": 66px/15pt → 48px/12pt (×0.73),
            #   padding 10x20 → 7x14, 圆角 7→6 (整体等比, 不改布局逻辑)
            # 🐛 2026-08-28 老倪"字体还是大, 很挤": 12pt→10pt (192DPI 下 32px→27px),
            #   minHeight 34→30, padding 7x14→6x12 (同比例 ×0.86)
            b.setMinimumHeight(30)
            b.setStyleSheet(f"""
                QPushButton {{ background:#e9edf2; color:{color}; border:1px solid #d0d7de;
                border-radius:5px; padding:6px 12px; font-size:10pt; font-weight:700; }}
                QPushButton:hover {{ border-color:{color}; background:#dbe9ff; }}
                QPushButton:disabled {{ color:#555; border-color:#222; }}
            """)
            b.clicked.connect(fn)
            return b

        self.btn_run = mk_btn("▶ 运行", "按拓扑执行仿真 (Simulink Run)", self.start_sim, "#00d4aa")
        # 🛡 2026-10-28 老倪: 「画布的运行按钮还是不好使」——
        #   根因: 按钮一旦变灰就**点不动** ⇒ start_sim 进不来 ⇒ 里面那个 8s 保障永远不会被调度, 死锁。
        #   改成**常驻守护**: 每 10s 查一次, 若按钮是灰的且文本还停在「运行中」(那次启动没走完) 就恢复可点。
        #   真在跑的任务文本会被改成别的态, 不会误恢复。
        try:
            from PyQt5.QtCore import QTimer as _QTGuard
            self._runbtn_guard = _QTGuard(self)
            self._runbtn_guard.setInterval(10000)
            self._runbtn_guard.timeout.connect(self._recover_run_btn)
            self._runbtn_guard.start()
        except Exception:                                          # noqa: BLE001
            pass
        self.btn_step = mk_btn("⏭ 单步", "执行一个时间步", self.step_sim)
        # 🗑 2026-10-21 老倪: 「删掉 simulink 画布 跟随单步 核心居中 两个按钮」+「整体按钮向左移动, 左侧对齐」
        #   两个勾选框从工具栏撤掉 (它们原来占住最左两格 ⇒ 剩下的按钮整体右移)。
        #   **能力没删**: 跟随单步默认开 (代码里 getattr(self,"chk_follow_step",None) is None ⇒ 视为开),
        #   核心居中默认开 (同理), 键盘 Ctrl+L 跳当前单步节点 / Ctrl+Shift+C 居中核心仍可用。
        # 🗑 2026-10-09 老倪: 工具栏「📍定位节点 / 🏠全览 / 🧾节点实现审计」按钮删除。
        #   状态空间工程需要这三件事 → **在代码里给快捷键** (不占按钮):
        #   Ctrl+L 跳到当前单步节点 · Ctrl+0 全览 · Ctrl+Shift+A 节点实现审计
        self._last_step_node = None      # 🎯 最近一次单步/高亮的节点 id (Ctrl+L 用)
        self.btn_stop = mk_btn("⏹ 停止", "停止仿真", self.stop_sim, "#ff4444")
        self.btn_stop.setEnabled(False)
        # (2026-09-04 老倪: 「🔍 Z 分析」「⚙️ 前馈 PD」工具栏按钮没用 → 删除;
        #  on_z_analysis 保留 (9232 自动流程仍走), open_ff_pd_top 保留 (方法)
        # 🧮 状态空间 (2026-08-17 老倪: 状态空间模型画布 — 时空感知→并行认知→决策执行→物理闭环)
        # 🗂 2026-10-11 老倪: 「状态空间的独立页做得太差了, 删除, 恢复成原来的样子, 但是要跟文件打开的工程保持一致」
        #   ⇒ 撤掉独立页 (ss_page_window.py 已删), 按钮恢复 = 把状态空间模型画布装进主画布 (原行为);
        #     "跟文件打开的工程一致" 由 normalize_after_load() 保证 (两条入口同一套加载后归一 + 几何落盘)。
        self.btn_state_space = mk_btn("🧮 状态空间", "状态空间模型: 时空感知前端(43D obs) → 并行处理层(前馈加速器+自适应状态估计器) → 认知决策层(调度器握否决权) → 执行器 → 物理世界 (卡尔曼反馈闭环)\n  · 与「文件→加载工程文件」同一套加载后归一 (唯一依据==屏幕, 摆位一致)", self.open_state_space, "#87CEEB")
        # (🗑 2026-09-04 老倪: 工具栏「🧭 3D 视图」按钮曾删除 → 恢复 (用户要求保留工具栏入口;
        #   画布 🔭可视化层 也有 🧭 3D 视图 节点, 双入口同开 open_ss_3d)
        self.btn_ss_3d = mk_btn("🧭 3D场景", "Apollo 风格 3D 分层视图: 同一 3D 空间叠加所有处理层 (YOLO检测框/末端轨迹/前馈u_ff/融合指令u/限幅u_sat/状态估计/接触), 每层可开关", self.open_ss_3d, "#d29922")
        # 🗑 2026-10-09 老倪: 工具栏「🧭 数据闭环引导」按钮已挪进「🎯 数据闭环控制台」面板 (btn_guide)
        # (2026-08-06 老倪: Scope 移到左侧 node 库后, 工具栏「🖥 Scope」按钮删除 — 只留库入口)
        tl.addWidget(self.btn_run)
        # 🔄 重启 (2026-09-04 老倪: 运行/单步之间加大空隙不好看 → 插入重启, 三键连排)
        self.btn_restart = mk_btn("🔄 重启", "停止当前仿真 → 清引擎缓存 → 复位待命 (不自动运行; 点 ▶ 运行 开始新仿真)", self.restart_sim, "#f0883e")
        tl.addWidget(self.btn_restart)
        tl.addWidget(self.btn_step)
        tl.addWidget(self.btn_stop)      # 🗂 2026-10-09 老倪: 「停止」挪到「单步」右边 (运行/单步/停止 一组)

        # 🗂 2026-10-09 老倪: 「simulink 画布上边的 状态空间 / 工位总览 这么重要的功能, 怎么给删除了?
        #   找回来 —— 状态空间 和 工位总览 这两个按钮」→ 两个按钮回到工具栏第一排 (运行组右侧)。
        #   (v5.26.0 那轮工具栏清理把 11 个按钮一起撤走, 这两个属于"重要功能", 老倪要求单独恢复;
        #    入口只增不减: 原方法 open_state_space / open_station_page 一字未改, 只是重新挂上按钮)
        tl.addWidget(self.btn_state_space)                     # 🧮 状态空间 (对象在 5306 行已建)
        # 🧿 2026-11-26 老倪: 「在 simulink 画布里增加按钮 弦, 用于打开卡拉比丘流形的窗口」
        #   复用已有的 _open_cy_slice —— 双击「十维流形引擎/十维黎曼梯度流」节点走的也是它,
        #   不新开第二条打开路径 (同一条链: 探活 8810 → QtWebEngine 内嵌窗 → 复用已开窗)。
        self.btn_cy_chord = mk_btn(
            "🧿 弦",
            "打开卡拉比丘流形窗口 (六维 CY 切面 · 孔洞 = 亏格 g=6)\n"
            "  · 画的不是想象中的 CY, 是 x⁵+y⁵=1 的**真实解集**: 逐点残差 ~1e-14 · 7200 顶点 / 13680 三角面\n"
            "  · 交互: 拖拽旋转 / 滚轮缩放 / W 线框 / R 复位\n"
            "  · 内嵌 QtWebEngine 开窗, 再点一次只置顶并刷新 (不叠窗口)\n"
            "  · 服务: http://127.0.0.1:8810/  (server/cy_slice_server.py · 端口用 ZMAX_CY_PORT 改)",
            self._open_cy_slice, "#a855f7")
        tl.addWidget(self.btn_cy_chord)
        # 📈 2026-10-11 老倪: 「增加 实时监控 按钮, 打开实时监控的独立的功能页」
        self.btn_monitor = mk_btn(
            "📈 实时监控",
            "打开【独立功能页】的实时监控 (信号分析页):\n"
            "  · 独立顶层窗口 (进程隔离, 不占控制台页面) ⇒ 可与画布/3D场景并排看\n"
            "  · 首屏默认只显示 3D 场景数据 (与 3D场景 同一份快照唯一依据 trace_live.json)\n"
            "  · 🕒 时间戳标记线 = 3D 播放进度; ➕增加信号话题 可看 Orin ROS2 / 数据空间(DDS) / 本机真值流\n"
            "  · 已有窗口时不重复开, 只置顶",
            self.open_monitor_window, "#58a6ff")
        tl.addWidget(self.btn_monitor)
        if not hasattr(self, "btn_station_overview"):
            # 🛰 2026-12-05 老倪「工位总览哪里去了？」—— v5.47.2 把「工位总览」改名成「产品服务」并
            #   把指向改成 8788 总索引 ⇒ 8793/station(6 路同屏) 只剩索引里一张卡, 现场找不到。
            #   这里恢复**直达**按钮: 直接开 8793/station, 不经过索引、不走内嵌 WebEngine。
            self.btn_station_overview = mk_btn(
                "🛰 工位总览",
                "工位总览 = 6 路同屏 + 右侧手动控制区 (:8793/station)\n"
                "  · 直达入口, 不经过「产品服务」总索引\n"
                "  · 外部浏览器打开 (内嵌 WebEngine 在本机会把进程带走)",
                self.open_station_overview, "#58a6ff")
        tl.addWidget(self.btn_station_overview)
        if not hasattr(self, "btn_station"):
            # 🗂 2026-10-11 「工位总览 → 产品大屏」; 2026-11-25 再改「产品大屏 → 产品服务」,
            #   指向也变了: 现在是所有服务的总索引 :8788 (8793/station 降级为回退 + 索引里的一张卡)
            self.btn_station = mk_btn(
                "🖥 产品服务",
                "产品服务 = 所有服务的总索引 (本机 :8788 → 中枢 :8888 → 大屏 :8799):\n"
                "  · 每张卡: 缩略图 + 一句介绍 + 健康灯 + 「打开」/「复制链接」\n"
                "  · simulink画布 / 生产数据大屏 / ar3d / 卡拉比丘流形 / 工位控制台… 都在这里 link 过去\n"
                "  · Windows 上本机没有 8788 网关 ⇒ 自动开中枢 8888 总索引\n"
                "  · 全都不通才回退到工位总览 (:8793/station, 6 路同屏)",
                self.open_station_page, "#58a6ff")
        tl.addWidget(self.btn_station)
        # 🧭 2026-10-10 老倪「simulink 画布的 3D 视图那个按钮哪里去了？找回来。仿真可视化很重要」
        #   🔴 根因: btn_ss_3d 在 5366 行建了对象, 但 43b233d (v5.26.1 工具栏精简) 把 addWidget 删了
        #   ⇒ 按钮在、点击能通, 只是没挂进布局 = 用户看不到 (工具栏可见性判据缺失才漏到今天)。
        tl.addWidget(self.btn_ss_3d)
        # 🥽 2026-10-19 老倪: 「3D场景里点 AR 半天没反应 —— 把 AR 做到画布上边的按钮直接打开」
        #   ⇒ 工具栏直接给入口 (不必先进 3D 场景), 且**非阻塞**: 点一下立刻回报, 页面先送出。
        self.btn_ar = mk_btn(
            "🥽 AR",
            "直接打开 AR 页面 (http://10.163.146.78:8793/ar · 302→8797 唯一依据, 浏览器直开)\n"
            "  · 底图 = 状态空间工程视频源 4 路相机 (手臂 D405 / 金手指 / 表面 / 本机)\n"
            "  · 叠加 = AOI 点位 / 空间点位 / TCP 真值 / 录制轨迹\n"
            "  · 8797 没起会自动拉起 (后台, 不卡界面); 数据源是「真机」时不抢你的设置\n"
            "  · 3D 场景里的 🥽 AR 与本按钮同一个入口 (tools/gui/ss_dreamview.py::ar_launch)",
            self.open_ar_page, "#8957e5")
        tl.addWidget(self.btn_ar)
        # 🔦 2026-10-22 老倪: 「还得增加 光纤 按钮，自动打开 http://10.163.146.78:8797/autoLight」
        #   与 🥽 AR 并列的独立入口; 复用**总览页那条已实测的出窗路径**(_open_page_window:
        #   独立 snap profile ⇒ 不会被已开的浏览器吞成后台标签, 出窗后搬回控制台这块屏);
        #   8797 没起就先探活一次: 起不来只在日志里说清, 不弹框卡界面。
        self.btn_fiber = mk_btn(
            "🔦 光纤",
            "直接打开光纤端面检测工艺卡 (http://10.163.146.78:8797/autoLight)\n"
            "  · 与 AR 同一个服务端口(8797), 独立窗口 ⇒ 可与 AR 页 / 总览页同时开着\n"
            "  · 打开后自动搬回控制台这块屏并置前; 8797 没起时后台起一次再开",
            self.open_fiber_page, "#f0883e")
        tl.addWidget(self.btn_fiber)
        # 🔷 2026-11-20 老倪: 「http://192.168.23.50:8815/ 做一个 SE3按钮, 放到画布工具栏」
        #   与 🥽 AR / 🔦 光纤 同一套出窗路径 (独立 snap profile ⇒ 不被已开的 chromium 吞成后台标签);
        #   8815 没监听时后台拉一次 systemd 单元 zmax-se3-geom 再开, 失败只在日志里说清, 不阻塞界面。
        self.btn_se3 = mk_btn(
            "🔷 SE(3)",
            "直接打开 SE(3) 分层几何看板 (http://192.168.23.50:8815/)\n"
            "  · 五层同屏: A 位置 ℝ³ / B 接近轴 S² / C 四元数 S³(Hopf) / D 滚转 S¹ / E 相位 S¹ + TQ\n"
            "  · 数据源 = 珞石 xCoreSDK endInRef 真值, 页面 1s 自刷\n"
            "  · 服务没起会自动拉起 (systemctl start zmax-se3-geom), 后台起, 不卡界面\n"
            "  · 与 8817/follow (五流形 A~E)、8819 (流形引擎页) 是同一批服务的不同视角",
            self.open_se3_board, "#3fb950")
        tl.addWidget(self.btn_se3)
        # 🎥 2026-09-04 老倪「YOLO 是不是假的」: ▶运行 默认真实化 (metaworld+每帧 YOLO);
        #   勾选「⚡引擎快演」退回引擎简化世界快速演示 (0.1s, 非真实感知)
        self.chk_engine_demo = QCheckBox("⚡引擎快演")
        self.chk_engine_demo.setToolTip("勾选 = 引擎简化世界快速演示 (<0.1s, YOLO 仅末尾采样一次, 非逐帧);\n"
                                        "不勾 (默认) = 🎥 真实化运行: metaworld 物理 + 每帧渲染 → YOLO detect_3d\n"
                                        "(约 5-9 分钟/轮, detect_3d 断点每步可进, 不造假)")
        # ⚙️ 2026-10-09 老倪「将这些功能整合进画布右侧的参数标定侧边页面」
        #   → 本开关不再挂工具栏: 由 model_tree.attach_run_switches() re-parent 到
        #     「🔧 配置 · 运行开关」页 (同一个 QCheckBox 对象, 引擎侧零改动)
        # 🚀 2026-09-08 L3 扩展: 「L3 全链」勾选 → 真实化跑 full 模式 (插→拔→AOI检测→放回
        #   13 段闭环, 3D 视图可见完整后续动作); 不勾=插装即完成 (原演示, 回归保底)
        self.chk_l3_full = QCheckBox("🚀 L3 全链(插拔+AOI)")
        self.chk_l3_full.setToolTip(
            "勾选 = 🎥 真实化运行完整任务链: 插入光模块 → 拔出 → AOI 光学检测 → 放回\n"
            "(mode=full 13 段, 本机实测 ~20-40s/轮 — GPU YOLO 快; 3D 视图可见 AOI 设备与全部后续动作)\n"
            "不勾 (默认) = 插装即完成 (8 段演示, 回归保底)")
        # ⚙️ 2026-10-09 老倪「将这些功能整合进画布右侧的参数标定侧边页面」
        #   → 本开关不再挂工具栏: 由 model_tree.attach_run_switches() re-parent 到
        #     「🔧 配置 · 运行开关」页 (同一个 QCheckBox 对象, 引擎侧零改动)
        # 🧠 2026-09-11 老倪 (A): L4 演示档的夹爪 yaw 指令改由**流形预测器**决策
        #   勾选 (默认) = Arm B (预测器每帧真调 φ* → 下发角, 3D 面板标注来源);
        #   取消勾选 = Arm A 脚本开环 (仅作对照回退)
        self.chk_mani_yaw = QCheckBox("🧠 流形 yaw 执行")
        # 🎯 2026-09-11 老倪: "必须用真实的流形预测的指令" → **默认勾选** (L4 档 yaw 由流形预测器发)
        self.chk_mani_yaw.setChecked(True)
        # 🤖 2026-09-12 老倪: "现在选择 L4 后, 应该切换到 INTACT 节点工作"
        #   勾选(默认) = L4 档执行交给 **INTACT 节点**: 引擎 SS_INTACT=1 → INTACT 真推理填 u_ff 槽位
        #   (每 SS_INTACT_EVERY=8 步一次真推理); 不用固定演示。
        #   诚实标注: 当前域内微调 ckpt 离线判闸**未过** (xyz MAE 0.097 ≈ 常数 0.099 ·
        #   预测 std 比教师小 ~16 倍 = 动作头仍塌在均值) → 本档大概率跑不完, 属模型能力问题;
        #   要稳定演示请取消勾选 (回到 L4Demo 90° 全链)。日志打印权重的真实路径以便溯源。
        self.chk_intact_exec = QCheckBox("🤖 L4 用 INTACT 节点执行")
        self.chk_intact_exec.setChecked(True)
        self.chk_intact_exec.setToolTip(
            "【默认勾选】L4 档把控制权交给 INTACT 节点 (引擎 SS_INTACT=1: INTACT 真推理 → u_ff 槽位,\n"
            "每 8 步一次真推理; 不再走 L4Demo 固定演示)。\n"
            "诚实边界: INTACT 域内微调目前未过离线判闸 (MAE≈常数基线, 预测std 小 16 倍) → 本档可能失败,\n"
            "那是模型能力问题不是接线问题; 取消勾选 = 回到 L4Demo 90° 抗干扰全链。\n"
            "运行日志会打印「L4 = INTACT 节点工作 · 真推理 N 次 · 权重 <路径>」供溯源。")
        self.chk_mani_yaw.setToolTip(
            "【默认勾选】L4 演示档 ② 段夹爪偏航角由**流形预测器逐帧决策** (Arm B):\n"
            "  每帧真调 WorldModelPredictor(z7+a4→z'→流形6维), 候选角打分取代价最小者下发\n"
            "  (slew 0.03 rad/步; 权重 models/l4_mani_predictor_v5.pt, 打包版已随包)\n"
            "取消勾选 = 脚本开环 Arm A (固定 90° 计划角) — 仅作对照回退\n"
            "⚠️ 现状诚实说明 (v5.5.21 实测): v5 预测器在候选编码下代价单调退化 (argmin 落候选边界),\n"
            "   且 ② 段 yaw 不 load-bearing (治具回正+刚性锁掩蔽) → 两臂任务结果相同 (6/6);\n"
            "   3D 面板显示「yaw 指令来源 + 下发角 + φ* + 前向次数 + trained」逐帧可核对")
        # ⚙️ 2026-10-09 老倪「将这些功能整合进画布右侧的参数标定侧边页面」
        #   → 本开关不再挂工具栏: 由 model_tree.attach_run_switches() re-parent 到
        #     「🔧 配置 · 运行开关」页 (同一个 QCheckBox 对象, 引擎侧零改动)
        # 🎯 2026-09-14: L4 → DiT 条件通道 (画布 ssintact_dec → ssdec(DiT) 那条连线做成真接)
        self.chk_l4_dit = QCheckBox("🎯 L4 意图 → DiT 精炼")
        self.chk_l4_dit.setChecked(True)        # 老倪: "连线连的就是 DiT, 必须改" → 默认生效
        self.chk_l4_dit.setToolTip(
            "【默认勾选】L4 档把 INTACT 的意图向量 (δ=z_goal−z_t 单位向量, 192 维, 无需标定)\n"
            "作为**额外条件 token** 送进同一颗 DiT (smolvla_lew 动作头, 与 L3 档同一份实现/同一权重),\n"
            "DiT 输出与 INTACT 动作按 β=SS_L4_DIT_BETA(默认 0.5) 融合后下发。\n"
            "  · 真接证据: 每帧/每 N 步真前向计数 · 条件维数 · 条件范数 · 融合前后 Δact 全部落盘\n"
            "    (reports/intact_l3_cond.json + 直驱 state['dit']) — 可消融核对是不是摆设。\n"
            "  · 诚实边界: 条件投影**未训练** (随机小初始化) ⇒ 通道真实参与前向, 但增益需后续训练;\n"
            "    且 |z_t→流形6维| 实测不可标定 (13 轮/1935 样本 LOSO 测试 R²≤0) → 不走标定映射。\n"
            "  · L3 档链路**一字未改** (l4_cond=None 时逐位相同); 取消勾选 = 回到纯 INTACT。")
        # ⚙️ 2026-10-09 老倪「将这些功能整合进画布右侧的参数标定侧边页面」
        #   → 本开关不再挂工具栏: 由 model_tree.attach_run_switches() re-parent 到
        #     「🔧 配置 · 运行开关」页 (同一个 QCheckBox 对象, 引擎侧零改动)
        # 🧩 2026-09-16 老倪: "L4 档加一个勾选框「🧩 L2 兼容 (前馈 MLP + YOLO)」"
        #   勾选(默认) = L4 引擎路径 (勾「🤖 INTACT 节点执行」/「🧠 模型执行」) 里 **L2 也真跑**:
        #     ①前馈蒸馏 MLP 真身进 forward (SS_USE_MLP=1; 不设时装配期会被覆盖成 analytic_forward,
        #       断点永远没有可命中点) ②R1 真实视觉 YOLO 每帧 detect (vision=True, 否则日志恒"YOLO 未启动")
        #   ⚠️ 实测代价 (seed104/120 步, gui-venv311): 终点距离 0.42 → 6.82mm (YOLO 检测值替换 R0 真值
        #   + MLP 在分布边缘), 时长 2.1× ⇒ 要精度优先就取消勾选 (回到 R0 真值 + 解析前馈)。
        self.chk_l2_compat = QCheckBox("🧩 L2 兼容 (前馈 MLP + YOLO)")
        self.chk_l2_compat.setChecked(True)
        self.chk_l2_compat.setToolTip(
            "【默认勾选】L4 档 (引擎路径: 勾「🤖 L4 用 INTACT 节点执行」或「🧠 模型执行」) 里让 **L2 同档真跑**:\n"
            "  ①前馈蒸馏 MLP 真身进 forward (环境变量 SS_USE_MLP=1) —— 不设时装配期会用实例属性把\n"
            "    accel.forward 覆盖成 analytic_forward ⇒ 那段真身在 L4 一次都不进 (断点也没有可命中点);\n"
            "  ②R1 真实视觉 YOLO 每帧真检测 (vision=True, vision_every=1) —— 不设时日志恒打「YOLO 未启动」。\n"
            "⚠️ 实测代价 (seed104 · 120 步 · gui-venv311): 终点距离 0.42mm → 6.82mm (YOLO 检测误差替换了\n"
            "   R0 真值 + MLP 在训练分布边缘), 墙钟 3.3s → 6.9s (2.1×) ⇒ **要精度优先请取消勾选**\n"
            "   (回到 R0 真值 + 解析前馈; 逐帧 MLP 的收益尚未证明)。\n"
            "取消勾选等效环境变量 SS_L4_L2_COMPAT=0; L2/L3 档不受本勾选框影响 (零回退)。")
        # ⚙️ 2026-10-09 老倪「将这些功能整合进画布右侧的参数标定侧边页面」
        #   → 本开关不再挂工具栏: 由 model_tree.attach_run_switches() re-parent 到
        #     「🔧 配置 · 运行开关」页 (同一个 QCheckBox 对象, 引擎侧零改动)
        # 🌗 2026-09-29 老倪「中间有一大块空白」: 这 6 个勾选框一直在, 但黑字/深底 = 看不见
        #   (实测对比度 1.11:1) ⇒ 统一成深色 pill (与按钮同高同观感), 勾选态绿字
        for _c in (self.chk_engine_demo, self.chk_l3_full, self.chk_mani_yaw,
                   self.chk_intact_exec, self.chk_l4_dit, self.chk_l2_compat):
            _style_chk(_c)
# 🗑 2026-10-09 老倪: 工具栏「⚙️ 运行开关」按钮删掉 → 能力页仍在:
#   右侧栏下拉「🔧 运行开关」(ModelTreeDock.VIEW_KEYS[-1]) 就是它, 6 个开关 + 作用/生效/代价都在。
        self.btn_ds_win = mk_btn(
            "🌐 数据空间",
            "打开【独立窗口】的全局数据空间 (CANoe 范式: 测量组 + 信号表 + Trace + 详情 + 闭环/告警):\n"
            "  · **不占用控制台页面** ⇒ 可以一边跑 L5 状态空间画布/3D 场景, 一边看 topic 实时值\n"
            "  · 窗口可自由拖动/缩放(非模态, 不挡操作), 关掉后再点即复用同一个窗口\n"
            "  · 数据同源: busdb.json(节点/信号/报文) + live.json(每话题 hz/丢包/帧龄/质量) + trace.jsonl\n"
            "  · 仅读取, 不下发任何动作",
            self.open_dataspace_window, "#58a6ff")
        tl.addWidget(self.btn_ds_win)
        # 🗂 2026-10-13 老倪: 「simulink 画布上面工具栏增加配置中心的独立打开窗口; 所有这些独立打开的窗口,
        #   要保证与全系统的数据一致性。数据源来源于全局数据空间」(独立窗口与主控制台同一唯一依据: 每次打开/每 3s
        #   重读磁盘唯一依据并对齐指纹; 再点一次置顶复用, 不新开第二个)
        self.btn_cfg_win = mk_btn(
            "🗂 配置中心",
            "配置中心 · 独立窗口 (与主控制台同一唯一依据: config/ 配置 + 工程库 zmax_engineering.db;\n"
            "  · 打开即重读磁盘唯一依据 (无内存副本), 每 3s 自动对齐一次\n"
            "  · 与画布/3D/信号/数据总线各窗口共用同一份全局数据空间)",
            self.open_config_window, "#c9a0ff")
        tl.addWidget(self.btn_cfg_win)
        # 🧠 2026-10-14 老倪: 「在状态空间工程, 增加一个 模型引擎 按钮, 用于打开模型引擎的独立窗口」
        #   口径: 弹出的就是**与主控制台功能区同一个 ModelEnginePanel** (同一份代码/同一唯一依据/同一设计宽,
        #   判据 tools/verify_model_engine_same_render.py 逐像素 0 差异), 不是另做一套画布专用界面。
        self.btn_me_win = mk_btn(
            "🧠 模型引擎",
            "打开【独立窗口】的模型引擎 (L2~L5 训练与推理状态):\n"
            "  · 与主控制台功能区「模型引擎」**同一个面板、同一份代码、同一份唯一依据** (两处逐像素一致)\n"
            "  · 四层在役行 + 🔎 候选行 (L2 候选 = 🧩 SAM3 开放词汇分割, 带未切在役判据与候选权重路径)\n"
            "  · 逐层 ▶训练本层 / ■停止 / 📄训练日志 / 📂目录 / 🚀执行; 双击任意格复制完整路径\n"
            "  · 非模态 (可与画布/3D 并排看), 已有窗口就置顶复用, 不新开第二个",
            self.open_model_engine_window, "#c9a0ff")
        tl.addWidget(self.btn_me_win)
        tl.addSpacing(8)
        # (2026-08-06 老倪: Scope 移到 node 库, 工具栏按钮已删; btn_scope 移除)
        # 🗂 2026-10-09 老倪: 工具栏「⛶ 浮动」删 → 菜单「画布 → 浮动画布」 (Ctrl+Shift+F)
        # (2026-08-06 老倪: 「🪟 画布窗口」按钮没用 → 删除; 画布子窗口已不可
        #  最小化/关闭 (be1ba44a), show_canvas_win 恢复逻辑无存在必要)

        tl.addSpacing(16)
        # (2026-08-06 老倪: 「时间 10.0s / dt」仿真参数控件没用 → 删除;
        #  仿真用内部 _sim_t_end/_sim_dt 默认值, 无逻辑引用)

        # 🗂 2026-10-09 老倪: 工具栏「💾 另存为 / 📂 加载」删 → 菜单「画布」 (Ctrl+Shift+S / Ctrl+Shift+O)
        #   属性名 btn_save / btn_load 仍在 (attach_canvas_actions 里挂成 QAction, 气泡定位走 _action_anchor)

        # 🗑 2026-10-09 老倪: 工具栏「🤖 INTACT机器人」按钮删除 → 能力留在代码里:
        #   画布节点「🤖 INTACT机器人」/「🔀 机器人切换」双击 → self._open_intact_robot_panel() (11718/11798)

        # 🗂 2026-10-09 老倪「保存模型/录制/停止/浮动/另存为/加载 迁到菜单栏」:
        #   这 6 个不常用按钮 → 菜单「画布」; 属性名保留 (attach_canvas_actions 挂 QAction),
        #   录制状态机 (setText/setEnabled) 与气泡定位 (_action_anchor) 照旧可用。

        # ┃ 分割线: 工具类 | 数据典型应用 (2026-08-06 老倪: 归类, 中间分割线分开)
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setFixedHeight(40)   # 2026-08-25: 按钮放大到 46px → 分割线同步 28→40
        sep.setStyleSheet("color:#b6bdc7; background:#b6bdc7; border:none; width:1px; margin:0 4px;")
        tl.addWidget(sep)

        # ── 数据典型应用按钮 (第二行并入第一行, 2026-08-06 老倪: 放工具按钮右侧) ──
        # 🗑 2026-10-09 老倪: 工具栏「🎯 数据闭环控制台」按钮删除 → 能力留在代码里:
        #   **Ctrl+Alt+P** 打开控制台 (self.open_pipeline_panel); 6 环节仍可点画布节点执行
        self.btn_compare5 = mk_btn("🔬 Model Zoo", "ACT + SmolVLA + SmolVLA+LEW + VLA-Touch + AWE + MLP + 专家 七模型纵向对比: 同构模块同列对齐 (视觉编码列/世界模型列/Action Head列/训练列) · ▶运行依次训练 → 双击 Scope 出对比图表", self.open_compare5, "#d4a800")
        # (🗑 2026-08-14 老倪: 工具栏「🧿 AWE」按钮已删 — 画布 AWE 入口保留在 Model Zoo)
        tl.addWidget(self.btn_compare5)
        # 🚀 Z700 快捷入口 (2026-08-12 老倪: 一键打开 Z700 完整工程 — YOLO感知+双脑+状态机+交付)
        # 🗂 2026-10-11 老倪: 「画布上, 删除 Z700 按钮」→ 从工具栏撤下 (能力不丢: 方法 open_z700_flow 保留,
        #   画布(C) 菜单里有固定入口「🚀 Z700 完整工程」, 窄屏/宽屏都点得到)
        self.btn_z700 = mk_btn("🚀 Z700", "Z700 完整工程: 🎯YOLO感知链 → 🧠双脑+状态机 → ▶交付 (flows/dual_brain_peg_yolo.json, 感知源码 src/lerobot/policies/yolo_3d/)", self.open_z700_flow, "#00d4aa")
        # (🗑 2026-08-12 老倪: 工具栏 🌐方案介绍按钮已删 — 改用画布节点 (交付行))
        self.btn_atomic = mk_btn("🧩 原子", "打开原子技能库 (242条, W²-VLA Token) → 选技能 → 自动建节点链: 技能→结构条件→SYS1→action JSON", self.open_atomic_skill_flow, "#00d4aa")
        tl.addWidget(self.btn_atomic)
        # (🗑 2026-08-14 老倪: 工具栏「🧿 AWE」按钮已删 — 画布 AWE 入口保留在 Model Zoo)
        # (🗑 2026-09-04 老倪: 工具栏「🎛 总系统」按钮没用 → 删除; open_topsys 保留
        #  (总系统 flow 双击块展开仍走), btn_back「⬅返回总系统」保留 (默认隐藏, 子系统内导航)
        # 🗑 2026-08-10 老倪: 工具栏「🧠 左脑/🧠 右脑」按钮已删 (left_right 入口在模块库「🧠 双脑 (left_right)」)
        # 🎛 子系统返回 (2026-08-05 老倪: 顶层总系统双击展开内部三线, 返回恢复顶层)
        self.btn_back = mk_btn("⬅ 返回总系统", "从子系统内部返回上一层 (Simulink Subsystem 语义)", self.back_to_subsystem, "#3fb950")
        self.btn_back.setVisible(False)
        tl.addWidget(self.btn_back)

        tl.addStretch()
        # (2026-08-06 老倪: 右上角 t= 时钟与底部状态栏 t 重复 → 删除; 底部 lbl_rt 已显示)

        # 🔧 2026-08-25 老倪: 按钮放大后 emoji 字形高度不一 (52~66px) → 一行高矮不齐,
        #   统一取最高 sizeHint 定死, 视觉一条线 (不裁字形)
        try:
            _tbtns = [b for b in tb.findChildren(QPushButton)]
            if _tbtns:
                _h = max(b.sizeHint().height() for b in _tbtns)
                for b in _tbtns:
                    b.setFixedHeight(_h)
                sep.setFixedHeight(max(28, _h - 14))
        except Exception:
            pass

        # 🗜 2026-10-16 老倪: 「太阳系又变矮了」→ 工具条压薄 (51→28)。
        # 🎯 2026-10-17 老倪: 「按钮的字显示不全, 太矮了, 字体只显示一半」——
        #   上面那条把高度**硬写 24px**, 而 192DPI 下 10pt 字高 = 40px ⇒ 文字被裁掉整整一半
        #   (实测: 按钮 h=24, 字高 40)。改成**按字高算高度**, 同时把字号/内边距收到 9pt / 1px 8px,
        #   既保住"压薄"的初衷, 又保证任何 DPI 下文字完整显示。
        try:
            import re as _tre
            from PyQt5.QtGui import QFont as _QF, QFontMetrics as _QFM
            _tbs = list(tb.findChildren(QPushButton)) + list(tb.findChildren(QCheckBox))
            _fm9 = _QFM(_QF(_tbs[0].font().family() if _tbs else "Sans", 9))
            _fh = _fm9.height()                      # 9pt 在 192DPI 下 ≈ 24px
            _h = max(26, _fh + 6)                    # 上下各 3px 内边距 → 不裁字
            for _w in _tbs:
                # 🎯 2026-10-17 老倪「左侧怎么还有一些黑色的, 字, 背景也是黑色, 看不到, 是什么?」
                #   实测: 工具栏里那两个勾选框 (🎯 跟随单步 / 🧮 核心居中) **从来没有套过样式**
                #   (_style_chk 只套给了早已被搬走的另外 6 个), Qt 默认黑字画在 #0d1117 工具条上
                #   ⇒ 对比度≈1:1, 就是他说"看不到的黑字"。这里补上同一套 pill 样式。
                if isinstance(_w, QCheckBox) and not (_w.styleSheet() or "").strip():
                    try:
                        _style_chk(_w)
                    except Exception:                                           # noqa: BLE001
                        pass
                _ss = _w.styleSheet() or ""
                _ss = _tre.sub(r"font-size:\s*[0-9.]+pt", "font-size:9pt", _ss)
                _ss = _tre.sub(r"padding:\s*[0-9]+px\s+[0-9]+px", "padding:1px 8px", _ss)
                _ss = _tre.sub(r"padding:\s*[0-9]+px", "padding:1px", _ss)
                if _ss:
                    _w.setStyleSheet(_ss)
                _w.setFixedHeight(_h)
            tb.setMaximumHeight(_h + 12)
        except Exception:                                                        # noqa: BLE001
            pass
        outer.addWidget(tb)

        # (2026-08-06 老倪: 「参考应用」整行删除 — 白色字体按钮与上方彩色工具栏
        #  按钮重复 (三/Model Zoo·VLA-Touch·AWE·总系统·ACT-Meta 都有彩色入口);
        #  REFERENCE_APPS 数据保留, 模块库完整模型条目/load_reference_app_by_name 仍可用)

        # (2026-08-06 老倪: 📡 实时采集状态条「采集中/数据包:24」整行删除 —
        #  无 UI 入口, 轮询只做展示; _poll_acquisition 方法一并删)
        self._theme = _CUR_THEME  # 🎨 当前风格 (light/dark)

        # 主体: 库 + MDI 画布子窗口 (2026-08-05 老倪: 对标 MATLAB Simulink / CANoe —
        # 主要操作窗口首次打开嵌在主窗口内部, 子窗口带 最小化/最大化/关闭)
        # 🐛 2026-08-22 老倪: 模块库右边拖动栏仍残留 — library 是 fixed 宽度,
        #   QSplitter 仍画一条可拖手柄竖线; 改为 body QHBoxLayout 承载
        #   [library | split], split 只排 [mdi | model_tree], 库与画布间彻底无手柄
        body = QWidget()
        body_lay = QHBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(0)
        split = QSplitter(Qt.Horizontal)
        self._main_split = body  # 浮动工作流窗口复用整个 body (library+mdi+model_tree)
        self.canvas = SimCanvas(self)
        self.canvas.flow_changed.connect(lambda: self._sync())
        self.canvas.log.connect(self._log)
        # (🗑 2026-08-12 老倪: 右上角 🌐方案介绍浮动按钮已删 — 改用画布节点 (交付行))
        # MDI 容器 (画布作为子窗口, 可最小化/最大化/关闭/移动/缩放)
        self._mdi = QMdiArea()
        self._mdi.setViewMode(QMdiArea.SubWindowView)
        # 🐛 2026-08-18 老倪: "上边动下边不动" — QMdiArea 自带滚动条 (子窗口超出时出现),
        # VcXsrv 下位块滚动残影 → 禁用, 滚动全交给 SimCanvas (已 FullViewportUpdate 修复)
        self._mdi.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._mdi.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._mdi.setStyleSheet("""
            QMdiArea { background:#eef1f5; }
            QMdiSubWindow { background:#f6f8fa; border:1px solid #d0d7de; }
            QMdiSubWindow::title { background:#ffffff; color:#24292f;
                                   padding-left:10px; font-size:11pt; font-weight:600; }
            QMdiSubWindow::close-button, QMdiSubWindow::minimize-button,
            QMdiSubWindow::maximize-button { background:#e9edf2; border-radius:3px; }
            QMdiSubWindow::close-button:hover { background:#f85149; }
            QMdiSubWindow::minimize-button:hover, QMdiSubWindow::maximize-button:hover { background:#1f6feb; }
        """)
        self._canvas_win = QMdiSubWindow()
        self._canvas_win.setWidget(self.canvas)
        # 🖥 2026-08-06 老倪: 画布窗口标题栏按钮(最小化/最大化/关闭)点击没用且关闭后
        # 画布消失难以恢复 → 去掉这些按钮, 画布始终铺满 MDI 区不可关闭
        self._canvas_win.setWindowFlags(
            self._canvas_win.windowFlags()
            & ~Qt.WindowMinimizeButtonHint & ~Qt.WindowMaximizeButtonHint
            & ~Qt.WindowCloseButtonHint)
        self._canvas_win.setWindowTitle("画布")
        self._canvas_win.resize(920, 620)
        self._mdi.addSubWindow(self._canvas_win)
        # 首次打开铺满 MDI 操作区 (老倪: 窗口应充满嵌入的原来空间, 不露背景; 可还原/缩放)
        self._canvas_win.showMaximized()
        self.library = LibraryPanel(self)
        # 📚 2026-10-17 老倪: 「画布左侧模块栏默认关闭」 ⇒ 起来就是收起态 (20px, 左缘 ▶ 一点展开),
        #   画布默认占满; 展开/收起仍是同一套 set_collapsed (改前是强制展开: 2026-10-09 曾经修过
        #   "看不到模块库"的老问题 — 现在收起态留 ▶ 且 tooltip 写明, 不会再"找不到")。
        try:
            self.library.set_collapsed(True)
        except Exception:                                                         # noqa: BLE001
            pass
        # 📚 左侧栏折叠/展开 (2026-08-22 老倪: 去掉独立 16px 空扩展条 → library 自收窄 20px)
        self.library.collapse_requested.connect(self._collapse_library)
        self.library.expand_requested.connect(self._expand_library)
        split.addWidget(self._mdi)
        split.setStretchFactor(0, 1)  # mdi 占满 (library 移出 splitter, 进 body_lay)
        # 📚 提前组装 body (library+mdi) — 必须在 switch_theme 之前加入 widget 树,
        #   否则 findChildren 遍历不到 library, 背景不会被转成暗色 (2026-08-22 老倪)
        body_lay.addWidget(self.library)
        body_lay.addWidget(split, 1)
        # 🐛 2026-08-12 老倪: 垂直 splitter — 主体(上) + 日志(下) 可拖手柄调整大小
        # (终端沿边沿向上扩展, 对标 Simulink 诊断窗口可调)
        # 🐛 2026-08-18 老倪: "拖动条只有上半部分移动, 下半残留旧画面" — VcXsrv 下
        # opaque resize 拖动时实时重绘两栏失败(残影) → setOpaqueResize(False)
        # 拖动只画分割线, 松手后完整重绘, 无残影
        self._v_split = QSplitter(Qt.Vertical)
        self._v_split.setOpaqueResize(False)
        # 2026-10-21 老倪: 「日志区怎么无法用鼠标向上拖动调高」—— 竖向手柄原来没设宽/没样式 (只有 ~4px 且和
        #   背景同色), 加上前面 max==min==46 的死钉 ⇒ 拖不动。这里手柄给 8px + 可见色, 不许拖成 0 高。
        try:
            self._v_split.setHandleWidth(8)
            self._v_split.setChildrenCollapsible(False)
            self._v_split.setStyleSheet(
                "QSplitter::handle:vertical{background:#c9d1d9;border-top:1px solid #d0d7de;}"
                "QSplitter::handle:vertical:hover{background:#58a6ff;}"
                "QSplitter::handle:vertical:pressed{background:#1f6feb;}")
        except Exception:                                                        # noqa: BLE001
            pass
        self._v_split.addWidget(body)
        outer.addWidget(self._v_split, 1)

        # 实时状态栏 (节点状态 + 时钟 + 运行状态)
        st = QFrame()
        st.setStyleSheet("background:#f6f8fa; border-top:1px solid #d0d7de;")
        st.setFixedHeight(28)
        stl = QHBoxLayout(st)
        stl.setContentsMargins(10, 3, 10, 3)
        stl.setSpacing(14)
        self.lbl_sys_state = QLabel("⏸ 待机")
        self.lbl_sys_state.setStyleSheet("color:#57606a; font-size:11pt; font-weight:600; background:transparent; border:none;")
        self.lbl_node_status = QLabel("节点: 0 | 成功: 0 | 运行中: 0 | 失败: 0")
        self.lbl_node_status.setStyleSheet("color:#57606a; font-size:11pt; font-family:Consolas; background:transparent; border:none;")
        self.lbl_rt = QLabel("")
        self.lbl_rt.setStyleSheet("color:#00d4aa; font-size:11pt; font-family:Consolas; background:transparent; border:none;")
        stl.addWidget(self.lbl_sys_state)
        stl.addWidget(self.lbl_node_status)
        stl.addStretch()
        stl.addWidget(self.lbl_rt)
        outer.addWidget(st)

        # 底部日志 (对标 Simulink 诊断) — 📋 可折叠 (2026-08-06 老倪: 下面的终端窗口也要能隐藏)
        # 🐛 2026-08-12 老倪: 日志区整体放进垂直 splitter → 鼠标拖边沿可扩大/抬高终端
        self._log_panel = QWidget()
        _lp = QVBoxLayout(self._log_panel)
        _lp.setContentsMargins(0, 0, 0, 0)
        _lp.setSpacing(0)
        log_head = QHBoxLayout()
        log_title = QLabel("📋 日志")
        log_title.setStyleSheet("color:#57606a; font-size:11pt; font-weight:700; background:transparent; border:none;")
        log_head.addWidget(log_title)
        log_head.addStretch()
        self.btn_log_toggle = QPushButton("◀")
        self.btn_log_toggle.setToolTip("收起日志面板")
        self.btn_log_toggle.setFixedWidth(64)
        self.btn_log_toggle.setToolTip("隐藏底部日志区")
        self.btn_log_toggle.setStyleSheet("""
            QPushButton{background:#e9edf2; color:#1f6feb; border:1px solid #d0d7de;
                        border-radius:4px; font-size:11pt; font-weight:700; padding:2px 8px;}
            QPushButton:hover{border-color:#1f6feb;}
        """)
        self.btn_log_toggle.clicked.connect(self._toggle_log_box)
        log_head.addWidget(self.btn_log_toggle)
        _lp.addLayout(log_head)
        self.log_box = _LogBox()
        self.log_box.setReadOnly(True)
        # 🐛 2026-08-12 老倪: 去掉固定最大高度 110 — 高度由 splitter 手柄控制 (拖边沿扩大)
        # 🐛 2026-08-18 老倪: 终端文字灰色看不清 → 固定暗底白字 (switch_theme 跳过, 见下)
        self.log_box.setStyleSheet("background:#0d1117; color:#ffffff; border:none; border-top:1px solid #30363d; font-size:10pt; font-family:Consolas;")
        _lp.addWidget(self.log_box)
        # 日志面板放进垂直 splitter (主体上方)
        # 🗜 2026-10-16 曾把高度钉成 46px (给右栏 M 页腾地方) ⇒ 2026-10-21 老倪:
        #   「下方的日志区怎么无法用鼠标向上拖动调高了? 现在只剩一行的显示」
        #   根因就是那对 setMaximumHeight/setMinimumHeight(46): max==min 时 splitter 手柄**拖不动**。
        #   改回: 最小一行高 (28), 不设上限 ⇒ 鼠标随便往上拖; 初始给 160px。
        try:
            self._log_panel.setMinimumHeight(28)
            self._log_panel.setMaximumHeight(16777215)
        except Exception:                                                        # noqa: BLE001
            pass
        self._v_split.addWidget(self._log_panel)
        try:
            self._v_split.setStretchFactor(0, 1)
            self._v_split.setStretchFactor(1, 0)
            # 🗜 2026-10-16 老倪: 「万有引力在当前窗口显示不全, 一动就上下滚」—— 根因: 主体只分到 560px,
            #   M 页视口仅 ~450px, 装不下「太阳系 + 12 行表 + 页脚」。⇒ 默认把高度还给主体 (日志压到 150),
            #   日志仍可拖/可折叠 (◀ 按钮)。实测 M 页视口 450 → ~700 ⇒ 整页装下, 不用滚。
            self._v_split.setSizes([1100, 160])
        except Exception:
            pass
        # 🎨 应用当前主题 (QSS 硬编码为浅色模板, 构建后按 _CUR_THEME 重设为深/浅)
        # (老倪 2026-08-05: 默认暗色调, 配置中心可切)
        self._theme = _CUR_THEME
        try:
            self.switch_theme(_CUR_THEME)
        except Exception:
            pass
        # 📺 外部命令行训练日志监视 (2026-08-06 老倪: 终端要有东西)
        try:
            self._start_ext_log_watch()
        except Exception:
            pass
        self._log("Simulink 模式就绪 · 0帧起手, 从左侧模块库开始搭建")
        # 📚 右侧数据字典 Model Tree (2026-08-12 老倪: 数学化改造 — 参数树/标定/数学分析)
        # 🐛 2026-08-14: 嵌入右侧 split 列 (SimulinkModule 是 QWidget, addDockWidget 不存在)
        try:
            from model_tree import ModelTreeDock
            self.model_tree = ModelTreeDock(self)
            # 🖥 2026-12-05 老倪: 右栏头部「▶ 收起」→ 整栏 0px 隐藏 (与左侧栏同款)
            try:
                self.model_tree.collapse_requested.connect(self._collapse_model_tree)
            except Exception:                                                # noqa: BLE001
                pass
            # 🖱 画布最小宽也要放下来: 否则 画布最小 + 右栏最小 一起顶死分隔条 (老倪"横向不动了")
            try:
                self._mdi.setMinimumWidth(320)
            except Exception:                                                # noqa: BLE001
                pass
            split.addWidget(self.model_tree)
            split.setStretchFactor(split.indexOf(self.model_tree), 0)
            # 🖱 2026-10-19 老倪「主参数的窗口大小, 要可以用鼠标拖拽大小, 现在的窗口太小」:
            #   画布↔右栏 这条分隔手柄原来只有 5px 且和底色同色 (看不见也没法抓)。现在:
            #   ① 手柄 5→10px, 常态深灰带内描边、hover 变蓝、按住更亮;
            #   ② 两栏宽度落盘 zmax_data/ui_layout.json (下次打开还是他拖到的宽度);
            #   ③ 双击手柄 = 主参数栏在「常用宽 / 宽屏」之间切换 (不用精确拖)。
            try:
                split.setHandleWidth(10)
                split.setChildrenCollapsible(False)
                split.setStyleSheet(
                    "QSplitter::handle:horizontal{background:#1b2430;"
                    "border-left:1px solid #30363d;border-right:1px solid #30363d;}"
                    "QSplitter::handle:horizontal:hover{background:#2f81f7;}"
                    "QSplitter::handle:horizontal:pressed{background:#58a6ff;}")
                self._main_splitter = split
                split.splitterMoved.connect(lambda *a: self._save_main_split())
                QTimer.singleShot(260, self._restore_main_split)
                self._hook_split_dblclick(split)
            except Exception as _ex3:                                            # noqa: BLE001
                self._log(f"⚠️ 右栏拖拽手柄装配失败: {_ex3}")
            # ⚙️ 2026-10-09 老倪: 6 个运行开关搬进右侧「🔧 配置 · 运行开关」页
            #   (同一个 QCheckBox 对象 re-parent ⇒ 所有运行路径读 self.chk_* 零改动)
            try:
                _n = self.model_tree.attach_run_switches({
                    "chk_engine_demo": self.chk_engine_demo,
                    "chk_l3_full": self.chk_l3_full,
                    "chk_mani_yaw": self.chk_mani_yaw,
                    "chk_intact_exec": self.chk_intact_exec,
                    "chk_l4_dit": self.chk_l4_dit,
                    "chk_l2_compat": self.chk_l2_compat})
                if _n != 6:
                    self._log(f"⚠️ 运行开关只搬进 {_n}/6 个 — 其余仍在原处")
            except Exception as _ex2:
                self._log(f"⚠️ 运行开关未搬进侧边页: {_ex2}")
        except Exception as _ex:
            self._log(f"⚠️ 数据字典面板加载失败: {_ex}")
            self.model_tree = None

    # ── 初始工作流: 空画布 (0帧起手) ──
    def _seed_default_flow(self):
        pass  # 空画布, 用户从零搭建

    # ════════════════════════════════════════════════════════════
    # 交互式教程 (高亮 + 文字提示, 全程鼠标)
    # ════════════════════════════════════════════════════════════
    TUTORIAL_STEPS = [
        ("pipeline", None,
         "① 按 Ctrl+Alt+P 打开「🎯 数据闭环控制台」\n(工具栏按钮已删) 6环节: 采集→训练→验证→集成→部署→推理"),
        ("collect", None,
         "② 点击「① 采集」→ 从 ECS 中转拉取 Orin 真实数据,\naction 恒等自动修复并落地 (队列空则提示无新包)"),
        ("train", None,
         "③ 点击「② 训练」→ 智能选数据源 (Orin真实 / metaworld占位),\n启动 ACT 训练 (~40s, 4060 CUDA)"),
        ("validate", None,
         "④ 点击「③ 验证」→ validate_flow.py 校验模型标准合规\n(通过才能进入集成)"),
        ("integrate", None,
         "⑤ 点击「④ 集成」→ 打包最新 checkpoint 上传 ECS 中转"),
        ("deploy", None,
         "⑥ 点击「⑤ 部署」→ 查询 Orin 部署状态 (心跳/模型)"),
        ("infer", None,
         "⑦ 点击「⑥ 推理」→ 检查 Orin 在线 / 推理次数 / 延迟"),
        ("done", None,
         "🎉 数据闭环引导完成! 你已走通全链路:\n采集 → 训练 → 验证 → 集成 → 部署 → 推理\n点击任意处退出引导"),
    ]

    def start_tutorial(self):
        """开始交互式教程"""
        if self._tutorial_active:
            self._tutorial_cleanup()
            return
        self._tutorial_active = True
        self._tutorial_step = -1
        self._log("🧭 数据闭环引导开始 · 跟着高亮提示一步一步操作, 全程鼠标")
        self._tutorial_next()

    def _tutorial_next(self):
        """推进到下一步: 高亮目标 + 气泡提示"""
        self._tutorial_step += 1
        if self._tutorial_step >= len(self.TUTORIAL_STEPS):
            self._tutorial_cleanup()
            self._log("📖 教程完成!")
            return
        kind, target, msg = self.TUTORIAL_STEPS[self._tutorial_step]

        if kind == "pipeline":
            widget = getattr(self, "btn_pipeline", None) or self.canvas   # 🗑 按钮已删 → 高亮画布
        elif kind in ("collect", "train", "validate", "integrate", "deploy", "infer"):
            # 6 环节引导: 高亮控制台面板内的环节按钮
            panel = getattr(self, "_pipeline_panel", None)
            if panel is not None and hasattr(panel, "_pipe_btns") and kind in panel._pipe_btns:
                widget = panel._pipe_btns[kind]
            else:
                widget = getattr(self, "btn_pipeline", None)  # 入口按钮已删 → None 时退到画布
        elif kind in ("btn_run", "btn_step", "btn_stop", "btn_save"):
            widget = getattr(self, {"btn_run": "btn_run", "btn_step": "btn_step",
                                    "btn_stop": "btn_stop", "btn_save": "btn_save"}[kind])
        else:  # done
            self._tutorial_show_bubble("🎉 完成!", msg)
            return

        if widget is None or not isinstance(widget, QWidget):   # 🗂 菜单项(QAction)不可高亮 → 退画布
            widget = self.canvas
        self._tutorial_highlight(widget)
        self._tutorial_show_bubble(f"📖 第{self._tutorial_step + 1}/{len(self.TUTORIAL_STEPS)}步", msg)

    def _tutorial_highlight(self, widget):
        """高亮目标控件: 记录原样式, 应用金色发光边框"""
        self._tutorial_cleanup_highlight()
        self._tutorial_hl = widget
        self._tutorial_orig_ss[id(widget)] = widget.styleSheet()
        self._tutorial_apply_border(widget, "#ffd700")
        self._tutorial_pulse_on = True
        self._tutorial_timer.start(400)

    def _tutorial_apply_border(self, widget, color):
        """从原样式备份重建 + 追加高亮边框规则。

        QSS 同选择器多规则 = 属性合并: 追加的 border 覆盖原 border,
        background/color/padding 等原规则完整保留 (不再 rsplit 逆向截断)。
        QToolButton 必须用 QToolButton 选择器 (它不是 QPushButton 子类,
        裸属性/无选择器规则会被 Qt 忽略 → 原样式损坏回退黑字)。
        """
        base = self._tutorial_orig_ss.get(id(widget), "")
        if isinstance(widget, QPushButton):
            widget.setStyleSheet(base + f" QPushButton {{ border:3px solid {color}; border-radius:6px; }}")
        elif isinstance(widget, QToolButton):
            widget.setStyleSheet(base + f" QToolButton {{ border:3px solid {color}; border-radius:4px; }}")
        else:
            widget.setStyleSheet(base + f" {{ border:3px solid {color}; }}")

    def _tutorial_pulse(self):
        """高亮脉冲闪烁 (金色 ↔ 青色)"""
        if self._tutorial_hl is None:
            return
        self._tutorial_pulse_on = not self._tutorial_pulse_on
        color = "#ffd700" if self._tutorial_pulse_on else "#00d4aa"
        self._tutorial_apply_border(self._tutorial_hl, color)

    def _tutorial_cleanup_highlight(self):
        """清除高亮, 恢复原样式"""
        if self._tutorial_timer.isActive():
            self._tutorial_timer.stop()
        if self._tutorial_hl is not None:
            orig = self._tutorial_orig_ss.get(id(self._tutorial_hl), "")
            self._tutorial_hl.setStyleSheet(orig)
            self._tutorial_hl = None

    def _tutorial_show_bubble(self, title, msg):
        """气泡提示: 用日志 + 状态栏显示 (轻量实现)"""
        self._log(f"{title}\n{msg}")

    def _tutorial_on_action(self, action):
        """用户执行了动作 → 检查是否匹配当前步骤, 匹配则推进"""
        if not self._tutorial_active:
            return
        # 任意环节完成 = 已掌握 → 直接结束教程 (清除高亮)
        kind, target, _ = self.TUTORIAL_STEPS[self._tutorial_step] if 0 <= self._tutorial_step < len(self.TUTORIAL_STEPS) else (None, None, None)
        matched = False
        if kind == "pipeline" and action == "pipeline":
            matched = True
        elif kind in ("collect", "train", "validate", "integrate", "deploy", "infer") and action == kind:
            matched = True
        if matched:
            self._tutorial_next()
        else:
            # 点错目标: 给出明确指引 (不静默)
            self._tutorial_hint_mismatch(action, kind)

    def _tutorial_finish_early(self):
        """用户提前完成关键操作(导出) → 结束教程, 清除高亮"""
        self._tutorial_cleanup()
        self._log("🎉 教程完成 · 高亮已清除, 可自由操作")

    def _tutorial_on_node_moved(self):
        """节点被拖动 → 推进教程 (node 步骤)"""
        if not self._tutorial_active:
            return
        if self._tutorial_step < len(self.TUTORIAL_STEPS) and self.TUTORIAL_STEPS[self._tutorial_step][0] == "node":
            self._tutorial_next()

    def _tutorial_hint_mismatch(self, action, expected_kind):
        """点错目标时给明确提示: 该点哪个高亮按钮"""
        kind_labels = {"pipeline": "快捷键 Ctrl+Alt+P 开的「🎯 数据闭环控制台」",
                       "collect": "控制台「① 采集」按钮(金色高亮)",
                       "train": "控制台「② 训练」按钮(金色高亮)",
                       "validate": "控制台「③ 验证」按钮(金色高亮)",
                       "integrate": "控制台「④ 集成」按钮(金色高亮)",
                       "deploy": "控制台「⑤ 部署」按钮(金色高亮)",
                       "infer": "控制台「⑥ 推理」按钮(金色高亮)"}
        target = kind_labels.get(expected_kind, "高亮的位置")
        self._log(f"❓ 不是这一步哦 — 请点击: {target}")
        # 自绘深色气泡 (替代 QToolTip: WSLg 下系统原生渲染黑字看不清)
        try:
            from PyQt5.QtCore import Qt as _Qt
            from PyQt5.QtCore import QUrl as _QUrl
            if self._tutorial_hl is not None and self._tutorial_hl.isVisible():
                pos = self._tutorial_hl.mapToGlobal(self._tutorial_hl.rect().center())
                self._show_bubble(pos, f"👆 请点击这里:\n{target}")
        except Exception:
            pass

    def _pal(self):
        """🎨 当前主题调色板 (light/dark)"""
        return THEMES.get(getattr(self, "_theme", _CUR_THEME), THEMES["light"])

    def switch_theme(self, name="light"):
        """🎨 风格切换 (light=浅色 Simulink/CANoe 风 · dark=原深色):
        重设全部控件 QSS + 画布背景 + 节点重绘 + 同步 Scope 图表主题"""
        global _CUR_THEME
        if name not in THEMES:
            name = "light"
        self._theme = name
        _CUR_THEME = name
        # 1) 全部控件 QSS: 浅↔深色值替换 (light值去重 — 同色多个 key 只保留首个 dark 值)
        seen = {}
        for k in THEMES["light"]:
            seen.setdefault(THEMES["light"][k], THEMES["dark"][k])
        pairs = list(seen.items()) + [("#dbe9ff", "#1a2230"),   # 按钮 hover 底色
                                       ("#1f2328", "#c9d1d9"),  # 🐛 2026-08-09: hover 文字色 (深色下黑字看不清)
                                       ("#24292f", "#c9d1d9"),  # 🐛 十版: 模块库按钮深灰字 → 浅字 (暗夜黑字看不清)
                                       ("#e9edf2", "#14181f")]  # 🐛 八版: 源码浅灰按钮底 → 深色 input 底 (暗夜无浅色按钮)
        # 🎨 2026-08-16 老倪: 画布按钮统一 — 彩色文字 → 黑, 金属渐变底
        from PyQt5.QtWidgets import QPushButton, QToolButton, QCheckBox, QRadioButton
        _BTN_T = (QPushButton, QToolButton, QCheckBox, QRadioButton)
        _BTN_TXT = [("#00d4aa", "#000000"), ("#58a6ff", "#000000"), ("#d29922", "#000000"),
                    ("#ff4444", "#000000"), ("#ffd700", "#000000"), ("#3fb950", "#000000"),
                    ("#a371f7", "#000000"), ("#f85149", "#000000"), ("#1f6feb", "#000000")]
        _METAL = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:0.45 #f2f2f2, stop:0.55 #e8e8e8, stop:1 #d9d9d9)"
        for wdg in [self] + self.findChildren(QWidget):
            # 🐛 2026-08-18 老倪: 终端固定暗底白字, 主题切换不覆盖 (灰色看不清)
            if wdg is getattr(self, "log_box", None):
                continue
            ss = wdg.styleSheet()
            if not ss:
                continue
            for lc, dc in pairs:
                ss = ss.replace(lc, dc) if name == "dark" else ss.replace(dc, lc)
            if name == "light" and isinstance(wdg, _BTN_T):
                for c, blk in _BTN_TXT:
                    ss = ss.replace(c, blk)
                ss = ss.replace("background:#e9edf2", f"background:{_METAL}")
                ss = ss.replace("background:#ffffff", f"background:{_METAL}")
                # 🐛 七版: 按钮文字全黑 (渐变/浅灰底配白字看不见)
                ss = ss.replace("color:#ffffff", "color:#000000")
                ss = ss.replace("color:#f0f0f0", "color:#000000")
            elif name == "dark" and isinstance(wdg, _BTN_T):
                # 🐛 八版: 金属渐变 → 还原深色按钮底 (浅→暗后渐变残留修复)
                #   深色下按钮底 = THEMES dark.input #14181f (pairs 里 #e9edf2→#14181f)
                import re as _re
                ss = ss.replace(f"background:{_METAL}", "background:#14181f")
                ss = _re.sub(r"background:qlineargradient\([^)]*\)", "background:#14181f", ss)
                # 渐变里的 #ffffff/#f2f2f2 等被深色替换规则误伤 → 还原坏值
                ss = ss.replace("#000000fff", "#ffffff").replace("#ddd33", "#e6edf3")
                ss = ss.replace("color:#000000", "color:#e6edf3")
            wdg.setStyleSheet(ss)
        # 2) 画布背景 + viewport 深色 (边缘/缩放间隙不露白) + 场景重绘
        pc = self._pal()
        self.canvas.setBackgroundBrush(QColor(pc["canvas"]))
        for wv, key in ((self.canvas.viewport(), "canvas"),
                        (self._mdi.viewport(), "bg2")):
            pal = wv.palette()
            pal.setColor(pal.Window, QColor(pc[key]))
            pal.setColor(pal.Base, QColor(pc[key]))
            wv.setPalette(pal)
            wv.setAutoFillBackground(True)
        self.canvas.viewport().update()
        self.canvas._scene.update()
        # 3) 同步 Scope 图表主题
        try:
            import simulink_scope as _sc
            _sc.CUR_THEME = name
        except Exception:
            pass
        self._log(f"🎨 风格已切换: {'浅色 · MATLAB Simulink/CANoe' if name == 'light' else '深色 · 原版'}")

    def _show_bubble(self, global_pos, text, ms=4000):
        """自绘深色气泡浮层 (无边框置顶, 深底白字)"""
        try:
            from PyQt5.QtWidgets import QLabel
            from PyQt5.QtCore import Qt as _Qt
            if getattr(self, "_bubble", None) is not None:
                try:
                    self._bubble.close()
                    self._bubble.deleteLater()
                except Exception:
                    pass
            bub = QLabel(text)
            bub.setWindowFlags(_Qt.ToolTip | _Qt.WindowStaysOnTopHint | _Qt.FramelessWindowHint)
            pal = self._pal()
            bub.setStyleSheet(f"QLabel {{ background:{pal['panel']}; color:{pal['text']}; border:1px solid #00d4aa;"
                              "border-radius:6px; padding:10px 14px; font-size:11pt; }")
            bub.adjustSize()
            x = global_pos.x() - bub.width() // 2
            y = global_pos.y() + 16
            bub.move(x, y)
            bub.show()
            bub.raise_()
            self._bubble = bub
            _oneshot(self, ms, lambda: self._close_bubble(bub))
        except Exception:
            pass

    def _close_bubble(self, bub):
        """定时关闭气泡 (只关自己, 防误关新气泡)"""
        try:
            if getattr(self, "_bubble", None) is bub:
                bub.close()
                bub.deleteLater()
                self._bubble = None
        except Exception:
            pass

    def _tutorial_cleanup(self):
        """退出教程: 清除高亮"""
        self._tutorial_active = False
        self._tutorial_cleanup_highlight()
        self._tutorial_step = -1

    # ── 工作流过滤 (对标 MathWorks 6 大分区导航) ──
    # (2026-08-06: 工作流过滤按钮行已删, _filter_library 随之移除 — 无 UI 入口不调用;
    #  LibraryPanel.set_filter 保留供内部使用)
    # ── 参考应用模板 (对标 MathWorks 参考应用列表) ──
    def load_reference_app_by_name(self, name):
        """按模板名加载参考应用 (模块库完整模型条目用)"""
        for item in REFERENCE_APPS:
            nm = item[0]
            if nm == name:
                nodes, links = item[1], item[2]
                layout = item[3] if len(item) > 3 else None
                self.load_reference_app(nm, nodes, links, layout=layout)
                return True
        self._log(f"❌ 找不到模板: {name}")
        return False

    def load_flow_file(self, path, confirm=True):
        """💾 加载保存的工作流 JSON (2026-08-09 老倪: 模块库总系统 → flows/system.json)
        解析 {format,nodes[],links[]} → 恢复节点+连线 (复用 add_node 建节点, 保留位置)
        🐛 2026-08-14 老倪: confirm=False (子系统展开/顶层切换直接加载, 不弹确认框 —
        用户点 Z700 子系统就是要进入, 弹框点否 → 误判'找不到画布')"""
        import os as _os
        if not _os.path.exists(path):
            self._log(f"❌ 工作流文件不存在: {path}")
            return False
        try:
            import json as _j
            flow = _j.load(open(path, encoding="utf-8"))
        except Exception as e:
            self._log(f"❌ 工作流 JSON 解析失败: {e}")
            return False
        nodes = flow.get("nodes", [])
        links = flow.get("links", [])
        if self.nodes and confirm:
            if not self._qmsg_yes("加载工作流", f"加载「{path}」将清空当前画布，继续？"):
                return None
        self.clear()
        # 🐛 2026-08-18: 加载期间挂起重绘 — VcXsrv 逐节点增量渲染 = 一闪一闪太卡;
        #   全部建完一次刷新 (加载完恢复 + update)
        try:
            self.canvas.setUpdatesEnabled(False)
        except Exception:
            pass
        old_sync = self._sync
        self._sync = lambda: None
        old_undo = getattr(self, "_suspend_undo", False)
        self._suspend_undo = True
        try:
            id_map = {}
            for spec in nodes:
                n = self.add_node(spec.get("type", "system"), spec.get("name", "?"),
                                  spec.get("x", 0), spec.get("y", 0), spec.get("params", {}))
                id_map[spec["id"]] = n["id"]
                # 🐛 2026-08-20 老倪: JSON 里的 inputs/outputs 端口声明必须恢复 —
                #   add_node 只建默认 in1/out1, 声明被丢弃 → 详情面板端口列表永远 in1/out1,
                #   与画布实际连线顺序不符 ("输入输出顺序乱"根因之一)。
                #   空列表也要显式生效 (如技能编排器无外部输入 in=[])。
                if isinstance(spec.get("inputs"), list):
                    n["inputs"] = [p if isinstance(p, dict) else {"id": p, "label": p, "dtype": "any"}
                                   for p in spec["inputs"]] if spec["inputs"] else []
                if isinstance(spec.get("outputs"), list):
                    n["outputs"] = [p if isinstance(p, dict) else {"id": p, "label": p, "dtype": "any"}
                                    for p in spec["outputs"]] if spec["outputs"] else []
                # 🐛 2026-08-15 老倪: w/h 只写 dict 不写 item → SimNodeItem 创建时已固定
                #   默认值 (w=150/h=50), JSON 里的 w/h 不生效 → 内部模块 UI 重叠。
                #   必须同步更新 item 几何 (paint 读 self.w/self.h)。
                # 🐛 2026-08-22 老倪"字大框小": JSON 固化 w=150/180 → 强制普通节点最小 240×84
                if spec.get("type") != "row_bg":
                    n["w"] = max(spec.get("w") or 0, DW)
                    n["h"] = max(spec.get("h") or 0, DH)
                else:
                    n["w"] = spec.get("w", DW)
                    n["h"] = spec.get("h", DH)
                _it = self._items.get(n["id"])
                if _it is not None:
                    _it.w = n["w"]
                    _it.h = n["h"]
                    _it.prepareGeometryChange()
                    _it.update()
            for spec in links:
                f = id_map.get(spec.get("f"))
                t = id_map.get(spec.get("t"))
                if f and t:
                    fi = self._items.get(f)
                    ti = self._items.get(t)
                    if fi and ti:
                        self.add_link(fi, ti, spec.get("label"))
                        # 🐛 2026-08-20 老倪: add_link 硬编码 f_port=out1/t_port=in1 —
                        #   JSON 里排好的端口顺序 (in1/in2/in3...) 加载后被覆盖成 in1,
                        #   详情面板与连线语义全乱 ("输入输出顺序乱"根因)。恢复 JSON 端口。
                        if spec.get("f_port") or spec.get("t_port"):
                            lk = self.links[-1]
                            if spec.get("f_port"):
                                lk["f_port"] = spec["f_port"]
                            if spec.get("t_port"):
                                lk["t_port"] = spec["t_port"]
            # 🐛 2026-08-22 老倪: 统一左移 row_bg, 模型名区固定 250px 宽 (不遮挡节点列)
            #   (状态空间/原子条件等 JSON 画布 row_bg x=-20, 节点 x=40~100 → 模型名区仅 112px 被节点盖住)
            try:
                _fns = [n for n in self.nodes if n.get("type") != "row_bg"]
                if _fns:
                    _minx = min(n.get("x", 0) for n in _fns)
                    for n in self.nodes:
                        if n.get("type") == "row_bg":
                            _oldx = n.get("x", 0)
                            _newx = _minx - 266
                            if _newx != _oldx:
                                n["x"] = _newx
                                n["w"] = n.get("w", 240) + (_oldx - _newx)  # 右界不变, 宽度左扩
                                _it = self._items.get(n["id"])
                                if _it is not None:
                                    _it.setPos(_newx, n.get("y", 0))
                                    _it.w = n["w"]
            except Exception:
                pass
            self._log(f"💾 已加载工作流: {path} ({len(nodes)}节点 {len(links)}连线)")
            self._flow_path = path  # 🐛 2026-08-19: 记录画布文件 — 模式开关写回持久化
            # ══ 🧮 2026-10-10 老倪「每次打开状态空间工程, 屏幕中心就是这个节点」══
            #   核心节点 (流形引擎) 自动居中; 两次触发: 立即 + 450ms (等页面 show/尺寸确定, 免得被后续 fit 覆盖)
            _cc = getattr(self, "chk_core_center", None)
            if _cc is None or _cc.isChecked():
                try:
                    QTimer.singleShot(0, self.center_on_core_node)
                    QTimer.singleShot(450, lambda: self.center_on_core_node(quiet=True))
                except Exception:
                    pass
        except Exception as e:
            self._log(f"⚠️ 工作流加载部分失败: {e}")
        finally:
            self._sync = old_sync
            self._suspend_undo = old_undo
            self._sync()
            # 🐛 2026-08-18: 恢复重绘 + 一次整体刷新 (防加载闪烁)
            try:
                self.canvas.setUpdatesEnabled(True)
            except Exception:
                pass
            self.canvas._scene.update()
        self._assign_veh5_ids()  # 🐛 2026-08-12 老倪: 画布节点 ID = VEH.5.顺序号
        # 📚 数据字典树刷新 (2026-08-12 老倪: 画布变化同步右侧 Model Tree)
        try:
            if getattr(self, "model_tree", None):
                self.model_tree.refresh()
        except Exception:
            pass
        # 📚 2026-10-09 老倪: 「所有节点都要与模块库同步」 — 画布载入后就地同步模块库
        try:
            self.refresh_library()
        except Exception:
            pass
        # 🧮 2026-10-11 老倪: 「已加载工程再点状态空间按钮, 屏幕闪烁了好几下, 不是同一个源头么? 不要闪烁」
        #   ⇒ 载入即记账: 画布现在显示的是**哪个文件、什么内容指纹**。再点按钮时据此判断"已在显示同一份"→ 不重建。
        try:
            self._loaded_src = os.path.abspath(path)
            self._loaded_src_md5 = self._src_md5(path)
            self._loaded_fp = self._canvas_fingerprint()
        except Exception:                                                        # noqa: BLE001
            pass
        return True

    def load_reference_app(self, name, node_specs, link_specs, layout=None):
        if self.nodes:
            if not self._qmsg_yes("加载参考应用", f"加载「{name}」将清空当前画布，继续？"):
                return
        self.clear()
        # ⚠️ 批量加载性能 (2026-08-05 实测): add_node 每次 _sync() 会 POST web 同步,
        # 13 节点模板 = 13 次串行网络请求 (web comfy mock 常挂 → 每个超时数秒) → 按钮卡死。
        # 加载期间禁用 _sync, 末尾统一同步一次。
        # ↩️ 加载期间也挂起撤销栈 (2026-08-07: 模板加载是整体操作, 不该逐节点入栈)
        old_sync = self._sync
        self._sync = lambda: None
        old_undo = getattr(self, "_suspend_undo", False)
        self._suspend_undo = True
        try:
            ids = []
            base_x, base_y = 120, 80
            # 🗂 多行展开布局 (2026-08-05): layout 是 [[节点名...]每行] 网格 —
            # 行 = 模型分支, 列 = 功能角色, 同名节点多行出现→垂直对齐(如 Action Head 共第5列);
            # 空串 = 占位跳过。无 layout → 传统单行横排 (兼容旧模板)。
            # ⚠️ 列距 200 (2026-08-07 老倪: 节点跑到显示区右侧太远 → 260 太宽, 10 列网格
            #    也放得下; specs 无 layout 位置的节点走保障单行会甩到 x=6000+, 必须补全 layout!)
            index_to_id = {}  # 🐛 2026-08-08 老倪: 定义索引→实际节点id (共享跳过导致 ids 错位 — SmolVLM2/SigLIP 没接)
            if layout:
                pos = {}
                for r, row in enumerate(layout):
                    for c, nm in enumerate(row):
                        if not nm:
                            continue  # 占位空串, 跳过
                        pos.setdefault(nm, []).append((base_x + c * 300, base_y + r * 260))
                used = set()
                for i, (ntype, nm, params) in enumerate(node_specs):
                    cands = pos.get(nm, [])
                    # 🧩 2026-08-08 老倪: 共享结构条件定义(无 · 后缀)已下放各模型行 — 跳过不创建 (保定义索引, edges 不引用)
                    if not cands and "结构条件" in nm and "·" not in nm:
                        continue
                    xy = next((p for p in cands if p not in used), None)
                    if xy is None:
                        xy = (base_x + i * 300, base_y)  # 保障单行
                    used.add(xy)
                    n = self.add_node(ntype, nm, xy[0], xy[1], params)
                    ids.append(n["id"])
                    index_to_id[i] = n["id"]
            else:
                for i, (ntype, nm, params) in enumerate(node_specs):
                    n = self.add_node(ntype, nm, base_x + i * 300, base_y, params)
                    ids.append(n["id"])
                    index_to_id[i] = n["id"]
            for fi, ti, *label in link_specs:
                fid, tid = index_to_id.get(fi), index_to_id.get(ti)
                if fid and tid:
                    self.add_link(self._items[fid], self._items[tid],
                                  label=label[0] if label else None)
        finally:
            self._sync = old_sync
            self._suspend_undo = old_undo
        self._sync()  # 一次同步到位
        self.canvas._scene.update()
        self._log(f"🗂 已加载参考应用: {name} ({len(ids)}节点 {len(link_specs)}连线) · 双击节点改参数")
        self._tutorial_on_action("ref")
        self._assign_veh5_ids()  # 🐛 2026-08-12 老倪: 画布节点 ID = VEH.5.顺序号 (布局排序)

    def _assign_veh5_ids(self):
        """simulink 画布节点 ID = VEH.5.顺序号 (2026-08-12 老倪: 按布局 y→x 排序, 悬停显示)
        模块库按钮仍用库编号; 画布节点用画布顺序号 — 与库按钮 ID 解耦"""
        try:
            funcs = [n for n in self.nodes if n.get("type") != "row_bg"]
            funcs.sort(key=lambda n: (n.get("y", 0), n.get("x", 0)))
            for i, n in enumerate(funcs, 1):
                n["nid"] = f"VEH.5.{i:03d}"
        except Exception:
            pass

    # ── 节点操作 ──
    def add_node_from_lib(self, payload, scene_pos):
        """📚 模块库拖拽落点建节点 (payload = {type,name,params,group}) → 返回新节点"""
        ntype = payload.get("type") or "model"
        name = payload.get("name") or "新节点"
        params = payload.get("params") or {}
        n = self.add_node(ntype, name, int(scene_pos.x() - 120), int(scene_pos.y() - 42), dict(params))
        try:
            self._log(f"🖱 从模块库拖入: {name}"
                      + (f"  (分组: {payload.get('group')})" if payload.get("group") else ""))
        except Exception:                                                         # noqa: BLE001
            pass
        return n

    def refresh_library(self, force=False):
        """📚 模块库 ↔ 画布 同步: 重读画布 JSON → 重建库面板 (老倪: 所有节点都要与模块库同步)

        库里 495 条按钮全重建要几百毫秒 → 用「画布节点名集合 + curation 文件 mtime」做签名,
        没变化就跳过重建 (只是载入画布时不必每次都重建)。
        """
        try:
            _rebuild_library_globals(list(getattr(self, "nodes", []) or []))
        except Exception as _e:                                                   # noqa: BLE001
            try:
                self._log(f"⚠️ 模块库重载失败(界面继续): {type(_e).__name__}: {_e}")
            except Exception:                                                     # noqa: BLE001
                pass
        try:
            import hashlib as _hl
            _names = "|".join(sorted(n.get("name", "") for n in self.nodes if n.get("type") != "row_bg"))
            _cp = _library_curation_path()
            _cm = os.path.getmtime(_cp) if os.path.exists(_cp) else 0
            _sig = _hl.md5(("%s#%s" % (_names, _cm)).encode("utf-8")).hexdigest()
        except Exception:                                                         # noqa: BLE001
            _sig = None
        lib = getattr(self, "library", None)
        if lib is None or not hasattr(lib, "_rebuild"):
            return
        if (not force) and _sig and _sig == getattr(self, "_lib_sig", None):
            return
        try:
            lib._rebuild()
            self._lib_sig = _sig
            self._log("📚 模块库已与画布同步 (共 %d 条)" % len(getattr(lib, "_lib_btns", {})))
        except Exception as _e:                                                   # noqa: BLE001
            self._log(f"⚠️ 模块库面板重建失败: {type(_e).__name__}: {_e}")

    def add_node_at_center(self, ntype, name, params=None):
        c = self.canvas.mapToScene(self.canvas.viewport().rect().center())
        n = self.add_node(ntype, name, int(c.x() - 120 + random.uniform(-30, 30)),
                          int(c.y() - 42 + random.uniform(-30, 30)), params)
        # 🧠 ACT-Meta 逐步搭建引导: 匹配当前步骤模块则推进
        self._act_build_on_add(name)
        return n

    def add_node(self, ntype, name, x, y, params=None):
        node = {
            "id": gen_id(),
            "type": ntype,
            "name": name,
            "x": int(x), "y": int(y), "w": DW,
            "icon": {"condition": "❖", "model": "◈", "action": "➤",
                     "system": "◉", "hardware": "▣", "switch": "🔀",
                     "train_gate": "☑", "mode_switch": "🔀", "row_bg": "▤", "pdf_report": "📄", "skill": "🧩", "scene": "🤖", "data": "📊",
                     "coord_overlay": "🧩"}[ntype],
            "color": COLORS[ntype],
            "params": params or {},
            "inputs": [{"id": "in1", "label": "in", "dtype": "any"}],
            "outputs": [{"id": "out1", "label": "out", "dtype": "any"}],
            "actions": [],
        }
        self.nodes.append(node)
        try:      # 🎨 2026-09-12: 新节点也按统一字号撑到不裁字
            autofit_node_width(node)
        except Exception:
            pass
        item = SimNodeItem(node, self)
        self._items[node["id"]] = item
        self.canvas._scene.addItem(item)
        self.canvas._scene.update()
        self._log(f"➕ 添加节点 [{NODE_TYPES[ntype]['cn']}] {name}")
        self._push_undo(("del_node", node["id"]))  # ↩️ 撤销: 删掉刚加的节点
        self._sync()
        return node

    def add_link(self, src_item, dst_item, label=None):
        src, dst = src_item.node, dst_item.node
        if src["id"] == dst["id"]:
            return
        # 防重复
        for lk in self.links:
            if lk["f"] == src["id"] and lk["t"] == dst["id"]:
                self._log("⚠️ 连线已存在")
                return
        link = {"id": link_id(), "f": src["id"], "t": dst["id"],
                "f_port": "out1", "t_port": "in1"}
        if label:
            link["label"] = label  # 🏷 数据流标签: 图像/状态/动作 (2026-08-05 老倪)
        self.links.append(link)
        self._draw_links()
        self._log(f"🔗 {src['name']} → {dst['name']}")
        self._push_undo(("del_link", link["id"]))  # ↩️ 撤销: 断开这条线
        self._sync()

    def delete_link(self, link):
        if link in self.links:
            import copy as _cp
            self._push_undo(("restore_link", _cp.deepcopy(link)))  # ↩️ 撤销: 恢复连线
            self.links.remove(link)
            self._draw_links()
            self._log("🗑 连线已删除")
            self._sync()

    def delete_selected(self):
        sel = [it for it in self._items.values() if it.isSelected()]
        if not sel:
            return
        ids = {it.node["id"] for it in sel}
        # ↩️ 撤销: 保存被删节点 + 关联连线 (深拷贝, 2026-08-07)
        import copy as _cp
        saved = []
        for it in sel:
            n = _cp.deepcopy(it.node)
            rel = [_cp.deepcopy(l) for l in self.links if l["f"] == n["id"] or l["t"] == n["id"]]
            saved.append((n, rel))
        self._push_undo(("restore_nodes", saved))
        for it in sel:
            self.canvas._scene.removeItem(it)
        self.nodes = [n for n in self.nodes if n["id"] not in ids]
        self.links = [l for l in self.links if l["f"] not in ids and l["t"] not in ids]
        self._items = {k: v for k, v in self._items.items() if k not in ids}
        self._draw_links()
        self._log(f"🗑 删除 {len(sel)} 个节点")
        self._sync()

    # ════════════════════════════════════════════════════════════════
    # ↩️ 撤销栈 (2026-08-07 老倪: 挪动背景/节点回不去上一步 → Ctrl+Z)
    # 记录用户交互操作: 移动 / 添加 / 删除 / 连线 / 断线; 模板加载挂起
    # ════════════════════════════════════════════════════════════════
    def _push_undo(self, entry):
        """入撤销栈 (限深 50)。模板加载/批量布局期间挂起 (_suspend_undo)"""
        if getattr(self, "_suspend_undo", False):
            return
        if not hasattr(self, "_undo_stack"):
            self._undo_stack = []
        self._undo_stack.append(entry)
        if len(self._undo_stack) > 50:
            self._undo_stack.pop(0)

    def undo(self):
        """↩️ Ctrl+Z 回退一步 (画布快捷键绑定; 无操作时日志提示)"""
        if not getattr(self, "_undo_stack", None):
            self._log("↩ 无操作可回退")
            return
        entry = self._undo_stack.pop()
        kind = entry[0]
        try:
            if kind == "move":  # 移动回退: setPos → itemChange 自动同步 node dict
                for nid, ox, oy in entry[1]:
                    it = self._items.get(nid)
                    if it is not None:
                        it.setPos(ox, oy)
                self._log(f"↩ 回退: 移动 {len(entry[1])} 个节点")
            elif kind == "del_node":  # 撤销"添加节点" → 删掉它
                self._remove_node(entry[1])
                self._log("↩ 回退: 撤销添加节点")
            elif kind == "restore_nodes":  # 撤销"删除节点" → 恢复节点+连线
                old = getattr(self, "_suspend_undo", False)
                self._suspend_undo = True
                try:
                    # ⚠️ add_node 生成新 id — 旧连线引用须重映射 (2026-08-07)
                    idmap = {}
                    for n, rel in entry[1]:
                        new = self.add_node(n["type"], n["name"], n["x"], n["y"], n.get("params"))
                        idmap[n["id"]] = new["id"]
                    for n, rel in entry[1]:
                        for lk in rel:
                            # ⚠️ 两端 id: 被删节点→新 id, 存活节点→原 id (2026-08-07 实测)
                            s = self._items.get(idmap.get(lk["f"], lk["f"]))
                            d = self._items.get(idmap.get(lk["t"], lk["t"]))
                            if s and d:
                                self.add_link(s, d, label=lk.get("label"))
                finally:
                    self._suspend_undo = old
                self._log(f"↩ 回退: 恢复 {len(entry[1])} 个被删节点")
            elif kind == "del_link":  # 撤销"连线" → 断开
                self.links = [l for l in self.links if l["id"] != entry[1]]
                self._draw_links()
                self._log("↩ 回退: 撤销连线")
            elif kind == "restore_link":  # 撤销"断线" → 恢复连线
                old = getattr(self, "_suspend_undo", False)
                self._suspend_undo = True
                try:
                    lk = entry[1]
                    s, d = self._items.get(lk["f"]), self._items.get(lk["t"])
                    if s and d:
                        self.add_link(s, d, label=lk.get("label"))
                finally:
                    self._suspend_undo = old
                self._log("↩ 回退: 恢复连线")
            else:
                self._log(f"↩ 未知撤销类型: {kind}")
                return
        except Exception as ex:
            self._log(f"❌ 回退失败: {ex}")
            return
        self._sync()
        self.canvas._scene.update()

    def _remove_node(self, nid):
        """内部: 移除单个节点 + 关联连线 (撤销添加用)"""
        it = self._items.pop(nid, None)
        if it is not None:
            self.canvas._scene.removeItem(it)
        self.nodes = [n for n in self.nodes if n["id"] != nid]
        self.links = [l for l in self.links if l["f"] != nid and l["t"] != nid]
        self._draw_links()

    def duplicate_selected(self):
        sel = [it for it in self._items.values() if it.isSelected()]
        for it in sel:
            n = it.node
            self.add_node(n["type"], n["name"] + " (副本)",
                          n["x"] + 40, n["y"] + 40, dict(n.get("params", {})))

    # ── 连线绘制 ──
    def _draw_links(self):
        for li in self._link_items:
            self.canvas._scene.removeItem(li)
        self._link_items = []
        # 📐 端口分布 (2026-08-07 老倪: LeWorldModel/Scope 长线被中间节点盖住 + 同端口
        #   线束重叠 → 按节点出入线数垂直分布端口 y, 每条线独立起点/终点)
        out_n, in_n = {}, {}
        for lk in self.links:
            out_n[lk["f"]] = out_n.get(lk["f"], 0) + 1
            in_n[lk["t"]] = in_n.get(lk["t"], 0) + 1
        out_done, in_done = {}, {}
        for lk in self.links:
            s, d = self._items.get(lk["f"]), self._items.get(lk["t"])
            if not (s and d):
                continue
            fo = out_done.get(lk["f"], 0)
            out_done[lk["f"]] = fo + 1
            ti = in_done.get(lk["t"], 0)
            in_done[lk["t"]] = ti + 1
            lk["_fo"], lk["_no"] = fo, out_n[lk["f"]]
            lk["_ti"], lk["_mi"] = ti, in_n[lk["t"]]
            item = SimLinkItem(lk, s, d, self)
            self._link_items.append(item)
            self.canvas._scene.addItem(item)
        # 🐛 2026-08-15 老倪: 连线动画惰性化 — 画布加载后按节点状态唤醒流动动画
        #   (原无条件 start(80) 每 80ms 全画布重绘 → VcXsrv 狂闪黑条)
        self._wake_flow_anim_all()

    def _wake_flow_anim_all(self):
        """批量唤醒/停止连线流动动画 (加载画布/仿真推进后调用)"""
        for li in self._link_items:
            try:
                li._wake_flow_anim()
            except Exception:
                pass

    # 🐛 2026-08-15 老倪: "屏幕还是闪烁" — 无 switch 画布 _switch_active 恒 True,
    #   运行后节点 success → 连线动画永不停 → 每 80ms 全画布重绘 (VcXsrv 狂闪)。
    #   运行结束/停止/清画布时显式停全部连线动画 (信号流静止)。
    def _stop_all_flows(self):
        for li in self._link_items:
            try:
                li.stop_all_flow()
            except Exception:
                pass

    def highlight_ss_links(self, module_name=None, direction=None):
        """🎯 状态空间变量监控 → 高亮对应连线 (2026-08-20 老倪: 变量↔连线对应)
        module_name = last_io 模块名 (如 '⚡ 前馈加速器'); direction = 'in'/'out'/None
        'in'  → 高亮进入该模块的连线 (输入流); 'out' → 高亮该模块出发的连线 (输出流)
        None(带模块名) → 高亮该模块所有连线; module_name=None → 清除全部高亮"""
        # name → 节点 id (id 加载时被重生成, 用稳定的 name 定位)
        target_id = None
        target_name = SS_MODULE_TO_NAME.get(module_name) if module_name else None
        if target_name:
            for n in self.nodes:
                if n.get("name") == target_name:
                    target_id = n.get("id")
                    break
        for li in getattr(self, "_link_items", []):
            hl = False
            try:
                f = li.link.get("f")
                t = li.link.get("t")
                if target_id and direction == "in":
                    hl = (t == target_id)
                elif target_id and direction == "out":
                    hl = (f == target_id)
                elif target_id:
                    hl = (f == target_id or t == target_id)
            except Exception:
                hl = False
            li._ss_hl = hl
            li.update()

    def _on_link_selected(self, link_item):
        """🎯 左键选中连线 (数据接口) → 解析该连线承载的数据流 → 联动右侧数据空间
        (2026-08-21 老倪: 左键=选择数据接口, 右侧高亮显示数据类型+数值)
        数值优先取 _sim_signals (点 ▶运行/单步仿真后), 未仿真则用 _simulate_output 生成默认类型描述。"""
        try:
            link = link_item.link
            src = link_item.src.node
            dst = link_item.dst.node
            src_id = src.get("id")
            # 数值: 已仿真 → 实际输出; 未仿真 → 默认类型描述 (不打印)
            val = self._sim_signals.get(src_id)
            if val is None:
                try:
                    val = self._simulate_output(src, {}) or "—"
                except Exception:
                    val = "—"
            info = {
                "label": link.get("label", ""),
                "src_name": src.get("name", "?"),
                "dst_name": dst.get("name", "?"),
                "src_type": src.get("type", "?"),
                "src_type_cn": NODE_TYPES.get(src.get("type", ""), {}).get("cn", src.get("type", "?")),
                "f_port": link.get("f_port", "out1"),
                "t_port": link.get("t_port", "in1"),
                "value": val,
                "simulated": src_id in self._sim_signals,
            }
            # 联动右侧数据字典 (数据空间)
            mt = getattr(self, "model_tree", None)
            if mt is not None and hasattr(mt, "show_link_data"):
                mt.show_link_data(info)
            # 高亮该连线 (金色加粗) — 先清其他连线的 _ss_hl 再点亮当前
            self.highlight_ss_links(None, None)
            try:
                link_item._ss_hl = True
                link_item.update()
            except Exception:
                pass
            self._log(f"🔗 选中连线: {info['src_name']} → {info['dst_name']}"
                      + (f" · [{info['label']}]" if info["label"] else "")
                      + f" · {info['value'][:70]}")
        except Exception:
            pass

    def on_node_moved(self, item):
        # ⚠️ 必须 prepareGeometryChange (2026-08-05 修复): 连线 boundingRect 随节点位置
        # 动态变化, 只 update() 时 QGraphicsView 渲染索引仍缓存旧矩形 → 节点移出旧矩形
        # 后连线不重绘=消失, 再移动碰回范围又出现. prepareGeometryChange 通知场景几何已变
        for li in self._link_items:
            li.prepareGeometryChange()
            li.update()
        self._tutorial_on_node_moved()

    def on_zoom(self, scale):
        self._log(f"🔍 {round(scale * 100)}%")

    # ── 仿真 (对标 Simulink Run/Step) ──
    def _tick(self):
        """定时器驱动连续仿真"""
        self.step_sim()
        if self._sim_t >= self._sim_t_end:
            self.stop_sim()

    def _compare_load_hint(self):
        """对比模板加载后的气泡引导: 高亮对比评估节点 + 气泡提示"""
        try:
            scope = next((n for n in self.nodes if "对比评估" in n.get("name", "")), None)
            if scope is not None:
                self._highlight_node(scope, ms=6000)
                it = self._items.get(scope["id"])
                if it is not None:
                    gp = self.canvas.mapToGlobal(
                        self.canvas.mapFromScene(it.sceneBoundingRect().center()))
                    self._show_bubble(gp, "👆 双击金色高亮「📊 对比评估 Scope (仿真)」→ 查看两Model Zoo图表\n"
                                         "(先点「▶ 运行」训练 ACT + SmolVLA)", ms=6000)
        except Exception:
            pass

    def open_compare5(self):
        """🔬 Model Zoo (2026-08-05 老倪: "ACT SmolVLA smolvla+lew VLA-Touch AWE 5个模型
        放到一起, 纵向对比" — 技术选型终极画布):
        加载「🔬 Model Zoo」模板 — 五条模型线同画布, 同构模块同列垂直对齐"""
        if self.nodes:
            if not self._qmsg_yes("🔬 Model Zoo",
                                  "将清空当前画布, 加载 Model Zoo?\\n\\n"
                                  "模块划分: ♻共用 (metaworld数据 / 对比评估Scope / 推理对比)\\n"
                                  "          五模型分支: ACT 7 + SmolVLA 4 + SmolVLA+LEW 5\\n"
                                  "                     + VLA-Touch 6 + AWE 6\\n"
                                  "🔬 五模型: ACT / SmolVLA / SmolVLA+LEW / VLA-Touch / AWE\\n"
                                  "同构模块同列: 视觉编码列 / 世界模型列 / ActionHead列 / 训练列\\n"
                                  "▶ 点「▶ 运行」→ 依次训练 5 模型 → 双击 Scope 看对比图表"):
                return
        self.clear()
        if not self.load_reference_app_by_name("🔬 Model Zoo"):
            self._qmsg_info("🔬 Model Zoo", "模板加载失败")
            return
        self._log("════ 🔬 Model Zoo (统一 metaworld 数据集 · 纵向对比) ════")
        self._log("📦 模块划分: ♻共用 3 (metaworld数据 / 对比评估Scope / 推理效果对比) + 五模型分支")
        self._log("🔬 ① ACT 7: ResNet18→Encoder→Decoder→ActionHead→Ensemble→训练 (无VAE确定性回归)")
        self._log("🔬 ② SmolVLA 4: SmolVLM2→DiT-B→ActionHead→训练 (扩散, 无世界模型)")
        self._log("🔬 ③ SmolVLA+LEW 5: SmolVLM2→DiT-B→LeWorldModel→ActionHead→训练 (扩散+世界模型)")
        self._log("🖐 ④ VLA-Touch 6: DINOv2→Marker→DiT-B base VLA→ActionHead→Interpolant→训练 (触觉增强)")
        self._log("🧿 ⑤ AWE 6: SigLIP视触觉编码→H-JEPA三层潜空间→zFlow世界引擎→未来决策交叉注意力→ActionHead→训练 (场景原生)")
        self._log("📍 同构模块同列垂直对齐: 视觉编码列 / 动作生成列 / 世界模型列 / ActionHead列 / 训练列")
        self._log("▶ 点「▶ 运行」→ 依次训练 5 模型 (各 50 步快速验证) → 双击「📊 对比评估 Scope (仿真)」看Model Zoo")
        # 🎨 8 行彩色背景 + 左侧大字模型名 (2026-08-07: YOLO 感知链独占首行 + 七模型;
        # 背景行从首行开始排, 否则 ACT 背景会盖在感知行上 → 背景与模型行错位)
        # n_cols=12 (2026-08-07 老倪: 训练右侧=仿真推理, 再右侧=仿真视频 — 12 列布局)
        self._draw_model_rows(["YOLO 3D", "ACT", "SmolVLA", "SmolVLA+LEW",
                               "VLA-Touch", "AWE", "MLP 蒸馏", "官方专家"], n_cols=12)
        _oneshot(self, 300, lambda: self._compare_load_hint())

    def open_z700_flow(self):
        """🚀 Z700 快捷打开 (2026-08-12 老倪): 一键加载 Z700 完整工程 —
        🎯YOLO感知链 → 🧠双脑+状态机 → ▶交付 (flows/dual_brain_peg_yolo.json)"""
        flow = os.path.join(self._repo_root(), "flows", "dual_brain_peg_yolo.json")
        if not os.path.exists(flow):
            self._log("⚠️ 缺 flows/dual_brain_peg_yolo.json — 先跑 tools/gui/gen_dual_brain_yolo_flow.py")
            self._qmsg_info("🚀 Z700", "缺 flows/dual_brain_peg_yolo.json\n\n先运行:\npython3 tools/gui/gen_dual_brain_yolo_flow.py")
            return
        if self.nodes:
            if not self._qmsg_yes("🚀 Z700",
                                  "将清空当前画布, 加载 Z700 完整工程?\n\n"
                                  "🎨 YOLO感知: 🎯YOLO 3D → 📐2D→3D解算 → 🔌State Adapter\n"
                                  "🎨 双脑: 39D obs → 左脑MLP → 右脑WM → 接触判定\n"
                                  "🎨 状态机: LeftRightPolicy → 接近→抓取→抬起→转移→插入→完成\n"
                                  "🎨 交付: ▶插拔视频 | 📄PDF报告\n"
                                  "感知源码: src/lerobot/policies/yolo_3d/"):
                return
        self._log("🚀 打开 Z700 完整工程 (YOLO感知链 → 双脑+状态机 → 交付)…")
        self.load_flow_file(flow)

    def open_middleware_node(self, node):
        """🧩 打开 node (2026-10-17 老倪: 「打开 node, 这是打开中间件的 node, 看输入输出」)

        落点 = src/lerobot/middleware/nodes/n_<节点id>.py, 停在 PORTS_IN 那一行:
        文件头就是工程连线(输入←上游 / 输出→下游)、话题名、实现绑定、compute(ctx) 代码。
        """
        # 🎯 2026-10-17 老倪「右键打开 node 没有进到 node 的代码」:
        #   若该节点不属于状态空间工程 (如 Z700 流程画的节点), 压根没有中间件模块
        #   ⇒ 必须**明确告诉你**, 而不是悄悄打开别的东西 (看起来就像"没生效")。
        try:
            import sys as _sm
            _r = self._repo_root()
            _sd = os.path.join(_r, "src")
            if _sd not in _sm.path:
                _sm.path.insert(0, _sd)
            from lerobot.middleware import resolve_open_target as _rotm        # noqa: PLC0415
            _tm = _rotm(node, root=_r)
            if _tm.get("kind") != "middleware-node":
                self._log("⚠️ 该节点没有中间件 node 模块 (不在状态空间工程 flows/state_space_obs.json 里)"
                          " → 打开的是它的实现源码; 要进 node 请用状态空间工程里的节点")
        except Exception:                                                       # noqa: BLE001
            pass
        self.open_in_vscode(node, target="node")

    def _mw_module_path(self, node):
        """节点 → 中间件模块文件路径: 文件名 = **一个英文单词** (与 spec.resolve_word 同一顺序)。

        🎯 2026-10-17 老倪「n_n1792213069066aaw.py 怎么能出现这个文件? 用英文的文件名, 改」
          ⇒ ① node_names.json 的 id → 单词  ② 同名节点复用同一单词
             ③ 名字里的英文词  ④ 中文关键词表 (_词汇)  ⑤ node<4位哈希>
             永远不会再出现 id 当文件名。
        """
        import re as _re2
        import json as _json2
        import hashlib as _hl
        _root = self._repo_root()
        _nd = os.path.join(_root, "src", "lerobot", "middleware", "nodes")
        _nid = str((node or {}).get("id") or "")
        _nm = str((node or {}).get("name") or "")
        _cfg = {}
        try:
            with open(os.path.join(_root, "src", "lerobot", "middleware", "node_names.json"),
                      encoding="utf-8") as _jf:
                _cfg = _json2.load(_jf) or {}
        except Exception:                                                       # noqa: BLE001
            _cfg = {}
        _w = str(_cfg.get(_nid) or "")                      # ①
        if not _w:                                          # ② 同名 → 复用工程里已登记的单词
            try:
                with open(os.path.join(_root, "flows", "state_space_obs.json"), encoding="utf-8") as _cf:
                    _flow = _json2.load(_cf)
                _key = _nm.strip()
                for _n in _flow.get("nodes") or []:
                    if str(_n.get("name") or "").strip() == _key and _cfg.get(_n.get("id")):
                        _w = str(_cfg[_n["id"]])
                        break
            except Exception:                                                   # noqa: BLE001
                pass
        if not _w:                                          # ③ 名字里的英文词
            _toks = [t for t in _re2.split(r"[^0-9a-zA-Z]+", _nm) if t]
            if _toks:
                _toks.sort(key=len, reverse=True)
                _w = _toks[0]
        if not _w:                                          # ④ 中文关键词表
            for _k, _v in (_cfg.get("_词汇") or {}).items():
                if _k in _nm:
                    _w = str(_v)
                    break
        if not _w:                                          # ⑤ 稳定英文保障
            _w = "node" + _hl.md5((_nid or _nm or "node").encode()).hexdigest()[:4]
        _p = os.path.join(_nd, "n_" + _w.strip().lower() + ".py")
        if os.path.isfile(_p):
            return _p
        if _nid and os.path.isdir(_nd):                     # 反查: 文件里 NODE_ID
            _needle = "NODE_ID = %r" % _nid
            for _fn in sorted(os.listdir(_nd)):
                if not (_fn.startswith("n_") and _fn.endswith(".py")):
                    continue
                try:
                    with open(os.path.join(_nd, _fn), encoding="utf-8", errors="ignore") as _ff:
                        if _needle in _ff.read(4000):
                            return os.path.join(_nd, _fn)
                except Exception:                                               # noqa: BLE001
                    continue
        return _p

    def _mw_write_module(self, node, path):
        """现场给一个画布节点写 node 模块 —— 不在 flows/*.json 里也要能「打开 node」。

        🎯 2026-10-17 老倪「不对, 没打开 node 中间件」: 只要节点有 id, 就必须有一个 node 文件可看,
          否则右键只能退回实现源码。端口直接取画布节点自己的 inputs/outputs。
        """
        try:
            _nid = str(node.get("id"))
            _name = str(node.get("name") or _nid)
            _ins = [str(q.get("id")) for q in (node.get("inputs") or []) if q.get("id")] or ["in1"]
            _outs = [str(q.get("id")) for q in (node.get("outputs") or []) if q.get("id")] or ["out1"]
            _impl = str((node.get("params") or {}).get("source") or "")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            L = []
            L.append('"""🧩 中间件节点 %s · %s' % (_nid, _name))
            L.append("")
            L.append("📌 控制台右键「打开 node」现场生成 (该节点不在 flows/state_space_obs.json 里,")
            L.append("   没走 tools/gen_middleware_nodes.py 的批量生成)。")
            L.append("")
            L.append("输入输出 = 画布节点自己的端口; 实现 = 节点 params.source。")
            L.append('"""')
            L.append("")
            L.append("NODE_ID = %r" % _nid)
            L.append("NODE_NAME = %r" % _name)
            L.append("IMPL = %r" % _impl)
            L.append("")
            L.append("PORTS_IN = %r" % (_ins,))
            L.append("PORTS_OUT = %r" % (_outs,))
            L.append("")
            L.append("")
            L.append("def compute(ctx):")
            L.append('    """一个节点一拍: 输入从总线取, 结果写回总线 (不伪造数值)。"""')
            L.append("    vals = {p: ctx.get(p) for p in PORTS_IN}")
            L.append("    if len(PORTS_OUT) == len(PORTS_IN):")
            L.append("        return {o: vals.get(i) for o, i in zip(PORTS_OUT, PORTS_IN)}")
            L.append("    return {p: None for p in PORTS_OUT}")
            with open(path, "w", encoding="utf-8") as _f:
                _f.write("\n".join(L) + "\n")
            return True
        except Exception as _e_w:                                               # noqa: BLE001
            try:
                self._log("⚠️ 现场生成 node 模块失败: %s: %s" % (type(_e_w).__name__, _e_w))
            except Exception:                                                   # noqa: BLE001
                pass
            return False

    def open_node_source(self, node):
        """📂 打开源代码 (2026-10-17 老倪: 「保留和修改 打开源代码, 这是直接打开模块的源代码」)

        落点 = 该节点绑定的**真实实现** (params.source 或注册表符号), VSCode 停在符号行。
        与「打开 node」分工: 源代码=实现, 打开 node=中间件节点(输入输出)。
        解析不到实现时才退回老链路 (WSL explorer / SourceViewDialog)。"""
        try:
            _root0 = self._repo_root()
            import sys as _s3
            _src_dir0 = os.path.join(_root0, "src")
            if _src_dir0 not in _s3.path:
                _s3.path.insert(0, _src_dir0)
            from lerobot.middleware import resolve_open_target as _rot0         # noqa: PLC0415
            _t0 = _rot0(node, root=_root0)
            if _t0.get("impl_path"):
                self.open_in_vscode(node, target="impl")
                return
        except Exception:                                                       # noqa: BLE001
            pass
        src = node.get("params", {}).get("source", "")
        if not src:
            self._log("⚠️ 该节点无源码映射 (params.source 为空) — 仅状态空间/双脑等带源码的节点可打开")
            self._qmsg_info("打开源代码",
                            "该节点未配置源码映射 (params.source)。\n\n"
                            "带源码的节点: 🧮状态空间画布全部节点 / YOLO感知链 / 双脑等。")
            return
        path = os.path.join(self._repo_root(), src)
        if not os.path.exists(path):
            # 🐛 2026-08-30 老倪: source 是数据源标识 (metaworld/orin) 不是代码路径时,
            # 报\"文件不存在\"误导 — 先查 node_logic 映射, 有则提示真实逻辑位置
            self._log(f"⚠️ 源码不存在: {path}")
            try:
                from node_logic import match_node, get_node_location, NODE_LOGIC
                key = match_node(node.get("name", ""))
                loc_path, loc_line, _ = get_node_location(key) if key else (None, None, False)
                if loc_path:
                    # 🆕 2026-08-30 老倪: 「打开源代码」直接 VSCode 打开运行逻辑
                    # (原只弹提示框 → 老倪反馈 VSCode 里源代码是空的, 要看到实际源码)
                    self._log(f"📂 无独立源码文件 → VSCode 打开运行逻辑: "
                              f"{loc_path}:{loc_line or 1} (函数 {NODE_LOGIC[key]['fn'].__name__}())")
                    self.open_in_vscode(node)
                    return
            except Exception:
                pass
            self._qmsg_info("打开源代码", f"源码文件不存在:\n{path}")
            return
        import shutil
        # 🆕 环境自适应: 有 Windows 通道 (WSL 老家 /mnt/c + explorer.exe) → explorer 打开;
        # 无通道 (纯 Docker Desktop 容器) → 弹窗查看 (2026-08-18 老倪)
        if os.path.isdir("/mnt/c") and shutil.which("explorer.exe"):
            import subprocess as _sp
            # 🐛 2026-08-12 老倪: 复制目标必须 WSL 路径 (/mnt/c/...), Windows 路径 "C:\\..." 
            # 在 Linux 是相对路径 → 复制到错误位置 → 右键无法打开
            _name = os.path.basename(src.rstrip("/\\"))
            dst_mnt = os.path.join("/mnt/c/zmax_src_view", _name)   # shutil 复制用 (WSL)
            dst_win = os.path.join(r"C:\zmax_src_view", _name).replace("/", "\\")  # explorer 用
            try:
                if os.path.isdir(path):
                    if os.path.exists(dst_mnt):
                        shutil.rmtree(dst_mnt)
                    shutil.copytree(path, dst_mnt, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                else:
                    os.makedirs(os.path.dirname(dst_mnt), exist_ok=True)
                    shutil.copy2(path, dst_mnt)
                # 🐛 2026-08-12 老倪: cmd start 打开目录/.py 静默失败 → explorer.exe
                _sp.Popen(["explorer.exe", dst_win], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
                self._log(f"📂 已打开源码: {dst_win} ({src})")
            except Exception as e:
                self._log(f"⚠️ 打开源码失败: {e}")
            return
        # 🖥 2026-10-28 老倪: 「每个节点右键打开源代码(模块实现), 要打开源代码在 vscode 里的位置;
        #    你现在是用自己的编辑器打开的, UI 不好 ⇒ 切换成用 VSCode 直接打开」
        # 老实现: 无 /mnt/c 通道(纯 Linux 工位机) ⇒ 落到 SourceViewDialog 弹窗自己渲染。
        # 现在: 一律先投 VSCode (`code -r -g <绝对路径>:<行号>` 复用已开窗口); VSCode 不可用才回退弹窗。
        _line = 1
        try:
            from lerobot.engineering import sourceview as _sv
            from lerobot.engineering import registry as _rg
            _k = _rg.match_node(node.get("name", ""))
            if _k:
                _p, _l, _ = _sv.get_node_location(_k)
                if _p and os.path.abspath(_p) == os.path.abspath(path):
                    _line = int(_l or 1)
        except Exception:                                                   # noqa: BLE001
            pass
        if self._open_path_in_vscode(path, _line):
            self._log(f"📂 已用 VSCode 打开源码: {path}:{_line}  ({src})")
            return
        # 保障: 弹窗查看 (VSCode 没装 / PATH 无 code)
        try:
            from node_logic_dialog import SourceViewDialog
            dlg = SourceViewDialog(path, src, parent=self)
            # 🐛 2026-08-18: exec_ 模态在 VcXsrv 下 = 黑屏 + 嵌套事件循环 timer 异常 (崩溃源);
            # 统一 _show_nonmodal (与全部对话框一致)
            self._show_nonmodal(dlg)
            self._popup_on_main_screen(dlg)   # 🎯 show 之后定位
            self._log(f"📂 已打开源码弹窗(无 VSCode): {path}")
        except Exception as e:
            self._log(f"⚠️ 打开源码弹窗失败: {e}")

    def _open_path_in_vscode(self, path: str, line: int = 1) -> bool:
        """🖥 用 VSCode 打开文件并定位到行 (复用已开窗口)。成功返回 True。

        口径: `code -r -g <绝对路径>:<行号>` —— -r 复用当前窗口, -g 跳到行列。
        本机实测可用 (2026-10-27: `code --reuse-window --goto ...:13894` 状态栏 = Ln 13894)。
        """
        import shutil as _sh
        import subprocess as _sp
        if not os.path.exists(path):
            return False
        code = _sh.which("code") or next(
            (p for p in ("/usr/bin/code", "/usr/local/bin/code", "/snap/bin/code",
                         "/usr/share/code/bin/code") if os.path.exists(p)), None)
        if not code:
            return False
        try:
            _sp.Popen([code, "-r", "-g", "%s:%d" % (os.path.abspath(path), max(1, int(line or 1)))],
                      stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,
                      start_new_session=True)
            return True
        except Exception as e:                                              # noqa: BLE001
            self._log(f"⚠️ VSCode 调用失败: {e}")
            return False

    def open_solution_web(self):
        """🌐 方案介绍 (2026-08-12 老倪: 画板直达方案介绍分页 — 不干扰主页)
        🐛 WSL 无 xdg-open → QDesktopServices 找不到浏览器 → cmd.exe start;
        🐛 2026-08-12: cwd 必须 Windows 目录 — WSL 当前目录是 UNC, cmd start 静默失败"""
        import subprocess as _sp
        # 2026-11-12 老倪「全删云端出口」: 方案介绍页原托管在云端 datadrive.world/solution.html, 云端已删除。
        #   本地仓库没有这份页面 ⇒ 不再打开死链, 如实说明 (画板上的节点保留, 点了给明确说法)。
        for _p in (os.path.join(self._repo_root(), "docs", "solution.html"),
                   os.path.join(self._repo_root(), "docs", "solution.md")):
            if os.path.isfile(_p):
                try:
                    _sp.Popen(["cmd.exe", "/c", "start", "", _p], stdout=_sp.DEVNULL,
                              stderr=_sp.DEVNULL, cwd="/mnt/c/Windows")
                    self._log(f"🌐 打开本地方案介绍: {_p}")
                    return
                except Exception:
                    pass
        self._log("🌐 方案介绍页已随云端出口一起删除 (datadrive.world 已下线, 本地仓库无副本)")

    def open_vlatouch(self):
        """🖐 VLA-Touch 触觉对比 (2026-08-05 老倪: 参考 VLA-Touch 项目, 4060 精简):
        加载「🖐 VLA-Touch 触觉对比」模板 — base VLA 冻结只训 Interpolant 触觉控制器"""
        if self.nodes:
            if not self._qmsg_yes("🖐 VLA-Touch 触觉对比",
                                  "将清空当前画布, 加载 VLA-Touch 触觉对比?\\n\\n"
                                  "模块划分: ♻共用2 (metaworld数据 / 对比评估Scope) + VLA-Touch 6\\n"
                                  "🖐 VLA-Touch: DINOv2视觉 + Marker触觉 + DiT-B base VLA(冻结)\\n"
                                  "            + Interpolant 触觉控制器 (唯一训练模块)\\n"
                                  "▶ 点「▶ 运行」→ 训练控制器 → 双击 Scope 看对比图表"):
                return
        self.clear()
        if not self.load_reference_app_by_name("🖐 VLA-Touch 触觉对比"):
            self._qmsg_info("🖐 VLA-Touch 触觉对比", "模板加载失败")
            return
        self._log("════ 🖐 VLA-Touch 触觉对比 (4060 精简) ════")
        self._log("📦 模块划分: ♻共用 2 (metaworld数据 / 对比评估Scope) + VLA-Touch 6")
        self._log("🖐 官方 Manipulation 层: base VLA π(a|s,I) 生成动作 → Interpolant π_I(â|s,a,m) 用触觉精炼")
        self._log("🔧 4060 精简: DINOv2-small 冻结 + Marker 触觉跟踪 + DiT-B base VLA 冻结 + Interpolant 控制器 (唯一训练)")
        self._log("▶ 点「▶ 运行」→ 训练控制器 (50步快速验证) → 双击「📊 对比评估 Scope (仿真)」看对比")

    def open_awe(self):
        """🧿 AWE 场景原生对比 (2026-08-05 老倪: 它石 AWE 3.5/OmniVTA 架构):
        加载「🧿 AWE 场景原生对比」模板 — SigLIP 视触觉编码 + H-JEPA 三层潜空间 + zFlow GRU 世界引擎"""
        if self.nodes:
            if not self._qmsg_yes("🧿 AWE 场景原生对比",
                                  "将清空当前画布, 加载 AWE 场景原生对比?\\n\\n"
                                  "模块划分: ♻共用2 (metaworld数据 / 对比评估Scope) + AWE 6\\n"
                                  "🧿 AWE: SigLIP视触觉编码 + H-JEPA三层潜空间(z₁/z₂/z₃)\\n"
                                  "        + zFlow GRU 世界引擎 + 未来决策交叉注意力\\n"
                                  "▶ 点「▶ 运行」→ 训练 → 双击 Scope 看对比图表"):
                return
        self.clear()
        if not self.load_reference_app_by_name("🧿 AWE 场景原生对比"):
            self._qmsg_info("🧿 AWE 场景原生对比", "模板加载失败")
            return
        self._log("════ 🧿 AWE 场景原生对比 (它石架构 · 4060 精简) ════")
        self._log("📦 模块划分: ♻共用 2 (metaworld数据 / 对比评估Scope) + AWE 6")
        self._log("🧿 场景原生: SigLIP视触觉编码 (视觉+力觉+触觉原生融合) + H-JEPA 三层潜空间 (z₁空间/z₂物体/z₃语义) + zFlow GRU 世界引擎 + 未来决策交叉注意力")
        self._log("▶ 点「▶ 运行」→ 训练 (50步快速验证) → 双击「📊 对比评估 Scope (仿真)」看对比")

    def open_topsys(self):
        """🎛 顶层总系统 (2026-08-05 老倪: Simulink 子系统语义):
        加载 3 节点顶层 (数据→总系统块→评估Scope), 双击总系统块展开内部三条训练线"""
        if self.nodes:
            if not self._qmsg_yes("🎛 顶层总系统",
                                  "将清空当前画布, 加载顶层总系统?\n\n"
                                  "顶层: 📦metaworld数据 → 🔬总系统块 → 📊评估Scope\n"
                                  "双击总系统块 → 展开 ACT / SmolVLA / SmolVLA+LEW 三条训练线\n"
                                  "⬅ 在子系统内点「⬅ 返回总系统」恢复顶层"):
                return
        self.clear()
        if not self.load_reference_app_by_name("🎛 顶层总系统"):
            self._qmsg_info("🎛 顶层总系统", "模板加载失败")
            return
        self._log("════ 🎛 顶层总系统 (Simulink Subsystem) ════")
        self._log("顶层: 📦metaworld数据 → 🔬总系统块 → 📊对比评估Scope")
        self._log("双击「🔬 总系统」块 → 展开内部「🔬 Model Zoo」七模型训练线")
        self._log("⬅ 在子系统内点工具栏「⬅ 返回总系统」恢复顶层")
        _oneshot(self, 300, lambda: self._topsys_hint())

    def _topsys_hint(self):
        """顶层总系统加载后气泡引导: 高亮总系统块提示双击展开"""
        try:
            sys_node = next((n for n in self.nodes if n.get("params", {}).get("subsystem")), None)
            if sys_node is not None:
                self._highlight_node(sys_node, ms=6000)
                it = self._items.get(sys_node["id"])
                if it is not None:
                    gp = self.canvas.mapToGlobal(
                        self.canvas.mapFromScene(it.sceneBoundingRect().center()))
                    self._show_bubble(gp, "👆 双击金色高亮「🔬 总系统」\n"
                                         "→ 展开 ACT / SmolVLA / SmolVLA+LEW 三条训练线", ms=6000)
        except Exception:
            pass

    # 🗂 2026-10-09 老倪: 「这些不常用的按钮迁移到菜单栏里面」—— 单一唯一依据:
    #   (key, 菜单文字, 快捷键, 悬停说明, 前一条分割线) · studio 按本表建菜单, 本模块 attach 接管
    CANVAS_MENU = [
        ("save_canvas", "💾 另存为 JSON…", "Ctrl+Shift+S",
         "把当前画布 (节点位置/连线/参数) 存成 JSON 文件 — 分享/备份/回滚都用它", False),
        # 🔴 2026-10-09 快捷键去重: 原来也是 Ctrl+Shift+O, 和「文件→📂 加载工程文件…」撞车
        #   → Qt 报 "Ambiguous shortcut overload" 且两个快捷键**都不会触发** (实测). 改 Ctrl+Shift+L
        ("load_canvas", "📂 加载 JSON…", "Ctrl+Shift+L",
         "从 JSON 文件加载画布 (恢复节点位置与连线)", False),
        ("save_model", "💾 保存模型 (固化 ckpt)", "",
         "把当前已训练模型固化为「已保存模型」→ models/saved/, 推理服务下次可直接选", True),
        ("record", "🔴 开始录制", "Ctrl+Shift+R",
         "录屏: 定时截取本窗口 (画布+终端+模型结果), 全程记录工具链", True),
        ("stop_rec", "⏹ 停止录制", "",
         "停止录屏 → ffmpeg 合成 MP4 (2fps 采集, 总长<1 分钟)", False),
        # 🔴 同上: Ctrl+Shift+F 和「视图→🖥 窗口适配屏幕」撞车 → 改 Ctrl+Alt+F
        ("float", "⛶ 浮动画布 (独立窗口)", "Ctrl+Alt+F",
         "画布独立成可最大化窗口 (关闭自动还原回主窗口)", True),
        # 🧭 2026-10-10 老倪「3D 视图按钮找回来」: 除工具栏常驻外, 菜单里也给固定入口
        #   (工具栏在窄屏会被压掉, 菜单永远点得到) — 与工具栏 btn_ss_3d 同一个方法
        ("ss_3d", "🧭 3D场景 (场景可视化 + 编辑)", "Ctrl+Shift+D",
         "Apollo 风格 3D 分层视图: 同一 3D 空间叠加所有处理层"
         " (YOLO 检测框/末端轨迹/前馈 u_ff/融合指令 u/限幅 u_sat/状态估计/接触), 每层可开关;"
         " 视图内可直接管理/编辑 3D 场景 (对象列出·选中编辑·显隐·新增, 写库走 scene_edit.py 单一写路径)", True),
        # 🗂 2026-10-11 老倪: 「删除 Z700 按钮」+「增加 实时监控 按钮, 打开独立功能页」
        #   +「状态空间也改成打开独立的功能页面」⇒ 工具栏撤下的能力在这里保留固定入口 (窄屏也点得到)
        ("monitor", "📈 实时监控 (独立功能页)", "Ctrl+Shift+M",
         "打开独立功能页的实时监控 (信号分析页): 首屏只显示 3D 场景数据, "
         "➕可加任意话题 (Orin ROS2 / 数据空间 DDS / 本机真值流); 🕒 竖线 = 3D 播放进度, "
         "📌 可打标记; 已有窗口则只置顶", False),
        ("z700", "🚀 Z700 完整工程", "",
         "Z700 完整工程: 🎯YOLO感知链 → 🧠双脑+状态机 → ▶交付 "
         "(flows/dual_brain_peg_yolo.json, 感知源码 src/lerobot/policies/yolo_3d/)", False),
    ]

    def attach_canvas_actions(self, acts):
        """🗂 接管 studio 建好的菜单项 (画布工具栏 6 个不常用按钮的替身)。

        属性名沿用 btn_save / btn_load / btn_save_model / btn_record / btn_stop_rec / btn_float
        ⇒ 既有代码 (录制状态机 setText/setEnabled、气泡定位) 零改动。"""
        for key, attr in (("save_canvas", "btn_save"), ("load_canvas", "btn_load"),
                          ("save_model", "btn_save_model"), ("record", "btn_record"),
                          ("stop_rec", "btn_stop_rec"), ("float", "btn_float")):
            a = (acts or {}).get(key)
            if a is None:
                continue
            setattr(self, attr, a)
            a.setEnabled(True)
        sr = getattr(self, "btn_stop_rec", None)
        if sr is not None:
            sr.setEnabled(False)          # 没在录 → 停止项不可点
        # 🧭 2026-10-10: 「3D 视图」菜单项 ≠ 按钮替身 (工具栏常驻按钮不能被子菜单 QAction 顶掉)
        #   ⇒ 只把菜单项的 triggered 接到既有按钮的 click (同一个方法, 单一实现)
        a3 = (acts or {}).get("ss_3d")
        _b3 = getattr(self, "btn_ss_3d", None)
        if a3 is not None and _b3 is not None:
            try:
                a3.setEnabled(True)
                a3.triggered.connect(lambda _=False: _b3.click())
            except Exception:
                pass
        return {"ok": True, "n": len(acts or {})}

    def _action_anchor(self, act):
        """QAction 没有 rect() → 拿它所在菜单栏的位置做气泡锚点; 拿不到就用本窗口中心"""
        try:
            for w in act.associatedWidgets():
                if w.isVisible() and w.rect().isValid():
                    return w.mapToGlobal(w.rect().center())
        except Exception:
            pass
        return self.mapToGlobal(self.rect().center())

    def toggle_float_canvas(self):
        """⛶ 浮动画布: 画布从 MDI 子窗口取出 → 独立可最大化窗口 (非模态, 日志栏仍可见)
        再点按钮或关闭浮动窗口 → 自动还原回 MDI"""
        dlg = getattr(self, "_float_dlg", None)
        if dlg is not None and dlg.isVisible():
            dlg.close()  # closeEvent → _restore_canvas
            return
        mdi = getattr(self, "_mdi", None)
        if mdi is not None:
            win = getattr(self, "_canvas_win", None)
            if win is None or win not in mdi.subWindowList():
                return
            mdi.removeSubWindow(win)  # 从 MDI 移除 (canvas 仍在 subwin 内, 不销毁)
            win.hide()
        # FloatingCanvasDialog 构造时 lay.addWidget(canvas) 自动 reparent
        dlg = FloatingCanvasDialog(self, self.canvas, self.window())
        self._float_dlg = dlg
        dlg.show()  # 非模态: 主窗口日志/按钮仍可操作
        self._log("⛶ 画布已浮动 — 拖标题栏移动 · 拖边缩放 · 点最大化看全图; 关闭浮动窗口自动还原")

    def _restore_canvas(self):
        """浮动窗口关闭 → 画布还原回主窗口 MDI 子窗口"""
        mdi = getattr(self, "_mdi", None)
        if mdi is None:
            self._float_dlg = None
            return
        old = getattr(self, "_canvas_win", None)
        if old is not None:
            old.deleteLater()  # 旧空子窗口清理 (canvas 已 reparent, 不受影响)
        self._canvas_win = QMdiSubWindow()
        self._canvas_win.setWidget(self.canvas)  # 自动 reparent 回 MDI 子窗口
        # 🖥 2026-08-06: 与主窗口创建一致 — 去掉标题栏按钮 + 铺满 MDI (修复:
        # 浮动关闭后还原 show() 只有 920x620 → 露灰色背景)
        self._canvas_win.setWindowFlags(
            self._canvas_win.windowFlags()
            & ~Qt.WindowMinimizeButtonHint & ~Qt.WindowMaximizeButtonHint
            & ~Qt.WindowCloseButtonHint)
        self._canvas_win.setWindowTitle("画布")
        self._canvas_win.resize(920, 620)
        self._mdi.addSubWindow(self._canvas_win)
        self._canvas_win.showMaximized()  # 铺满 MDI, 不露背景
        self._mdi.setActiveSubWindow(self._canvas_win)
        self._log("⛶ 画布已还原回主窗口 (铺满)")
        self._float_dlg = None

    # (2026-08-06 老倪: 「🪟 画布窗口」按钮+show_canvas_win 方法删除 — 画布子窗口
    #  已不可最小化/关闭, 恢复逻辑无存在必要)

    # ── 🎛 Simulink 子系统 (2026-08-05 老倪: "顶层系统用一个模块表示, 双击打开看到三条线") ──
    def _open_subsystem(self, node):
        """双击子系统节点: 保存当前顶层 flow → 加载子系统内部模板"""
        sub_name = node.get("params", {}).get("subsystem", "")
        if not sub_name:
            return
        # 保存顶层 flow (含节点位置) 到子系统栈, 供「⬅ 返回」恢复
        top_flow = {"format": "zmax-simulink", "version": "1.0", "name": node.get("name", "top"),
                    "sim": {"dt": self._sim_dt, "t_end": self._sim_t_end, "solver": "fixed-step"},
                    "nodes": self.nodes, "links": self.links}
        if not hasattr(self, "_subsystem_stack"):
            self._subsystem_stack = []
        self._subsystem_stack.append(top_flow)
        # 加载子系统内部模板 (三Model Zoo: 三条并行训练线)
        # 🐛 2026-08-14 老倪: Z700 子系统 → 加载 Z700 画布文件 (前馈PD顶层→Z700底层层级)
        if node.get("params", {}).get("z700_subsystem"):
            z700_flow = os.path.join(self._repo_root(), "flows", "dual_brain_peg_yolo.json")
            if not os.path.exists(z700_flow) or not self.load_flow_file(z700_flow, confirm=False):
                self._subsystem_stack.pop()
                self._log(f"❌ Z700 画布加载失败: {z700_flow} (exists={os.path.exists(z700_flow)}, repo={self._repo_root()})")
                self._qmsg_info("🎛 子系统", "找不到 Z700 画布: dual_brain_peg_yolo.json")
                return
            self._subsystem_active = True
            self._update_back_btn()
            self._log("🔬 已进入 Z700 子系统 — YOLO感知链 → 双脑+状态机 → 交付 (前馈PD=顶层)")
            self._log("   ⬅ 完成后点工具栏「⬅ 返回总系统」恢复前馈 PD 顶层")
            return
        if not self.load_reference_app_by_name(sub_name):
            self._subsystem_stack.pop()
            self._qmsg_info("🎛 子系统", f"找不到子系统模板: {sub_name}")
            return
        self._subsystem_active = True
        self._update_back_btn()
        self._log(f"🎛 已进入子系统「{sub_name}」— ACT / SmolVLA / SmolVLA+LEW 三条并行训练线")
        self._log("   ▶ 点「▶ 运行」依次训练三模型 → 双击「📊 对比评估 Scope (仿真)」出对比图表")
        self._log("   ⬅ 完成后点工具栏「⬅ 返回总系统」恢复顶层")
        _oneshot(self, 300, lambda: self._compare_load_hint())

    def back_to_subsystem(self):
        """⬅ 返回上一层: 恢复子系统栈顶的 flow"""
        if not getattr(self, "_subsystem_stack", None):
            self._log("已在顶层, 无上级系统")
            return
        top_flow = self._subsystem_stack.pop()
        self.load_flow(top_flow)
        if not self._subsystem_stack:
            self._subsystem_active = False
        self._update_back_btn()
        self._log(f"⬅ 已返回: {top_flow.get('name', '总系统')} ({len(top_flow.get('nodes', []))}节点)")

    def _update_back_btn(self):
        """子系统返回按钮显隐: 在子系统内才显示"""
        btn = getattr(self, "btn_back", None)
        if btn is None:
            return
        btn.setVisible(bool(getattr(self, "_subsystem_stack", None)))

    # ── 🎥 录屏 (2026-08-05 老倪: 训练→推理→部署全程录制, 可加速, 总长<1分钟) ──
    def start_recording(self):
        """🔴 录制: QTimer 定时 grab 整窗 (画布+终端+模型结果) → 存 JPG 序列
        2026-08-05 反馈修复: 加醒目录制中指示 (按钮变「⏺ 录制中…」红色呼吸闪烁),
        用户点录制要有明确视觉反馈"""
        if getattr(self, "_rec_timer", None) and self._rec_timer.isActive():
            return
        root = self._repo_root()
        self._rec_dir = os.path.join(root, "reports", f"screenrec_{time.strftime('%Y%m%d_%H%M%S')}")
        os.makedirs(self._rec_dir, exist_ok=True)
        self._rec_idx = 0
        self._rec_start = time.time()
        self._rec_timer = _tq(self)
        self._rec_timer.timeout.connect(self._rec_tick)
        self._rec_timer.start(1000)  # 1fps 采集 (2026-08-05: 500ms grab 大窗卡UI停止按钮无响应 → 1s 减负)
        # 🎬 录制中视觉指示: 按钮变红字 + 呼吸闪烁 (500ms 交替样式)
        self.btn_record.setText("⏺ 录制中…")
        self.btn_record.setEnabled(True)   # 保持可点? 不, 录制中禁点(防重复), 用样式表强调
        self.btn_record.setEnabled(False)
        self._rec_busy = False  # 防堆积: 上一次 grab 未完成则跳过本次
        self._rec_blink = _tq(self)
        self._rec_blink.timeout.connect(self._rec_blink_tick)
        self._rec_blink.start(500)
        self._rec_blink_on = True
        self._rec_style_normal = ""       # 🗂 QAction 无样式表 → 录制中反馈改画布横幅 (见 _rec_blink_tick)
        try:
            self.canvas.set_banner("⏺ 录制中 · 1fps 采集 (停止后合成 MP4)", "error")
        except Exception:
            pass
        self.btn_stop_rec.setEnabled(True)
        self._log(f"🔴 录屏开始 → {os.path.relpath(self._rec_dir, root)} (1fps 采集, 停止后合成 MP4)")

    def _rec_blink_tick(self):
        """呼吸闪烁: 交替按钮背景红/深红"""
        try:
            # 🗂 2026-10-09: 菜单项不能染色 → 画布横幅报帧数 (老倪看录制进度更直接)
            self._rec_blink_on = not self._rec_blink_on
            _n = int(getattr(self, "_rec_idx", 0) or 0)
            self.canvas.set_banner("⏺ 录制中 %d 帧%s" % (_n, " ●" if self._rec_blink_on else " ○"), "error")
        except Exception:
            pass

    def _rec_tick(self):
        """采集一帧: 整窗截图 (含终端输出/模型结果/画布) — JPEG 快速保存 (2026-08-05:
        PNG 压缩大图慢 → UI 卡顿停止按钮无响应; JPEG q85 快 ~10x; 防堆积: busy 标志
        上一次 grab 未完成跳过, 保证事件循环不被占满)"""
        if getattr(self, "_rec_busy", False):
            return  # 上一帧还在处理 (grab+save 超 1s), 跳过保持 UI 响应
        try:
            self._rec_busy = True
            pm = self.grab()
            if not pm.isNull():
                pm.save(os.path.join(self._rec_dir, f"frame_{self._rec_idx:04d}.jpg"), "JPG", 85)
                self._rec_idx += 1
                # 状态提示: 每 30 帧 (30s) 更新一次
                if self._rec_idx % 30 == 0:
                    self._log(f"⏺ 录屏中: {self._rec_idx} 帧 · {time.time() - self._rec_start:.0f}s")
        except Exception:
            pass
        finally:
            self._rec_busy = False

    def stop_recording(self):
        """⏹ 停止: 停定时器 → 后台线程 ffmpeg 合成 MP4 (2026-08-05: 合成移后台,
        停止按钮立即响应不再卡 UI)"""
        if getattr(self, "_rec_timer", None):
            self._rec_timer.stop()
        # 停呼吸闪烁, 恢复按钮
        blink = getattr(self, "_rec_blink", None)
        if blink is not None:
            blink.stop()
        self.btn_record.setText("🔴 开始录制")
        try:
            self.canvas.set_banner("", "note")      # 录制结束 → 收起横幅
        except Exception:
            pass
        self.btn_record.setEnabled(True)
        self.btn_stop_rec.setEnabled(False)
        rec_dir = getattr(self, "_rec_dir", "")
        n = getattr(self, "_rec_idx", 0)
        if not rec_dir or n == 0:
            self._log("⚠️ 无录屏帧 (录制时间过短)")
            return
        dur = time.time() - getattr(self, "_rec_start", time.time())
        fps = 1.0  # 1fps 采集 → 合成 2fps 输出 = 2x 加速
        out_mp4 = os.path.join(rec_dir, "screen_rec.mp4")
        self._log(f"⏳ 正在合成视频 ({n} 帧, ffmpeg 后台)…")
        import threading
        t = threading.Thread(target=self._ffmpeg_compose, args=(rec_dir, out_mp4, fps, n, dur), daemon=True)
        t.start()

    def _ffmpeg_compose(self, rec_dir, out_mp4, fps, n, dur):
        """(后台线程) ffmpeg 合成 MP4 — 1fps 采集帧以 2fps 播放 = 2x 加速
        2026-08-05: -framerate 1 + -r 2 不加速 (时长按输入帧数), 直接 -framerate 2 播放"""
        import subprocess
        play_fps = fps * 2  # 1fps 采集 → 2fps 播放 = 2x 加速
        cmd = ["ffmpeg", "-y", "-framerate", str(play_fps), "-i",
               os.path.join(rec_dir, "frame_%04d.jpg"),
               "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
               "-c:v", "libx264", "-pix_fmt", "yuv420p",
               "-r", str(play_fps), out_mp4]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if r.returncode == 0:
                vlen = dur / 2.0
                self.log_signal.emit(
                    f"✅ 录屏完成: {os.path.relpath(out_mp4, self._repo_root())} · {n}帧 · "
                    f"录制{dur:.0f}s → 视频{vlen:.0f}s (加速2x, 总长<1min)")
            else:
                self.log_signal.emit(f"❌ ffmpeg 合成失败: {r.stderr[-200:]}")
        except Exception as ex:
            self.log_signal.emit(f"❌ 录屏合成异常: {ex}")

    def save_trained_model(self):
        """💾 保存模型 (2026-08-05 老倪: 训练好的模型保存, 下次直接应用):
        读 reports/train_curve_<policy>.json 的 ckpt 路径 → 复制 last/pretrained_model
        到 models/saved/<policy>_<ts>/ → 写 models/saved/registry.json (推理服务下拉读取)"""
        import shutil
        root = self._repo_root()
        saved_dir = os.path.join(root, "models", "saved")
        os.makedirs(saved_dir, exist_ok=True)
        # 1) 收集所有已训练策略的 checkpoint
        found = []
        for f in sorted(glob.glob(os.path.join(root, "reports", "train_curve_*.json"))):
            policy = os.path.basename(f).replace("train_curve_", "").replace(".json", "")
            try:
                d = json.load(open(f, encoding="utf-8"))
            except Exception:
                continue
            ckpt_base = d.get("ckpt", "")
            last_pm = os.path.join(root, ckpt_base, "last", "pretrained_model")
            if not os.path.isdir(last_pm):
                last_pm = os.path.join(root, ckpt_base, "000300", "pretrained_model")
            if not os.path.isdir(last_pm):
                self._log(f"⚠️ {policy}: 无可用 checkpoint ({ckpt_base})")
                continue
            found.append((policy, d.get("name", policy), last_pm, d.get("step_s", 0)))
        if not found:
            self._qmsg_info("💾 保存模型", "没有已训练的模型 — 先点「▶ 运行」训练至少一个模型")
            return
        # 2) 复制到 models/saved/
        saved_names = []
        for policy, pname, pm_path, step_s in found:
            dst = os.path.join(saved_dir, f"{policy}_{time.strftime('%Y%m%d_%H%M%S')}")
            os.makedirs(dst, exist_ok=True)
            try:
                shutil.copytree(pm_path, os.path.join(dst, "pretrained_model"), dirs_exist_ok=True)
                saved_names.append({"policy": policy, "name": pname, "path": dst,
                                    "step_s": step_s, "ts": time.strftime("%Y%m%d_%H%M%S")})
                self._log(f"💾 已保存模型: {pname} ({policy}) → {os.path.relpath(dst, root)}")
            except Exception as ex:
                self._log(f"❌ 保存失败 {policy}: {ex}")
        # 3) 写 registry.json (推理面板下拉读)
        reg_path = os.path.join(saved_dir, "registry.json")
        reg = []
        if os.path.exists(reg_path):
            try:
                reg = json.load(open(reg_path, encoding="utf-8"))
            except Exception:
                reg = []
        reg.extend(saved_names)
        with open(reg_path, "w", encoding="utf-8") as f:
            json.dump(reg, f, ensure_ascii=False, indent=1)
        self._log(f"💾 已更新模型注册表: {os.path.relpath(reg_path, root)} ({len(saved_names)} 个新模型)")
        # 4) 气泡提示
        try:
            gp = self._action_anchor(self.btn_save_model)
            self._show_bubble(gp, f"✅ 已保存 {len(saved_names)} 个模型\n"
                                  f"推理服务 → 推理页「已保存模型」下拉直接选\n"
                                  f"路径: models/saved/", ms=5000)
        except Exception:
            pass

    def show_compare(self):
        """性能对比弹窗: 基础模型 vs 微调模型 (读取 CICD_COMPARE_*.json)"""
        import glob
        proj = str(Path(__file__).parent.parent.parent)
        jsons = sorted(glob.glob(os.path.join(proj, "docs", "CICD_COMPARE_*.json")))
        if not jsons:
            self._qmsg_info("性能对比", "⚠️ 无对比数据\n\n请先运行:\n  python3 tools/act_compare.py\n生成 CICD_COMPARE_*.json")
            return
        d = json.load(open(jsons[-1]))
        base, cand = d["baseline"], d["candidate"]
        imp = d.get("mse_improve_pct", 0)
        improved = imp > 0
        verdict = "✅ 提升" if improved else "❌ 未提升 (需改进重训)"
        color = "#2ea043" if improved else "#f85149"

        # 构造对比面板 (QDialog)
        dlg = QDialog(self)
        dlg.setWindowTitle("📊 模型性能对比 (基础 vs 微调)")
        dlg.setMinimumWidth(560)
        lay = QVBoxLayout(dlg)

        head = QLabel(f"<span style='font-size:8.5pt;font-weight:700;color:{color}'>{verdict}</span> "
                      f"<span style='color:#57606a'> · MSE 提升 {imp:+.1f}%</span>")
        lay.addWidget(head)

        table = QTextEdit()
        table.setReadOnly(True)
        table.setStyleSheet("background:#f6f8fa; color:#24292f; border:1px solid #d0d7de; font-family:Consolas; font-size:11pt;")
        rows = [
            ("指标", "基础模型", "微调模型", "提升"),
            ("动作 MSE", f"{base['action_mse']:.2f}", f"{cand['action_mse']:.2f}", f"{imp:+.1f}%"),
            ("成功率", f"{base['success_rate']*100:.1f}%", f"{cand['success_rate']*100:.1f}%",
             f"{(cand['success_rate']-base['success_rate'])*100:+.1f}pp"),
            ("推理延迟", f"{base['latency_ms']:.1f}ms", f"{cand['latency_ms']:.1f}ms",
             f"{cand['latency_ms']-base['latency_ms']:+.1f}ms"),
            ("测试帧数", str(base['frames']), str(cand['frames']), "-"),
        ]
        # 对齐列宽
        w0 = max(len(r[0]) for r in rows) + 2
        w1 = max(len(r[1]) for r in rows) + 2
        w2 = max(len(r[2]) for r in rows) + 2
        text = "\n".join(f"{r[0].ljust(w0)}{r[1].ljust(w1)}{r[2].ljust(w2)}{r[3]}" for r in rows)
        table.setPlainText(text)
        lay.addWidget(table)

        note = QLabel(f"<span style='color:#57606a;font-size:11pt'>对比文件: {os.path.basename(jsons[-1])}<br>"
                      f"提升路径: 基础(300步) → 更多数据 → 更长训练 → 超参调优 → 架构升级(SmolVLA)</span>")
        lay.addWidget(note)

        btns = QDialogButtonBox(QDialogButtonBox.Ok)
        btns.accepted.connect(dlg.accept)
        lay.addWidget(btns)
        self._show_nonmodal(dlg)  # 非模态, 2026-08-05 防卡死

    def show_scope(self):
        """打开 Scope 示波器对比 (新老模型动作曲线)"""
        try:
            from simulink_scope import ScopeCompareDialog
        except ImportError:
            self._qmsg_info("Scope", "缺少 simulink_scope.py 模块")
            return
        dlg = ScopeCompareDialog(self)
        self._show_nonmodal(dlg)  # 非模态, 2026-08-05 防卡死

    # ── 🎬 SW 实况独立窗口 (2026-09-13 老倪: L4 档 ▶运行 时自动弹出, 跑链条画面自己出来) ──
    def open_sw_live_window(self):
        """打开/前置「SW 实况」独立窗口 —— 与 3D 视图内嵌小窗的「⤢ 放大窗口」是同一全局单例"""
        try:
            import ss_dreamview as _dv          # 同目录模块 (与 open_ss_3d 一样的懒加载姿势)
            return _dv.sw_live_window()
        except Exception as e:                  # noqa: BLE001
            try:
                self._log(f"⚠️ SW 实况窗口打开失败: {type(e).__name__}: {e}")
            except Exception:
                pass
            return None

    def _auto_sw_live_window(self):
        """L4 档 ▶运行 → 自动弹出 SW 实况窗口 **并把 SW 引擎链桥真启动**
        (2026-09-13 修: 只弹窗口不启动桥 → 窗口只有上次跑的旧帧, 看起来"视频不动")。
        L2/L3 档完全不动 (返回 None, 保持原有行为)。"""
        try:
            if self._ss_cap_num() < 4:
                return None
        except Exception:
            return None
        w = self.open_sw_live_window()
        # 🎬 关键: 让画面动起来 = 真跑 L4「SW 引擎链」(逐帧渲染 → status.json/frames 逐帧更新)
        try:
            import node_logic as _nl
            root = _repo_root_path()
            already = _nl._sw_alive()
            ok, _st, _fr, _vd = _nl._sw_start(root, self._log)
            if ok:
                if already:
                    self._log("🎬 L4 档: SW 引擎链已在跑 — 复用 (实况窗口继续跟随真帧)")
                else:
                    self._log("🎬 L4 档: SW 引擎链已随 ▶运行 启动 "
                              "(stable-world 逐帧渲染真图 → 实况窗口逐帧刷新, 约 14s / 3 回合 / 52 帧)")
        except Exception as e:                  # noqa: BLE001
            try:
                self._log(f"⚠️ SW 引擎链启动失败: {type(e).__name__}: {e}")
            except Exception:
                pass
        return w

    def _recover_run_btn(self):
        """运行按钮保障恢复: 8 秒后仍停在「运行中…」且是灰的 ⇒ 那次启动没走完, 恢复可点并告知"""
        try:
            if self.btn_run is not None and not self.btn_run.isEnabled() \
                    and "运行中" in self.btn_run.text() and not self._ar_playing():
                self.btn_run.setEnabled(True)
                self.btn_run.setText("▶ 运行")
                self._log("⚠️ 运行按钮已恢复可点 — 上一次 ▶运行 没走完 (前置检查未过/被中断/分支异常), "
                          "原因见上面日志")
        except Exception:                                          # noqa: BLE001
            pass

    def _ar_playing(self):
        """AR 双臂播放中 = 「▶ 运行」按钮与窗口标题的**唯一写者**是 _ar_play_ui。

        🔴 2026-10-28 老倪「运行按钮一直是 运行/停止 的跳变」: 播放态下还有别处收尾逻辑
           (流程队列清空 / 真实化轮询 / 停止仿真 / 引擎收尾) 把按钮改回「▶ 运行」,
           与 1s 收口轮询互相拉扯 ⇒ 看见跳变。所有这类收尾写入都要先问这一句。
        """
        return bool(getattr(self, "_ar_play_on", False))

    def _ar_play_ui(self, quiet=False):
        """AR 双臂播放态的界面收口 (1s 轮询驱动)。

        🔴 2026-10-28 老倪「点完运行后, 闪了一下, 又变回 运行 了」:
           AR 分支设的按钮文字在同一秒内被别处(引擎/状态机/标题轮询)改回「▶ 运行」。
           与其去追那个写者(它会随功能演进再出现), 让**按钮文字由轮询驱动**:
           只要 _ar_play_on 为真, 每秒把按钮/标题纠回播放态, 并把"被谁改回去"留一行日志(去重)。
        """
        on = bool(getattr(self, "_ar_play_on", False))
        try:
            want = "⏸ 停止 AR 播放 (运行中)" if on else "▶ 运行"
            if self.btn_run is not None:
                cur = self.btn_run.text()
                if cur != want:
                    # 兜底(正常情况下 _ar_trace_btn 的写入点拦截已保证播放期间文字不改):
                    #   ≥2s 仍不对才纠一次, 日志最多 3 条, 不做无限互抢
                    _wc = getattr(self, "_ar_ui_wrong", 0) + 1
                    self._ar_ui_wrong = _wc
                    if (quiet or _wc >= 2) and getattr(self, "_ar_ui_fix_n", 0) < 3:
                        self._ar_ui_fix_n = getattr(self, "_ar_ui_fix_n", 0) + 1
                        if on and not quiet:
                            self._log("⚠️ 按钮停在「%s」⇒ 纠正为「%s」(第 %d 次)"
                                      % (cur, want, self._ar_ui_fix_n))
                        self.btn_run.setText(want)
                        self._ar_ui_wrong = 0
                else:
                    self._ar_ui_wrong = 0
                if not self.btn_run.isEnabled():
                    self.btn_run.setEnabled(True)
                # 播放中「■ 停止」必须亮着 (老倪 2026-10-28); 停止态交给 stop_sim 收
                if on and self.btn_stop is not None and not self.btn_stop.isEnabled():
                    self.btn_stop.setEnabled(True)
        except Exception:                                          # noqa: BLE001
            pass
        try:                                                       # 窗口标题横幅: 永远可见, 不占画布
            _w = self.window()
            if _w is not None:
                _cur = _w.windowTitle() or ""
                _b = getattr(self, "_win_title_base", None)
                if (not _b) or ("AR 双臂播放中" in _b):
                    import re as _re3
                    _b = _re3.sub(r"^● AR 双臂播放中( · \S+)?\s+—\s+", "", _cur).strip() or "XSpace ZMAX"
                    self._win_title_base = _b
                want_t = _b if not on else ("● AR 双臂播放中 · %s   —   %s"
                                            % (getattr(self, "_ar_started_at", "") or "", _b))
                if _cur != want_t:
                    _w.setWindowTitle(want_t)
        except Exception:                                          # noqa: BLE001
            pass

    def _ar_trace_btn(self):
        """给 btn_run.setText 装探针: AR 播放期间任何把它写成"非播放态"的调用, 记下 文件:行号。

        🔴 2026-10-28 老倪「运行和停止之间还是跳变好几次」—— 不再靠猜哪个定时器,
           谁写的直接点名 (日志里 🔍 行)。最多记 12 条, 不刷屏。
        """
        try:
            if getattr(self, "_ar_btn_traced", False) or self.btn_run is None:
                return
            import traceback as _tb
            _orig = self.btn_run.setText
            _want = "⏸ 停止 AR 播放 (运行中)"

            def _set(_t, _o=_orig, _self=self):
                _t2 = _t
                try:
                    # 🛡 播放期间按钮文字改成"只读": 谁想写别的值都会被顶回播放态 —— 从根上消灭跳变
                    #   (老倪 2026-10-28「运行和停止之间还是跳变好几次」: 与其每秒纠正一次跟写者互抢,
                    #    不如在写入点直接改写; 写者是谁仍记一行 🔍 供定位)
                    if _self._ar_playing() and _t != _want:
                        if getattr(_self, "_ar_btn_trace_n", 0) < 8:
                            _self._ar_btn_trace_n = getattr(_self, "_ar_btn_trace_n", 0) + 1
                            _fr = _tb.extract_stack()[-3:-1]
                            _self._log("🔍 运行按钮被写「%s」→ 已按播放态顶回 ← %s" % (
                                _t, " | ".join("%s:%s" % (f.filename.split("/")[-1], f.lineno)
                                               for f in _fr)))
                        _t2 = _want
                except Exception:                                  # noqa: BLE001
                    pass
                return _o(_t2)

            self.btn_run.setText = _set
            self._ar_btn_traced = True
        except Exception:                                          # noqa: BLE001
            pass

    def _ar_play_arm_timer(self):
        """首次进入 AR 播放时挂上 1s 界面收口定时器 (常驻, 不随任务结束停)"""
        try:
            if getattr(self, "_ar_ui_timer", None) is None:
                from PyQt5.QtCore import QTimer as _QTA
                self._ar_ui_timer = _QTA(self)
                self._ar_ui_timer.timeout.connect(self._ar_play_ui)
            self._ar_trace_btn()                # 装探针: 谁改按钮, 日志点名
            self._ar_ui_timer.start(1000)
        except Exception:                                          # noqa: BLE001
            pass

    def start_sim(self):
        # 🚀 即时反馈 (2026-08-05 老倪: "运行, 还是没反应" — 点击瞬间按钮变运行中+状态栏提示)
        self.btn_run.setText("⏳ 运行中…")
        self.btn_run.setEnabled(False)
        # 🔧 2026-10-28 老倪: 「运行按钮怎么无法点击了, 没有反映」——
        #   有些分支 setEnabled(False) 之后失败/中断没恢复 ⇒ 按钮永久变灰, 点不动也没提示。
        #   保障: 8 秒后若还停在「运行中…」且确实是灰的, 自动恢复可点 + 明确告知 (不掩盖, 只防卡死)
        try:
            from PyQt5.QtCore import QTimer as _QTimer9
            _QTimer9.singleShot(8000, self._recover_run_btn)
        except Exception:                                         # noqa: BLE001
            pass
        self._log("▶ 运行指令已接收, 正在解析画布…")
        if not self.nodes:
            self.btn_run.setText("▶ 运行")
            self.btn_run.setEnabled(True)
            self._log("⚠️ 画布为空 — 点击上方「🗂 参考应用」一键加载模板, 或从左侧模块库添加节点")
            if self._tutorial_active:
                self._tutorial_hint_mismatch("run", "pipeline")
            return
        # 🧿 2026-09-28 老倪: 能力档位 = **L5** → 「▶ 运行」= 启动 L5 标注→训练闭环
        #   (大模型视觉语言自动标注 → L2/L3/L4 监督数据 → 标注完自动接力训练)
        #   ⚠️ 必须在 real_l2 模式/引擎真实化之前分流: 档位是用户显式选择, 优先
        if self._cap_level_now() == "L5":
            self.btn_run.setText("▶ 运行")
            self.btn_run.setEnabled(True)
            self.on_l5_annotate_train(None)
            return
        # 🎯 2026-09-18 老倪: 模式 = 🎯 真机数据 L2 训练 → 「▶ 运行」= 启动真机数据边干边学闭环
        #   (不跑仿真: 该模式的运行物 = 真机帧采集 + 自动标注 + 训练闭环, 见 on_real_l2_train)
        if self._current_mode() == "real_l2":
            self._log("▶ 运行: 当前模式 = 🎯 真机数据 L2 训练 → 不跑仿真, 启动真机数据边干边学闭环 "
                      "(采集 → 训练 → 同口径对照 → 有提升才上在役)")
            self.btn_run.setText("▶ 运行")
            self.btn_run.setEnabled(True)
            self.on_real_l2_train(None)
            return
        # 🧮 状态空间画布 → 真实仿真引擎 (2026-08-18 老倪: 六层源码闭环, 非占位观察模式)
        if any(n.get("params", {}).get("state_space") for n in self.nodes):
            # 🏭 数据源 = AR场景 ⇒ ▶ 运行 不跑 metaworld 真实化仿真
            #    那个流程要跑几百秒、资源不足时会立刻弹回, 看着就是"点了没运行";
            #    而 AR 双臂动画实际由常驻循环 zmax-ss-canvas-loop 驱动、ar3d 页面自动播放。
            #    老倪 2026-10-28: 「点击运行后, 马上又变回来了, 没有运行」
            _ar_src = _canvas_src_state(self)          # 与画布其它地方同一口径 (不用 id 匹配: GUI 内存节点不带 id)
            if "AR" in _ar_src:
                # 🔴 2026-10-28 老倪「画布的运行按钮, 点击后, 没反应」:
                #   真因 = 这个分支把按钮 **立刻 setText("▶ 运行") 就 return** ⇒ 按钮一个字都没变、画布不动,
                #   只有终端 3 行日志(他不看终端) ⇒ 在他看来就是"没反应"。
                #   改成 **可切换的运行开关**: ① 按钮文字本身就是状态(⏸ 停止 AR 播放) ② 窗口标题横幅(最前, 不会被省略)
                #   ③ 终端三行。再点一次 = 停止 (写 ar_play action=stop, 页面收到就停)。
                import time as _t
                import json as _j2
                _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
                _pp = os.path.join(_root, "zmax_data/ss_live/ar_play.json")
                _was = bool(getattr(self, "_ar_play_on", False))
                _act = "stop" if _was else "start"
                self._ar_play_on = (not _was)
                if self._ar_play_on:
                    self._ar_started_at = _t.strftime("%H:%M:%S")
                try:
                    os.makedirs(os.path.dirname(_pp), exist_ok=True)
                    _j2.dump({"ts": _t.time(), "action": _act, "by": "simulink.run", "src": _ar_src,
                              "task": "TASK-07-AOI"},
                             open(_pp, "w", encoding="utf-8"), ensure_ascii=False)
                except Exception as _e:                            # noqa: BLE001
                    self._log("⚠️ 写 ar_play.json 失败: %s" % _e)
                self.btn_run.setText("⏸ 停止 AR 播放 (运行中)" if self._ar_play_on else "▶ 运行")
                self.btn_run.setEnabled(True)
                # 🔴 老倪 2026-10-28「运行后, 停止按钮应该亮了, 现在是灰色的」:
                #   AR 分支从来没碰过 btn_stop ⇒ 播放中「■ 停止」一直是灰的, 点不了。
                self.btn_stop.setEnabled(bool(self._ar_play_on))
                self._ar_play_ui(quiet=True)          # 按钮文字 + 标题横幅一次到位
                self._ar_play_arm_timer()             # 之后每秒收口: 谁把它改回「▶ 运行」就纠回来
                self._log("🏭 数据源 = %s ⇒ ▶ 运行 = %s AR 双臂播放 (ar_play.json action=%s)"
                          % (_ar_src, "启动" if self._ar_play_on else "停止", _act))
                self._log("   └ 按钮已变: 「%s」— 再点一次就是%s" % (self.btn_run.text(),
                                                             "停止" if self._ar_play_on else "启动"))
                self._log("   └ 动画由常驻循环 zmax-ss-canvas-loop 驱动; 页面: http://10.163.146.78:8797/ar3d")
                self._log("   └ 真机零指令 (real_auth 保持关, AR 开关只授权 AR 场景)")
                return
            self._auto_sw_live_window()
            # 🎥 2026-09-04 老倪「YOLO 还是假的?」: ▶运行 默认 = 真实化流程
            #   (metaworld 物理 + 每帧渲染→detect_3d, 断点每步可进); 勾选 ⚡引擎快演
            #   才走引擎简化世界 (0.1s 快演示, YOLO 仅末尾 1 次采样)
            if getattr(self, "chk_engine_demo", None) is not None \
                    and self.chk_engine_demo.isChecked():
                self._start_state_space_sim()
            else:
                self._start_real_sim()
            return
        # 🧠 2026-08-10 老倪: ▶ 运行 = left_right 工程画布 → 自动启动标准训练 (优先于环节节点
        #   — 画布含「📄 PDF 报告」节点会命中 NODE_RUN_ACTIONS 的 on_pdf_report, 必须放最前)
        if any(n.get("name") == "◉ LeftRightPolicy" for n in self.nodes):
            self._log("🧠 检测到 left_right 工程 (双脑+状态机) — ▶ 运行 = 自动启动标准训练 (lerobot_train --policy left_right)")
            self._log("   └ 配置: config_left_right.yaml · 39D 数据集 · 3000 步 · 容器强制 (zmax-std:1.0)")
            self.on_train(policy="left_right")
            return
        # 🆕 ▶ 运行 = 画布真实全流程: 画布上有环节节点(采集/训练/验证/集成/部署/推理)
        #   就按拓扑顺序真实执行 (老倪: "运行按钮应该启动整个流程"), 没有环节节点才走拓扑仿真
        stages = self._canvas_stage_nodes()
        if stages:
            self._start_canvas_flow(stages)
            return
        # 2026-08-05 老倪: "点击运行, 感觉没反应, 没有反馈" — 有节点但无执行环节
        #   (总系统/Scope 观察模板) → 自动展开子系统块后重试, 仍无环节才明确提示
        # 🐛 2026-08-15 老倪: 前馈 PD 顶层画布点▶运行跳到 Z700 — 排除 z700_subsystem,
        #   顶层运行 = 自身拓扑仿真 (参考输入→Z700子系统黑盒→Scope/分析), 不自动下钻
        sub_node = next((n for n in self.nodes
                         if n.get("params", {}).get("subsystem")
                         and not n.get("params", {}).get("z700_subsystem")), None)
        if sub_node is not None:
            self._log(f"🎛 检测到子系统块「{sub_node['name']}」— 自动展开内部流程…")
            self._open_subsystem(sub_node)
            _app = __import__("PyQt5.QtWidgets", fromlist=["QApplication"]).QApplication.instance()
            if _app is not None:
                _app.processEvents()
            stages = self._canvas_stage_nodes()
            if stages:
                self._log("▶ 子系统已展开, 启动内部真实流程…")
                self._start_canvas_flow(stages)
                return
            self._log("⚠️ 子系统内部也无执行环节节点")
            self._show_bubble(self.rect().center(), "子系统内部无执行环节 — 加载「🔬 三Model Zoo」模板再运行", 5000)
            return
        # 🐛 2026-08-15 老倪: 前馈 PD 顶层画布点▶运行 = 顶层拓扑仿真 (Z700 子系统=黑盒),
        #   不自动下钻 — 与上方 sub_node 排除 z700_subsystem 配套; 其余模板保持原观察模式提示
        if any(n.get("params", {}).get("z700_subsystem") for n in self.nodes):
            self._log("▶ 前馈 PD 顶层系统 — 拓扑仿真: 📡参考输入 → 🔬Z700子系统(黑盒) → 🖥Scope/⚙️PD分析")
            self._log("   🔬Z700 子系统以黑盒参与顶层仿真; 双击它进入完整 Z700 画布 (运行不自动下钻)")
            # 🐛 2026-08-15 老倪: "怎么疯狂显示单步" — 顶层画布走观察模式会启动 16ms timer,
            #   _tick 调 step_sim 单步循环且 _sim_t 不推进 → 永不停止无限刷屏。
            #   顶层画布点运行 = 一次性拓扑执行全部节点, 执行完即停, 不走 timer 循环。
            self._sim_t = 0.0
            self._step_order = None
            self._step_idx = 0
            self._sim_running = True
            for n in self.nodes:
                n["status"] = "idle"
                it = self._items.get(n["id"])
                if it:
                    it.update()
            self._exec_topological()
            self._sim_running = False
            # 🐛 2026-08-15 老倪: "屏幕还是闪烁" — 运行完停所有连线动画 (信号流静止)
            self._stop_all_flows()
            self._log(f"✅ 顶层系统仿真完成 · t = {self._sim_t:.2f}s · 节点数={len(self.nodes)}")
            self.btn_run.setText("▶ 运行")
            self.btn_run.setEnabled(True)
            self.btn_stop.setEnabled(False)
            self._refresh_status()
            self._tutorial_on_action("run")
            # 🐛 2026-08-15 老倪: "点击运行, 这些指标都要出来" — 仿真完成自动切到
            #   🚀 运行汇总视图 (场景状态→性能指标→数学分析→稳定性 一页全出)
            try:
                mt = getattr(self, "model_tree", None)
                if mt is not None:
                    mt.cmb_view.setCurrentIndex(7)   # 🚀 运行汇总
                    mt.run_summary.refresh_summary()
            except Exception:
                pass
            return
        self._log("ℹ️ 画布无执行环节节点 (采集/训练/验证/部署/推理) — 进入观察模式")
        self._show_bubble(self.rect().center(), "画布无执行环节 — 加载「🔬 三Model Zoo」等模板再运行", 5000)
        self._sim_t = 0.0
        # 🐛 2026-08-06: sp_dt/sp_t_end 控件已删 (老倪: 没用), 用内部默认值
        self._sim_dt = getattr(self, "_sim_dt", 0.02)
        self._sim_t_end = getattr(self, "_sim_t_end", 10.0)
        # 🐛 2026-08-12 老倪: 运行模式清除单步状态 (互斥)
        self._step_order = None
        self._step_idx = 0
        for _nn in self.nodes:
            if _nn.get("status") == "step_active":
                _nn["status"] = "idle"
                _it = self._items.get(_nn["id"])
                if _it:
                    _it.update()
        self._sim_running = True
        # 重置所有节点状态为 idle
        for n in self.nodes:
            n["status"] = "idle"
            it = self._items.get(n["id"])
            if it:
                it.update()
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self._log(f"▶ 仿真开始 · t∈[0, {self._sim_t_end}s] · dt={self._sim_dt}s · 节点数={len(self.nodes)}")
        self._timer.start(max(16, int(self._sim_dt * 1000 / 10)))  # 每步最多10x加速
        self._refresh_status()
        self._tutorial_on_action("run")

    def _canvas_stage_nodes(self):
        """画布上匹配 NODE_RUN_ACTIONS 的环节节点, 按拓扑(依赖)顺序.
        Scope 示波器是观察节点 → 排除 (训练完用户手动双击看波形, 不阻塞自动流程)"""
        order = self._topo_sort()
        out = []
        for nid in order:
            n = self._by_id(nid)
            if "Scope" in n.get("name", ""):
                continue  # 📊 Scope 手动双击观察
            if n.get("params", {}).get("video"):
                continue  # 🎥 视频显示节点: 观察类, 训练完手动双击播放 (2026-08-05 修复:
                #   "推理"关键字会误匹配 on_infer → 混进Model Zoo执行队列阻塞流程)
            if n.get("type") == "train_gate":
                continue  # ☑ 训练开关: 控制标志非执行环节 ("训练"关键字会误匹配 on_train,
                #   CICD 主控台 ▶运行 时被当环节执行 → 打乱流程语义; 开关状态由 on_train 内部检查)
            for kw, meth in self.NODE_RUN_ACTIONS:
                if kw in n.get("name", ""):
                    out.append((n, meth, kw))
                    break
        return out

    def _start_canvas_flow(self, stages):
        """▶ 运行: 环节节点按拓扑序真实执行 (复用 _flow_queue 自动流转)
        2026-08-05 优化: 多个训练节点按耗时升序排 (act→smolvla→smolvla_lew),
        让 3 条曲线尽快在 Scope 里齐 (老倪: 应该是3条曲线同时生成, 不是一个大点+一条)"""
        w = getattr(self, "_worker", None)
        if w is not None:
            # 🐛 2026-08-06: worker 终止竞态 → wait(300) 等正常收尾放行
            if w.isRunning() and not w.wait(300):
                self._log(self._busy_hint())
            return
        # 训练节点耗时升序 (act 最快 → smolvla → smolvla_lew → vla_touch → awe_zflow 最慢),
        # 其余环节保持拓扑序; 未知 policy 排最后
        # (2026-08-07: expert_mlp 蒸馏快, expert_policy 基准秒回 — 排最后不阻塞)
        _speed = {"act": 0, "smolvla": 1, "smolvla_lew": 2, "vla_touch": 3,
                  "awe_zflow": 4, "expert_mlp": 5, "expert_policy": 6}
        stages = sorted(stages, key=lambda s: _speed.get(s[0].get("params", {}).get("policy", ""), 9))
        names = " → ".join(f"「{n['name']}」" for n, _, _ in stages)
        self._log(f"▶ 真实全流程启动 ({len(stages)} 环节): {names}")
        # 2026-08-05 老倪: "打开就有个smolvla+lew" — 多训练节点(三Model Zoo)启动时清空
        # 全部曲线文件, 本轮从零开始 (Scope 只显示本轮三模型); 单训练节点不清 (保留历史)
        _train_stages = [s for s in stages if "训练" in s[2]]
        if len(_train_stages) >= 2:
            try:
                import glob as _g2
                root0 = self._repo_root()
                for _old in _g2.glob(os.path.join(root0, "reports", "train_curve_*.json")):
                    os.remove(_old)
                self._log(f"🧹 三Model Zoo: 已清空旧曲线, 本轮从零开始")
            except Exception:
                pass
        # (2026-08-06 老倪: 「运行已启动」小窗口不许弹 — 弹窗遮挡画布/训练进度,
        #  按钮状态(⏳运行中) + 日志区已足够反馈)
        # 🎛 运行中按钮状态 (2026-08-05 老倪: 停止按钮灰了) — 真实流程运行时 btn_stop 可用
        self.btn_run.setText("⏳ 运行中…")
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        # ⏱ 流程时钟 (2026-08-06 老倪: 点击运行 t 时间也不变 — 真实流程不走仿真 tick,
        #   底部状态栏 t 停在 0.00; 加独立 1s 时钟, 结束/停止时停)
        self._sim_t = 0.0
        if getattr(self, "_flow_clock", None) is None:
            self._flow_clock = _tq(self)
            self._flow_clock.timeout.connect(self._flow_clock_tick)
        self._flow_clock.start(1000)
        for n in self.nodes:
            n["status"] = "idle"
            it = self._items.get(n["id"])
            if it:
                it.update()
        self.canvas._scene.update()
        self._flow_queue = [
            (lambda n=n, m=m, k=k: self._run_node_stage(n, getattr(self, m, None), k))
            for n, m, k in stages]
        # 🔎 2026-08-06 老倪: 队列任务名列表 (防重入提示显示剩余具体任务)
        self._flow_names = [n["name"] for n, m, k in stages]
        self._flow_next()
        self._tutorial_on_action("run")

    def step_sim(self):
        """🐛 2026-08-12 老倪: 仿 Simulink 单步执行 — 每次点击只执行一个节点
        (按拓扑顺序), 当前节点金色高亮, 终端显示节点输出; 上一步节点变绿(success)"""
        if not self.nodes:
            self._log("⚠️ 画布为空")
            return
        # 🧮 状态空间画布 → 与 ▶运行同源的引擎单步 (2026-08-31 老倪: 单步/运行逻辑必须一致)
        if any(n.get("params", {}).get("state_space") for n in self.nodes):
            self._state_space_step()
            return
        # 首次 → 拓扑排序 (🐛 2026-08-12: 排除 row_bg 背景行 — 背景不执行)
        if self._step_order is None:
            self._step_order = [nid for nid in self._topo_sort()
                                if self._by_id(nid).get("type") != "row_bg"]
            self._step_idx = 0
        # 走完 → 完毕提示 + 重置 (再点从 1 开始)
        if self._step_idx >= len(self._step_order):
            self._log(f"✅ 单步执行完毕 ({len(self._step_order)} 节点) — 再点从 1 重新开始")
            self._step_order = None
            self._step_idx = 0
            return
        nid = self._step_order[self._step_idx]
        n = self._by_id(nid)
        # 上一步节点: 高亮 → 成功 (绿)
        for nn in self.nodes:
            if nn.get("status") == "step_active":
                nn["status"] = "success"
                _it = self._items.get(nn["id"])
                if _it:
                    _it.update()
        # 当前节点: 金色高亮 + 统一执行 (🆕 2026-08-30: 与右键「运行节点」共用 _run_node_single)
        n["status"] = "step_active"
        it = self._items.get(nid)
        if it:
            it.update()
        self.canvas._scene.update()
        self._log(f"⏭ 单步 [{self._step_idx + 1}/{len(self._step_order)}] {n['name']}")
        self._log("   " + self._impl_line(n))     # 🎯 实现位置 (全面检查每个节点实现)
        self._follow_to(n)                        # 🎯 画布跳到当前节点
        self._run_node_single(n, label=f"单步 {self._step_idx + 1}/{len(self._step_order)}",
                              keep_active=True)
        self._step_idx += 1
        self._refresh_status()
        self._tutorial_on_action("step")

    def side_toggle(self, hide=None):
        """🧾 右侧「主参数 M / 数据字典」栏 隐藏/显示 (老倪 2026-12-04: 先收缩隐藏再单步)"""
        try:
            mt = getattr(self, "model_tree", None)
            if mt is None:
                self._log("🧾 没有右侧栏 (model_tree=None)")
                return False
            hide = bool(mt.isVisible()) if hide is None else bool(hide)
            if hide:
                mt.setVisible(False)
                self._log("🧾 右侧主参数栏 → 已隐藏 (画布占满)")
            else:
                mt.setVisible(True)
                try:
                    mt.setMinimumWidth(580)
                except Exception:
                    pass
                self._log("🧾 右侧主参数栏 → 已显示")
            return True
        except Exception as _e:
            self._log(f"🧾 侧栏切换失败: {_e}")
            return False

    def autostep_go(self, ms=None):
        """🔢 按需启动自动单步 (命令通道 ss_step <ms>)"""
        try:
            if ms:
                os.environ["ZMAX_AUTOSTEP_MS"] = str(int(ms))
            _old = getattr(self, "_as_timer", None)
            if _old is not None:
                try:
                    _old.stop()
                except Exception:
                    pass
            self._ss_step_order = None
            self._ss_step_idx = 0
            self._step_order = None
            self._step_idx = 0
            for n in self.nodes:
                if n.get("status") in ("success", "failed", "step_active"):
                    n["status"] = None
            self._autostep_start()
            return True
        except Exception as _e:
            self._log(f"🔢 自动单步启动失败: {_e}")
            return False

    def _autostep_start(self):
        """🔢 自动单步 01→86 (老倪 2026-12-04「你来自动运行, 我看着」)"""
        _ms = int(_os_mod.environ.get("ZMAX_AUTOSTEP_MS", "0") or 0)
        if _ms <= 0:
            return
        # 顺序来源兜底: 模块没拿到 exec.order 就直接读唯一依据文件 (保证 01→86 全量)
        if not (getattr(self, "_exec_order", None) or []):
            try:
                _cp = os.path.join(_repo_root_path(),
                                   "data/database/zmax/sources/canvas/state_space_obs.json")
                _c = json.load(open(_cp, encoding="utf-8"))
                self._exec_order = [str(x) for x in ((_c.get("exec") or {}).get("order") or [])]
                self._step_order = None
                self._ss_step_order = None
                self._log(f"🔢 顺序取自唯一依据: {len(self._exec_order)} 条 (VEH.5.01→86)")
            except Exception as _e:
                self._log(f"⚠️ 读顺序失败: {_e}")
        # ⏱ 远端服务不可达时 (如 192.168.23.70:8800 SYN-SENT) 会把单步卡死 → 给个 3s 上限
        if not getattr(self, "_autostep_sock_set", False):
            try:
                import socket as _sk
                _sk.setdefaulttimeout(3.0)
                self._autostep_sock_set = True
                self._log("🔢 自动单步: 全局 socket 超时 3s (远端服务不可达时快速失败, 不卡整轮)")
            except Exception:
                pass
        self._as_timer = QTimer(self)
        self._as_timer.setInterval(_ms)
        self._as_timer.timeout.connect(self._autostep_tick)
        self._as_n = len([n for n in self.nodes if n.get("type") != "row_bg"])
        self._as_idle = 0
        self._log(f"🔢 自动单步启动 · 间隔 {_ms}ms · 目标 {self._as_n} 节点")
        try:
            with open("/tmp/zmax_autostep.log", "a", encoding="utf-8") as _f:
                _f.write(f"{time.strftime('%H:%M:%S')} 启动 间隔{_ms}ms 目标{self._as_n} 顺序{len(getattr(self,'_exec_order',[]) or [])}\n")
        except Exception:
            pass
        self._as_timer.start()
        QTimer.singleShot(300, self._autostep_tick)

    def _autostep_tick(self):
        """每拍推进一步; 走完或连续 3 拍无进展即停 (进度逐拍写文件, 便于取证)"""
        try:
            _before = int(getattr(self, "_ss_step_idx", 0) or 0)
            self.step_sim()
            _ord = getattr(self, "_ss_step_order", None) or []
            _after = int(getattr(self, "_ss_step_idx", 0) or 0)
            _total = len(_ord) or int(getattr(self, "_as_n", 0) or 0)
            _msg = f"[{_after}/{_total}] step_idx={_after}"
            try:
                with open("/tmp/zmax_autostep.log", "a", encoding="utf-8") as _f:
                    _f.write(f"{time.strftime('%H:%M:%S')} {_msg}\n")
            except Exception:
                pass
            if _total and _after >= _total:
                if getattr(self, "_as_timer", None):
                    self._as_timer.stop()
                self._log(f"✅ 自动单步结束 · {_after}/{_total}")
                return
            if _after <= _before:
                self._as_idle = int(getattr(self, "_as_idle", 0)) + 1
                if self._as_idle >= 3:
                    if getattr(self, "_as_timer", None):
                        self._as_timer.stop()
                    self._log(f"⚠️ 自动单步停在第 {_after}/{_total} 步 (连续 3 拍未推进)")
            else:
                self._as_idle = 0
        except Exception as e:
            if getattr(self, "_as_timer", None):
                self._as_timer.stop()
            self._log(f"⚠️ 自动单步异常停止: {e}")

    def _state_space_step(self):
        """🧮 状态空间画布 ⏭单步 = 与 ▶运行同源 (2026-08-31 老倪: 单步/运行逻辑必须一致)
        首次点击先跑 StateSpaceSim 引擎 (与 _start_state_space_sim 同源, io_every=25),
        每步从引擎轨迹最新快照取该节点模块的真实 I/O 打印 — 不再走 node_logic /
        _simulate_output 的预先固定模拟值 (此前单步=壳逻辑+硬编码数值, 双轨不一致)"""
        # ⏳ ▶运行动画播放中 → 拦截 (先停止再单步)
        _tmr = getattr(self, "_ss_timer", None)
        if _tmr is not None and _tmr.isActive():
            self._log("⏳ 仿真动画播放中 — 先点 ⏹ 停止, 再 ⏭ 单步")
            return
        # 首次 → 跑引擎 + 建步进序
        if getattr(self, "_ss_step_order", None) is None:
            self.btn_run.setText("⏳ 运行中…")
            self.btn_run.setEnabled(False)
            tr = self._ss_ensure_trace()
            if tr is None:
                self.btn_run.setText("▶ 运行")
                self.btn_run.setEnabled(True)
                return
            # 🐛 2026-09-09: 排除开关类节点 (能力档位 radio) — 单步执行它 = 触发切档副作用
            # 🐛 2026-09-09: 按能力档位过滤 — L2 档单步只走 L2 行功能, L4 行不高亮 (老倪实锤)
            # 🐛 2026-09-09: 排除观察器/质量门 (viz_kind/verif_layer) — 单步执行=弹窗轰炸
            # 🔢 2026-12-04 老倪: 画布带 exec.order (VEH.5.01→86) ⇒ 单步严格按编号 01→86 全量走
            _seq = self._seq_from_file()
            _byid = {n["id"]: n for n in self.nodes}
            _ord = [_byid[i] for i in _seq
                    if i in _byid and _byid[i].get("type") != "row_bg"]
            if len(_ord) < max(3, len(_seq) // 2):
                # 画布内存 id 与磁盘编号不一致 (GUI 会重生成 nXXXX id) ⇒ 按节点名对齐顺序
                _nm = getattr(self, "_exec_names", None) or []
                try:
                    _cf = os.path.join(_repo_root_path(),
                                       "data/database/zmax/sources/canvas/state_space_obs.json")
                    _nm = [str(x) for x in ((json.load(open(_cf, encoding="utf-8")).get("exec") or {}).get("names") or [])]
                except Exception:
                    pass
                _byname = {}
                for _n in self.nodes:
                    _byname.setdefault(_n.get("name"), _n)
                _ord2 = [_byname[x] for x in _nm
                         if x in _byname and _byname[x].get("type") != "row_bg"]
                if len(_ord2) > len(_ord):
                    _ord = _ord2
            # 🔢 能力档位节点保留在顺序里 (编号 01→86 与 VSCode 逐节点对齐)
            #    但它真执行=真切档 ⇒ 单步时只高亮不切档 (见下面 cap_switch 分支)
            try:
                with open("/tmp/zmax_autostep.log", "a", encoding="utf-8") as _f:
                    _f.write(f"  [step] inst={id(self)} nodes={len(self.nodes)} seq={len(_seq)} ord={len(_ord)} "
                             f"ids0={[n['id'] for n in self.nodes if n.get('type')!='row_bg'][:2]}\n")
            except Exception:
                pass
            if _ord:
                self._ss_step_order = _ord
                self._log(f"🔢 单步顺序 = 画布编号 VEH.5.01→{len(_ord):02d} ({len(_ord)} 节点)")
            else:
                _cnum = self._ss_cap_num()
                self._ss_step_order = [n for n in self.nodes if n.get("type") != "row_bg"
                                       and not n.get("params", {}).get("cap_switch")
                                       and not self._ss_is_observer(n)
                                       and self._ss_node_cap_level(n) <= _cnum]
            self._ss_step_idx = 0
            self.btn_run.setText("▶ 运行")
            self.btn_run.setEnabled(True)
            self._log(f"🧮 单步引擎就绪 · {len(self._ss_step_order)} 节点 · 轨迹 {len(tr['t'])} 步 (与 ▶运行同源)")
        # 走完 → 完毕提示 + 重置 (再点从 1 重新开始, 重跑引擎)
        if self._ss_step_idx >= len(self._ss_step_order):
            self._log(f"✅ 单步执行完毕 ({len(self._ss_step_order)} 节点) — 再点从 1 重新开始 (重跑引擎)")
            self._ss_step_order = None
            self._ss_step_idx = 0
            return
        n = self._ss_step_order[self._ss_step_idx]
        # 上一节点: 金 → 绿
        for nn in self.nodes:
            if nn.get("status") == "step_active":
                nn["status"] = "success"
                _it = self._items.get(nn["id"])
                if _it:
                    _it.update()
        # 当前节点: 金色高亮
        n["status"] = "step_active"
        it = self._items.get(n["id"])
        if it:
            it.update()
        self.canvas._scene.update()
        # 从引擎轨迹取该节点模块的真实 I/O (io_trace 键 = 画布节点 name)
        # 第 i 步 → 第 i 帧快照 (逐步映射: 首步=轨迹起点, 末步=最终帧, 与 _ss_tick 同款)
        tr = self._ss_step_tr
        io_trace = tr.get("io_trace", [])
        _nn = len(self._ss_step_order)
        _trn = len(io_trace)
        _snap_i = min(int(self._ss_step_idx / max(1, _nn - 1) * max(0, _trn - 1)), _trn - 1) if _trn else 0
        snap = io_trace[_snap_i][1] if io_trace else {}
        _cd = _node_code(n.get("name", ""))
        self._log(f"⏭ 单步 [{self._ss_step_idx + 1}/{len(self._ss_step_order)}] "
                  f"{(_cd + '  ') if _cd else ''}{n['name']}")
        self._log("   " + self._impl_line(n))     # 🎯 实现位置 (全面检查每个节点实现)
        self._follow_to(n)                        # 🎯 画布跳到当前节点
        # 🎛 能力档位 = 切档开关: 单步只高亮不执行 (真切档会弹框/改档, 打断整轮)
        if n.get("params", {}).get("cap_switch"):
            self._log("   🎛 能力档位开关 · 自动单步只高亮不切档 (需要时手动点)")
            self._ss_step_idx += 1
            self._refresh_status()
            return
        # 🌐 远端模型服务节点 (INTACT / DeepSeek / Qwen / SmolVLA / VLM): 服务不可达时连接会
        #   卡在 SYN-SENT 把整轮单步拖死 ⇒ 自动单步只高亮 + 报实现位置, 真推理请手动跑或起服务
        _HEAVY = ("INTACT", "DeepSeek", "Qwen", "SmolVLA", "VLM", "视觉语言")
        if any(k in n.get("name", "") for k in _HEAVY):
            self._log("   🌐 远端模型服务节点 · 自动单步只高亮不执行 (服务不可达会卡 SYN-SENT)")
            self._ss_step_idx += 1
            self._refresh_status()
            return
        # 🔭 观察器/质量门 (viz_kind/verif_layer): 只高亮不执行 —— 自动执行=弹窗轰炸/跑用例
        if self._ss_is_observer(n):
            self._log("   🔭 观察器节点 · 自动运行时只高亮不打开 (需要时双击)")
            self._ss_step_idx += 1
            self._refresh_status()
            return
        # 🐛 2026-08-31 老倪: 节点逻辑真实执行 (断点可进) — 引擎轨迹只提供数值展示,
        #   节点行为走 execute_node_logic (node_metaworld_data 等注册函数真被调用)
        try:
            from node_logic import execute_node_logic
            # 🐛 2026-12-05: 自动单步也要开逐行 trace, 否则画布里永远只看得到"实现位置"一行
            _wt = getattr(self, "_trace_nodes", False)
            self._trace_nodes = True
            try:
                execute_node_logic(self, n, label=f"单步 {self._ss_step_idx + 1}/{len(self._ss_step_order)}")
            finally:
                self._trace_nodes = _wt
        except Exception:
            pass
        io = snap.get(n.get("name", ""))
        if io:
            outs = io.get("out", [])
            if outs:
                for label, val in outs:
                    if isinstance(val, np.ndarray):
                        val = np.array2string(val, precision=4, suppress_small=True)
                    self._log(f"  ⮕ {label} = {val}")
            else:
                self._log("  ⮕ 引擎无输出端口")
        else:
            # 引擎无该模块 I/O (📊波形/🎥视频/📝LLM/🔀模式开关等辅助节点) → 该帧全局量保障
            _t = tr["t"][-1]
            _st = tr.get("stage", ["?"])[-1]
            self._log(f"  ⮕ (引擎无独立 I/O 快照) t={_t:.2f}s · {_st}")
        self._ss_step_idx += 1
        self._refresh_status()

    def _real_yolo_sense_once(self):
        """🎯 真实 YOLO 感知采样一次 (2026-09-03 老倪: ▶运行/单步/右键 同源)
        ss_yolo 节点真实执行 → metaworld 帧 → detect_3d/detect2d → align,
        detect_3d 断点可进; 真实 conf/3D 缓存 _YOLO_CACHE + 日志输出 (可验证证据)。

        ⚠️ 不注入 io_trace: 引擎是简化世界 (HOLE_POS 等常量, conf 标 --), 真实采样是
        metaworld seed0 世界 — 两世界坐标不同源, 混进同帧会自相矛盾。真实值留在缓存,
        播放演示 (_demo_node_output) 与日志展示。失败不打搅, 日志给原因。"""
        try:
            from node_logic import execute_node_logic, match_node
            _yn = next((n for n in self.nodes
                        if n.get("type") != "row_bg"
                        and match_node(n.get("name", "")) == "ss_yolo"), None)
            if _yn is None:
                # 🐛 2026-09-04 静静: 原静默 return → 老倪 detect_3d 断点"进不去"无从查起.
                #   画布无 ss_yolo 节点是头号原因, 显式日志让运行一次即可定位.
                self._log("⚠️ ▶运行: 当前画布无「🎯 YOLO 目标检测」节点 → detect_3d 不执行 (断点进不去先查这条)")
                return
            execute_node_logic(self, _yn, label="▶运行-YOLO真实感知")
        except Exception as _e:
            self._log(f"⚠️ ▶运行 YOLO 真实采样失败: {_e}")

    def _ss_ensure_trace(self, force=False):
        """🧮 状态空间引擎轨迹: 无缓存/强制 → 跑 StateSpaceSim (与 _start_state_space_sim 同源,
        io_every=25 数据总线快照 + 训练模型前馈) — 单步/右键运行节点共用 (2026-08-31)"""
        if not force and getattr(self, "_ss_step_tr", None) is not None:
            return self._ss_step_tr
        try:
            from state_space_sim import StateSpaceSim
            sim = StateSpaceSim(log=self._log)
            # 🧠 2026-09-04: parallel.FeedforwardAccelerator 已内置 npz 加载+守卫+探针
            #   (旧: 这里用 load_trained_left_brain 覆盖 forward → 探针停更+无守卫, 已废弃)
            self._ss_last_sim = sim      # 🔭 可视化层取末帧探针 (直方图/归因窗口)
            tr = sim.run(io_every=25)
            # 🎯 2026-09-03: 单步/右键与 ▶运行 同源 — 真实 YOLO 感知采样一次 (detect_3d 断点可进)
            self._real_yolo_sense_once()
        except Exception as e:
            import traceback
            self._log(f"⚠️ 状态空间引擎异常: {e}")
            traceback.print_exc()
            return None
        self._ss_step_tr = tr
        return tr

    def _exec_node_logic(self, node, label="运行节点"):
        """🔴 真实执行节点逻辑 (断点从这里进)。异常必须可见 —— 原来 except: pass 把
        '节点根本没执行' 伪装成 '执行了但没输出', 是断点查不出来的主因 (2026-10-29 老倪)。"""
        try:
            from node_logic import execute_node_logic
            return execute_node_logic(self, node, label=label)
        except Exception as _e:                                            # noqa: BLE001
            import traceback
            self._log("⚠️ 节点逻辑执行失败: %s: %s" % (type(_e).__name__, _e))
            try:
                self._log("   " + traceback.format_exc().strip().splitlines()[-1])
            except Exception:                                              # noqa: BLE001
                pass
            return None

    def _state_space_run_node(self, node, keep_active=True):
        """🧮 状态空间画布 右键「运行节点」 = 引擎同源 (2026-08-31 老倪: 单步/运行/右键三统一)
        显示该节点在引擎轨迹的真实 I/O — 不再走 node_logic 壳逻辑 + 预先固定模拟值"""
        # 🔴 右键单节点也清缓存: 取消/重加断点后右键能重新绑定 (见 _ss_drop_mods 说明)
        try:
            self._ss_drop_mods()
        except Exception:                                                  # noqa: BLE001
            pass
        tr = self._ss_ensure_trace()
        if tr is None:
            # 🔴 2026-10-29: 引擎轨迹拿不到也必须执行节点逻辑。原来这里是 _log + return ⇒ 右键
            #   "运行节点"什么都没跑, 调试器断点永远不进 (实测 actuator_calls.log 零调用)。轨迹只负责显示。
            self._log("⚠️ 引擎轨迹不可用 — 仍执行节点逻辑 (仅跳过 I/O 快照显示)")
            node["status"] = "running"
            _it = self._items.get(node["id"])
            if _it:
                _it.update()
            self.canvas._scene.update()
            self._exec_node_logic(node, label="运行节点")
            node["status"] = "step_active" if keep_active else "success"
            if _it:
                _it.update()
            self.canvas._scene.update()
            self._refresh_status()
            return
        # 节点在画布序中的位置 → 轨迹帧 (与单步逐步映射同款, 同节点右键/单步看到同一帧)
        order = [n for n in self.nodes if n.get("type") != "row_bg"]
        try:
            _pos = order.index(node)
        except ValueError:
            _pos = max(0, len(order) - 1)
        io_trace = tr.get("io_trace", [])
        _trn = len(io_trace)
        _snap_i = min(int(_pos / max(1, len(order) - 1) * max(0, _trn - 1)), _trn - 1) if _trn else 0
        snap = io_trace[_snap_i][1] if io_trace else {}
        _t = tr["t"][_snap_i if _trn else -1]
        # 节点动画: running → success / 单步金色保持
        node["status"] = "running"
        it = self._items.get(node["id"])
        if it:
            it.update()
        self.canvas._scene.update()
        self._log(f"▶ 运行节点 [{node['name']}] · 引擎同源 · t={_t:.2f}s")
        # 🐛 2026-08-31 老倪: 右键运行节点也真实执行节点逻辑 (断点可进, 与单步/▶运行一致)
        # 🔴 2026-10-29: 异常不再静默吞 —— 否则"没执行"和"执行了没输出"看起来一样, 断点查不出来
        self._exec_node_logic(node, label="运行节点")
        io = snap.get(node.get("name", ""))
        if io:
            outs = io.get("out", [])
            if outs:
                for label, val in outs:
                    if isinstance(val, np.ndarray):
                        val = np.array2string(val, precision=4, suppress_small=True)
                    self._log(f"  ⮕ {label} = {val}")
            else:
                self._log("  ⮕ 引擎无输出端口")
        else:
            _st = tr.get("stage", ["?"])[_snap_i if _trn else -1]
            self._log(f"  ⮕ (引擎无独立 I/O 快照) t={_t:.2f}s · {_st}")
        node["status"] = "step_active" if keep_active else "success"
        if it:
            it.update()
        self.canvas._scene.update()
        self._refresh_status()

    def _run_env_wrap(self, node):
        """数据层执行包装: 返回 (ok, summary) 供 CICDWorker (2026-08-30 统一入口)
        on_run_env 内部按当前模式调 on_train / on_infer_rollout (各自启动 worker)"""
        try:
            r = self.on_run_env(node)
            if isinstance(r, tuple) and len(r) == 2 and isinstance(r[0], bool):
                return r
            return (True, "数据层执行已启动 (后台)")
        except Exception as ex:
            return (False, str(ex))

    def _log_explain(self, node, out=None):
        """🧩 输出节点代码讲解 (2026-08-30 老倪: 运行节点从代码角度解释
        语法/功能/赋值 + 全局目标/数据空间/数据变化趋势, 全节点通用)"""
        try:
            from node_logic import explain_node
            txt = explain_node(node.get("name", ""), module=self, out=out)
            if txt:
                for ln in txt.splitlines():
                    self._log(ln)
        except Exception:
            pass

    def _run_node_single(self, node, label=None, keep_active=True):
        """▶ 统一执行入口 — 单步 ⏭ 与右键「运行节点」共用 (2026-08-30 老倪统一设计)
        语义: 执行单个节点的真实功能, 统一 金色高亮 → 状态色 (running 青 → success 绿 / error 红)
        分派: ① 环节节点 (训练/验证/…) → _run_node_stage (worker 异步, 含节点逻辑)
              ② run_env 数据层 → _run_env_wrap (worker 异步: 按当前模式训练/推理)
              ③ 其他节点 → _sim_node (节点逻辑 + 数据流; keep_active=金色保持=单步语义)"""
        name = node.get("name", "?")
        cur = getattr(self, "_worker", None)
        if cur is not None and cur.isRunning():
            self._log(self._busy_hint())
            return
        # 🐛 2026-08-30 老倪: debug 式逐行执行 — 节点逻辑执行期间开行追踪,
        # 每行输出代码 + 变量数值变化 (execute_node_logic 读 _trace_nodes)
        was_trace = getattr(self, "_trace_nodes", False)
        self._trace_nodes = True
        # 🐛 2026-12-05: 逐行 trace 的开关和数据口在 engineering 包上 (runtime 读 module._trace_nodes
        #    / module._log), 之前只设了窗口自己的属性 ⇒ 画布里永远没逐行输出。这里一并设上。
        _eng = None
        _eng_was = None
        try:
            import lerobot.engineering as _eng
            _eng_was = (getattr(_eng, "_trace_nodes", False), getattr(_eng, "_log", None))
            _eng._trace_nodes = True
            _eng._log = self._log
        except Exception:
            _eng = None
        try:
            self._dispatch_run_node(node, label, keep_active)
        finally:
            self._trace_nodes = was_trace
            if _eng is not None:
                try:
                    _eng._trace_nodes, _eng._log = _eng_was
                except Exception:
                    pass

    def _dispatch_run_node(self, node, label=None, keep_active=True):
        name = node.get("name", "?")
        # 🧮 状态空间画布 → 引擎同源 (2026-08-31 老倪: 单步/运行/右键三统一 —
        #   右键「运行节点」也显示引擎轨迹真实 I/O, 不走 node_logic 壳逻辑 + 预先固定模拟值)
        if any(n.get("params", {}).get("state_space") for n in self.nodes):
            self._highlight_node(node, ms=2500)
            self._log_explain(node)
            self._state_space_run_node(node, keep_active=keep_active)
            return
        # ① 环节节点 → 真实 worker 执行 (异步状态 running→success/error)
        for kw, meth in self.NODE_RUN_ACTIONS:
            if kw in name:
                fn = getattr(self, meth, None)
                if fn:
                    self._highlight_node(node, ms=4000)
                    self._log_explain(node)   # 🧩 代码讲解 (2026-08-30 老倪)
                    self._run_node_stage(node, fn, label or kw)
                return
        # ② 数据层运行环境 → 按当前模式真实训练/推理 (worker)
        if node.get("params", {}).get("run_env"):
            self._highlight_node(node, ms=4000)
            self._log_explain(node)   # 🧩 代码讲解 (2026-08-30 老倪)
            self._run_node_stage(node, lambda: self._run_env_wrap(node), label or "数据层")
            return
        # ③ 其他节点 → 节点逻辑 + 数据流模拟 (running→success, keep_active=金色保持)
        self._highlight_node(node, ms=2500)   # 🆕 2026-08-30: 与环节/数据层统一金色高亮反馈
        self._log_explain(node)   # 🧩 代码讲解 (2026-08-30 老倪, 执行前输出)
        self._sim_node(node, keep_active=keep_active)

    def _exec_topological(self):
        order = [nid for nid in self._topo_sort()
                 if self._by_id(nid).get("type") != "row_bg"]
        self._log(f"⚡ 拓扑执行 [{len(order)} 节点] · " + " → ".join(
            [self._by_id(n)["name"] for n in order][:6]) + (" …" if len(order) > 6 else ""))
        # 🐛 2026-08-15 老倪: 一次性拓扑执行 = 突发模式 — 抑制逐个节点唤醒连线动画
        #   (12节点逐个 success 会让动画逐个启动 → 80ms×N 全画布重绘 → VcXsrv 狂闪)
        self._topo_burst = True
        try:
            for nid in order:
                n = self._by_id(nid)
                self._sim_node(n)
        finally:
            self._topo_burst = False
            # 执行完统一停动画 (信号流静止, 不闪烁)
            try:
                self._stop_all_flows()
            except Exception:
                pass

    def _collect_inputs(self, n):
        """🐛 2026-08-12 老倪: 收集上游节点输出 (连线 f→t, 来自 _sim_signals)"""
        ins = {}
        for lk in self.links:
            if lk.get("t") == n["id"]:
                src = self._sim_signals.get(lk.get("f"))
                if src is not None:
                    ins[lk.get("f_port", "in1")] = src
        return ins

    def _simulate_output(self, n, inputs):
        """🐛 2026-08-12 老倪: 单步每节点模拟输出 (数据流真实感, 打印在终端)
        返回格式化结果字符串; 无关节点返回 None (不打印)"""
        nm = n["name"]
        p = n.get("params", {})
        # 📦 数据源
        if "metaworld" in nm:
            return f"{p.get('frames', 4800)} 帧 · 39D state + 图像 · {p.get('active', True)}"
        # 🎯 YOLO 检测
        if "YOLO" in nm and "3D" in nm:
            return "hand=[0.402 0.521 0.155] peg=[0.150 0.730 0.030] hole=[0.152 0.654 0.129] · conf=0.97/0.99/0.98"
        # 📐 2D→3D 反投影
        if "2D→3D" in nm:
            return "反投影: u,v→ray→plane · peg3D=[0.150 0.730 0.030] (修正后)"
        # 📍 Marker 触觉
        if "Marker" in nm or "触觉" in nm:
            return "触觉4D=[0.15 0.82 0.31 -0.94] · grasp=0.15 contact=0.82 dir=(0.31,-0.94)"
        # 🔌 State Adapter
        if "State Adapter" in nm or "Adapter" in nm:
            return f"融合 {p.get('in_dim', 39)}D → {p.get('out_dim', 43)}D · 视觉39D+触觉4D"
        # 📊 obs
        if "obs" in nm.lower():
            d = p.get("dim", 43)
            return f"obs {d}D 就绪 · 双帧堆叠+触觉 · dims={p.get('dims', '39+4')}"
        # 🧠 左脑
        if "左脑" in nm:
            return "action 4D=[0.02 -0.08 0.005 0.6] · dx/dy/dz/gripper · 547K"
        # 🧠 右脑
        if "右脑" in nm:
            return "next_obs 预测 ✓ · contact=0.92 (判定: 接近接触)"
        # ❖ 接触判定
        if "接触" in nm:
            return "contact=0.92 > 阈值0.60 → 接触成立 ✓"
        # ◉ Policy
        if "Policy" in nm or "策略" in nm:
            return "合成动作 4D · 状态机转移: 接近→抓取 (contact 门控)"
        # ➤ 状态机阶段
        if nm.startswith("➤"):
            st = p.get("stage", nm.replace("➤ ", ""))
            return f"阶段「{st}」执行完成 · 转移条件满足 → 下一阶段"
        # ▶ 视频
        if "插拔视频" in nm or "视频" in nm:
            return "reports/insert_success_demo.mp4 · 67帧 · 生成完毕"
        # 📄 PDF
        if "PDF" in nm:
            return "Z700-插拔方案报告.pdf · 生成完毕"
        # 🚀 训练
        if "训练" in nm:
            return f"steps={p.get('steps', 3000)} policy={p.get('policy', 'left_right')} · 训练完成 ckpt=last"
        # 🌐 方案介绍 (2026-11-12 全删云端出口: 页面已随 datadrive.world 下线, 不再给死链)
        if "方案" in nm:
            return "方案介绍页已随云端出口删除 (datadrive.world 已下线, 本地仓库无副本)"
        return None

    def _sim_node(self, n, keep_active=False):
        """本地模拟节点执行: 标记运行中→成功, 画布实时变色
        🐛 2026-08-12 老倪: keep_active=True (单步模式) 执行后保持 step_active 金色高亮,
        由下一步 step_sim 恢复为 success; 打印每步真实输出 (节点逻辑 + 数据流模拟)"""
        t = n["type"]
        p = n.get("params", {})
        # 状态: 运行中 (青色)
        n["status"] = "running"
        item = self._items.get(n["id"])
        if item:
            item.update()
        self.canvas._scene.update()
        # 🐛 2026-08-12 老倪: 每步结果 — ①真实节点逻辑 ②数据流输出 (上游信号 → 下游)
        inputs = self._collect_inputs(n)
        try:
            from node_logic import execute_node_logic
            execute_node_logic(self, n)
        except Exception:
            pass
        out = self._simulate_output(n, inputs)
        if out is not None:
            self._log(f"  ⮕ 输出: {out}")
            self._sim_signals[n["id"]] = out
        # 🔌 2026-10-12 老倪: 「默认每个节点至少输出一个 topic; 单步 debug 肯定输出(序列化), 整体运行
        #   考虑性能不序列化 —— 单步是为了标定系统。」⇒ 单步/节点级调试走真序列化 + 写当前节点指针
        #   (数据总线视图据此金色高亮该节点输出 topic); 整体运行(▶运行)不经过本函数 ⇒ 零序列化开销。
        try:
            import ss_bus_topics as _bt
            _mode = "step" if str(label or "").startswith(("单步", "step")) else "debug"
            _rr = _bt.publish({"id": n["id"], "name": n.get("name")}, out, mode=_mode)
            _tp = ", ".join(_rr.get("topics") or [])
            _sz = len(json.dumps(_rr.get("payload"), ensure_ascii=False)) if _rr.get("serialized") else 0
            self._log("  🔌 数据总线: %s → %s (%s)" % (
                _tp, ("载荷 %d 字符已序列化" % _sz) if _rr.get("serialized") else str(_rr.get("why"))))
        except Exception as _e:                                            # noqa: BLE001
            self._log("  ⚠ 数据总线 topic 发布失败: %r" % (_e,))
        # 状态: 成功 (绿) — 单步模式保持金色高亮
        n["status"] = "step_active" if keep_active else "success"
        if item:
            item.update()
        self.canvas._scene.update()
        self._refresh_status()
        # 🐛 2026-08-15 老倪: 节点状态变化 → 唤醒/停止连线流动动画 (惰性 timer)
        #   顶层一次性拓扑执行 (_exec_topological) 期间不唤醒 — 12节点逐个 success
        #   会让连线动画逐个启动, 80ms×N 全画布重绘 = VcXsrv 狂闪。执行完统一停。
        if not getattr(self, "_topo_burst", False):
            self._wake_flow_anim_all()

    def _refresh_status(self):
        """刷新底部实时状态栏 (节点计数/运行状态/时钟)"""
        total = len(self.nodes)
        ok = sum(1 for n in self.nodes if n.get("status") == "success")
        running = sum(1 for n in self.nodes if n.get("status") == "running")
        err = sum(1 for n in self.nodes if n.get("status") == "error")
        self.lbl_node_status.setText(f"节点: {total} | 成功: {ok} | 运行中: {running} | 失败: {err}")
        if self._sim_running:
            self.lbl_sys_state.setText("▶ 仿真运行中")
            self.lbl_sys_state.setStyleSheet("color:#00d4aa; font-size:11pt; font-weight:700; background:transparent; border:none;")
        else:
            self.lbl_sys_state.setText("⏸ 待机")
            self.lbl_sys_state.setStyleSheet("color:#57606a; font-size:11pt; font-weight:600; background:transparent; border:none;")
        self.lbl_rt.setText(f"t = {self._sim_t:.2f}s · dt = {self._sim_dt}s")

    def _seq_from_file(self):
        """🔢 exec.order 兜底: 模块没拿到就直读唯一依据画布 (老倪 2026-12-04)"""
        _o = getattr(self, "_exec_order", None) or []
        if _o:
            return _o
        try:
            _cp = os.path.join(_repo_root_path(),
                               "data/database/zmax/sources/canvas/state_space_obs.json")
            _c = json.load(open(_cp, encoding="utf-8"))
            _o = [str(x) for x in ((_c.get("exec") or {}).get("order") or [])]
            _nm = [str(x) for x in ((_c.get("exec") or {}).get("names") or [])]
            if _o:
                self._exec_order = _o
            if _nm:
                self._exec_names = _nm
        except Exception:
            _o = []
        return _o

    def _topo_sort(self):
        """DAG 拓扑排序 (连线确定执行顺序)

        🔢 2026-12-04: 画布带 exec.order (VEH.5.01→86) 时优先按编号执行 —— 单线程一口一个节点;
        环境变量 ZMAX_EXEC_SEQ=0 可强制回到拓扑序 (回退开关)。
        """
        _seq = self._seq_from_file()
        if _seq and _os_mod.environ.get("ZMAX_EXEC_SEQ", "1") != "0":
            _ids = {n["id"] for n in self.nodes}
            _ord = [i for i in _seq if i in _ids]
            _ord += [n["id"] for n in self.nodes if n["id"] not in _ord]
            return _ord
        adj = {n["id"]: [] for n in self.nodes}
        indeg = {n["id"]: 0 for n in self.nodes}
        for l in self.links:
            if l["f"] in adj and l["t"] in adj:
                adj[l["f"]].append(l["t"])
                indeg[l["t"]] += 1
        q = [nid for nid, d in indeg.items() if d == 0]
        order = []
        while q:
            nid = q.pop(0)
            order.append(nid)
            for m in adj[nid]:
                indeg[m] -= 1
                if indeg[m] == 0:
                    q.append(m)
        # 剩余 (有环) 追加
        for n in self.nodes:
            if n["id"] not in order:
                order.append(n["id"])
        return order

    def _kill_train_processes(self):
        """⏹ 统一停止训练进程/容器 (2026-08-12 修复: 训练走 sudo docker run → 容器内
        python 是 root, 普通用户 pkill 无权限杀不掉 → sudo pkill + docker kill 双保险)"""
        import subprocess as _sp
        for pat in ("lerobot.scripts.lerobot_train", "train_awe_zflow",
                    "train_vla_touch", "train_yolo", "distill_expert",
                    "tools.cicd_pipeline"):
            try:
                _sp.run(["sudo", "-n", "pkill", "-9", "-f", pat],
                        capture_output=True, timeout=8)
            except Exception:
                pass
        # 🐳 docker kill: 容器内 python 进程是 root, pkill 只能杀 docker run 客户端,
        # 容器照样跑 → 直接 kill 容器 (daemon 执行, 无权限问题)
        try:
            out = _sp.run(["sudo", "-n", "docker", "ps", "-q",
                           "--filter", "ancestor=zmax-std:1.0"],
                          capture_output=True, text=True, timeout=10).stdout or ""
            for cid in out.split():
                _sp.run(["sudo", "-n", "docker", "kill", cid],
                        capture_output=True, timeout=10)
        except Exception:
            pass

    def on_stop(self):
        """studio 停止按钮 → simulink 停止 (2026-08-12: 原方法缺失, studio hasattr 静默失败)"""
        self.stop_sim()

    def stop_sim(self):
        # 🛑 AR 双臂播放中按「■ 停止」⇒ 必须先解掉播放态, 否则按钮被"只读"拦着会显示错态
        if getattr(self, "_ar_play_on", False):
            try:
                import json as _j9
                import time as _t9
                _r9 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
                with open(os.path.join(_r9, "zmax_data/ss_live/ar_play.json"), "w", encoding="utf-8") as _f9:
                    _j9.dump({"ts": _t9.time(), "action": "stop", "by": "simulink.stop",
                              "src": "AR场景"}, _f9, ensure_ascii=False)
            except Exception:                                      # noqa: BLE001
                pass
            self._ar_play_on = False
            self._ar_started_at = ""
            self._log("⏹ 停止 AR 双臂播放 (已写 ar_play.json action=stop, 页面收到就停)")
        self._ui_run_publish(False)          # 2026-10-19: 停止 ⇒ 观察窗口立刻"没力"
        # 🐛 2026-09-09 🔄重启崩溃根因修复: 真实化引擎 daemon 线程必须真停 —
        #   置 _abort → run 循环退出 → 轮询 join (≤10s), 否则 🔄重启立即开新引擎 =
        #   双 metaworld env 并发 mujoco C segfault (崩溃日志: reset_model segfault 实锤)
        _rs = getattr(self, "_real_sim_ref", None) or getattr(self, "_ss_last_sim", None)
        if _rs is not None:
            try:
                _rs._abort = True
            except Exception:
                pass
        _fut = getattr(self, "_real_future", None)
        if _fut is not None:
            try:
                from PyQt5.QtWidgets import QApplication as _QA2
                _app2 = _QA2.instance()
                for _i in range(200):          # ≤10s 轮询 (UI 不冻结, 同 worker 停止模式)
                    if _fut.done():
                        break
                    if _app2 is not None:
                        _app2.processEvents()
                    time.sleep(0.05)
            except Exception:
                pass
            self._real_future = None
        # 🎥 真实化运行中 (2026-09-04): 停轮询 — daemon 线程已被置 abort 并 join 完成
        _pt = getattr(self, "_real_poll_timer", None)
        if _pt is not None:
            try:
                _pt.stop()
            except Exception:
                pass
        self._sim_running = False
        self._timer.stop()
        # 🧮 状态空间仿真播放中 → 立即结束 (2026-08-18)
        if hasattr(self, "_ss_timer") and self._ss_timer is not None and self._ss_timer.isActive():
            self._ss_timer.stop()
            try:
                self._ss_finish()
            except Exception:
                pass
        # 🐛 2026-08-15 老倪: "屏幕还是闪烁" — 停止时也停所有连线动画
        try:
            self._stop_all_flows()
        except Exception:
            pass
        # 2026-08-05 老倪: "运行点击之后停止按钮怎么变灰了" — 真实流程运行时 btn_stop
        # 应可用, 且点击后要真能终止训练 (原来只停仿真 timer 不碰 worker)
        w = getattr(self, "_worker", None)
        if w is not None and w.isRunning():
            self._kill_train_processes()
            try:
                # 2026-08-05 修复: 阻塞 wait 卡死 UI — 改 processEvents 轮询 (最大 10s,
                # 期间界面可拖动/日志刷新, 老倪: 怎么又卡死了)
                from PyQt5.QtWidgets import QApplication as _QA
                _app = _QA.instance()
                for _i in range(200):
                    if not w.isRunning():
                        break
                    if _app is not None:
                        _app.processEvents()
                    time.sleep(0.05)
            except Exception:
                pass
            self._flow_queue = []
            self._log("⏹ 已终止训练进程 (worker 已停止)")
        if not self._ar_playing():          # AR 双臂播放中: 运行按钮由 _ar_play_ui 唯一写
            self.btn_run.setText("▶ 运行")
            self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        # 2026-08-06 老倪: 手动停止 → 停流程时钟
        fc = getattr(self, "_flow_clock", None)
        if fc is not None:
            fc.stop()
        self._log(f"⏹ 仿真停止 · t = {self._sim_t:.2f}s")
        self._refresh_status()
        self._tutorial_on_action("stop")

    def restart_sim(self):
        """🔄 重启 (2026-09-09 老倪两次纠正 "一点重启又跳到运行"): 停止 → 清状态空间/
        仿真缓存 → 复位待命。**永不自动运行** — 要跑请点 ▶ 运行 (▶ 在停止态即从头重跑;
        重启增量价值 = 清缓存强制引擎重跑, 不用时点 ▶ 会复用旧轨迹)"""
        self._log("🔄 重启: 停止当前仿真…")
        try:
            self.stop_sim()
        except Exception as _e:
            self._log(f"⚠️ 重启: 停止阶段异常 {_e}")
        # 清引擎/播放/单步缓存 (start 时强制重跑)
        for _a in ("_ss_step_tr", "_ss_step_order", "_ss_last_sim", "_ss_trace", "_sim_tr", "_ss_timer"):
            if hasattr(self, _a):
                setattr(self, _a, None)
        self._ss_step_idx = 0
        for _n in self.nodes:
            _n.pop("status", None)
        try:
            self.canvas._scene.update()
        except Exception:
            pass
        self._log("🔄 重启: 已复位待命 (点 ▶ 运行 开始新仿真)")

    def _ss_is_observer(self, node):
        """🔭 观察器/质量门节点 (回路外): 单步/播放链排除 — 执行它们 = 自动弹窗
        (直方图/归因/3D/操作视频/波形) 或自动跑用例 (Test) → GUI 卡顿窗口轰炸
        (2026-09-09 老倪实锤: 单步走到观察器 4 窗叠开 studio.py not responding);
        观察器语义 = 用户手动双击才打开"""
        p = node.get("params", {})
        return bool(p.get("viz_kind") or p.get("verif_layer"))

    def _ss_node_cap_level(self, node):
        """节点所属功能层级 (按所在 row_bg 色带): L4行=4 / L3行=3 / L2行=2 /
        基础·回路外行(数据源/大模型/验证/可视化)=0 恒包含 (2026-09-09 档位过滤单步/播放链)"""
        y = node.get("y", 0)
        try:
            for b in self.nodes:
                if b.get("type") != "row_bg":
                    continue
                by = b.get("y", 0)
                if by <= y < by + b.get("h", 0):
                    nm = b.get("name", "")
                    if "L4" in nm:
                        return 4
                    if "L3" in nm:
                        return 3
                    if "L2" in nm:
                        return 2
                    return 0
        except Exception:
            pass
        return 0

    def _ss_cap_num(self):
        """当前能力档位 → 数值 (L2=2/L3=3/L4=4/L5=5; L4D 已并入 L4; 默认 2=插装)"""
        _cl = str(getattr(self, "_cap_level", "") or "").upper()
        _cl = {"L4D": "L4"}.get(_cl, _cl)
        return {"L2": 2, "L3": 3, "L4": 4, "L5": 5}.get(_cl, 2)

    def _by_id(self, nid):
        for n in self.nodes:
            if n["id"] == nid:
                return n
        return None

    # ── 导入/导出 (与 web 一致) ──
    def _dialog_ss(self):
        """🎨 对话框 QSS — 按当前主题动态生成 (2026-08-05 修复: 原 DIALOG_SS 是类常量
        硬编码浅色黑字 #1f2328, switch_theme 只替换 widget QSS 不更新常量 → 深色主题下
        消息框/文件框永远黑字看不清)"""
        pal = self._pal()
        bg, inp, bd, tx = pal["bg"], pal["input"], pal["border"], pal["text"]
        tx2 = pal["text2"]
        return f"""
        QFileDialog {{ background:{bg}; color:{tx}; }}
        QFileDialog QLabel {{ color:{tx}; font-size:11pt; }}
        QFileDialog QLineEdit {{ background:{inp}; color:{tx}; border:1px solid {bd}; border-radius:4px; padding:4px 8px; }}
        QFileDialog QComboBox {{ background:{inp}; color:{tx}; border:1px solid {bd}; border-radius:4px; padding:4px; }}
        QFileDialog QComboBox QAbstractItemView {{ background:{bg}; color:{tx}; selection-background-color:#00d4aa44; }}
        QFileDialog QListView, QFileDialog QTreeView {{ background:{bg}; color:{tx}; border:1px solid {bd}; }}
        QFileDialog QListView::item:selected, QFileDialog QTreeView::item:selected {{ background:#00d4aa44; color:{tx}; }}
        QFileDialog QHeaderView {{ background:{bg}; color:{tx}; }}
        QFileDialog QHeaderView::section {{ background:{inp}; color:{tx}; border:none; border-right:1px solid {bd}; padding:4px 8px; font-weight:600; }}
        QFileDialog QPushButton {{ background:{inp}; color:{tx}; border:1px solid {bd}; border-radius:4px; padding:5px 14px; }}
        QFileDialog QPushButton:hover {{ border-color:#00d4aa; color:#00d4aa; }}
        QMessageBox {{ background:{bg}; color:{tx}; }}
        QMessageBox QLabel {{ color:{tx}; font-size:11pt; }}
        QMessageBox QPushButton {{ background:{inp}; color:{tx}; border:1px solid {bd}; border-radius:4px; padding:6px 18px; font-size:11pt; min-width:70px; }}
        QMessageBox QPushButton:hover {{ border-color:#00d4aa; color:#00d4aa; }}
        QMessageBox QPushButton:default {{ border-color:#00d4aa; }}
        """

    def _qmsg(self, title, text, kind="info", yes_no=False):
        """统一深色主题消息框 (QMessageBox 为 Qt 自绘, setStyleSheet 直接生效)"""
        mb = QMessageBox(self)
        mb.setWindowTitle(title)
        mb.setText(text)
        mb.setStyleSheet(self._dialog_ss())
        if yes_no:
            mb.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            mb.setDefaultButton(QMessageBox.No)
        else:
            mb.setStandardButtons(QMessageBox.Ok)
        if kind == "warning":
            mb.setIcon(QMessageBox.Warning)
        elif kind == "critical":
            mb.setIcon(QMessageBox.Critical)
        else:
            mb.setIcon(QMessageBox.Information)
        return mb.exec_()

    def _qmsg_yes(self, title, text):
        """深色主题 是/否 确认框 → True=是"""
        return self._qmsg(title, text, kind="info", yes_no=True) == QMessageBox.Yes

    def _qmsg_info(self, title, text):
        """深色主题 信息框"""
        self._qmsg(title, text, kind="info")

    def export_flow(self):
        flow = {"format": "zmax-simulink", "version": "1.0", "name": "untitled",
                "sim": {"dt": self._sim_dt, "t_end": self._sim_t_end, "solver": "fixed-step"},
                "nodes": self.nodes, "links": self.links}
        if not self.nodes:
            self._qmsg_info("💾 另存为", "画布为空, 没有可保存的内容")
            return
        from PyQt5.QtWidgets import QFileDialog
        # 默认保存到仓库 flows/ 目录 (与 cicd_workflow.json 同目录), 文件名含时间戳防覆盖
        flows_dir = os.path.join(_repo_root_path(), "flows")
        os.makedirs(flows_dir, exist_ok=True)
        default_name = f"flow_{time.strftime('%Y%m%d_%H%M%S')}.json"
        dlg = QFileDialog(self, "💾 另存为工作流", os.path.join(flows_dir, default_name), "JSON (*.json)")
        dlg.setAcceptMode(QFileDialog.AcceptSave)
        dlg.setStyleSheet(self._dialog_ss())
        dlg.setOption(QFileDialog.DontUseNativeDialog, True)  # 强制用 Qt 对话框, 应用深色样式
        if dlg.exec_() == QFileDialog.Accepted:
            path = dlg.selectedFiles()[0]
            if not path.endswith(".json"):
                path += ".json"
            with open(path, "w", encoding="utf-8") as f:
                json.dump(flow, f, ensure_ascii=False, indent=2)
            self._log(f"💾 已另存为: {path} ({len(flow['nodes'])}节点 {len(flow['links'])}连线, 含位置坐标)")
            self._tutorial_on_action("save")
            # 🆕 保存成功气泡提示 (深色主题白字, 2026-08-05)
            try:
                gp = self._action_anchor(self.btn_save)
                self._show_bubble(gp, f"✅ 已保存: {os.path.basename(path)}\n"
                                      f"{len(flow['nodes'])} 节点 · {len(flow['links'])} 连线 · 位置已记录\n"
                                      f"随时点「📂 加载」恢复此布局", ms=5000)
            except Exception:
                pass

    def import_flow(self):
        from PyQt5.QtWidgets import QFileDialog
        flows_dir = os.path.join(_repo_root_path(), "flows")
        os.makedirs(flows_dir, exist_ok=True)
        dlg = QFileDialog(self, "📂 加载工作流", flows_dir, "JSON (*.json)")
        dlg.setAcceptMode(QFileDialog.AcceptOpen)
        dlg.setStyleSheet(self._dialog_ss())
        dlg.setOption(QFileDialog.DontUseNativeDialog, True)
        if dlg.exec_() == QFileDialog.Accepted:
            path = dlg.selectedFiles()[0]
            try:
                flow = json.load(open(path, encoding="utf-8"))
                self.load_flow(flow)
                self._log(f"📂 已加载: {path} ({len(flow.get('nodes', []))}节点 {len(flow.get('links', []))}连线)")
                # 🆕 加载成功气泡提示 (深色主题白字)
                try:
                    gp = self._action_anchor(self.btn_load)
                    self._show_bubble(gp, f"✅ 已加载: {os.path.basename(path)}\n"
                                          f"{len(flow.get('nodes', []))} 节点 · {len(flow.get('links', []))} 连线\n"
                                          f"节点位置与连线已恢复", ms=5000)
                except Exception:
                    pass
            except Exception as ex:
                self._qmsg_info("加载失败", str(ex))

    def _mw_build_project(self, flow):
        """把刚加载的画布 flow 形成**中间件完整工程** (每节点一个模块 + 总线路由)。

        🧩 2026-10-17 老倪: 「加载工程的时候, 能够读取状态空间工程的 JSON 配置连线文件, 形成完整工程」
        失败不阻断画布: 只记日志并置 self.mw_project=None。
        """
        try:
            old = getattr(self, "mw_project", None)
            if old is not None:
                try:
                    old.close()
                except Exception:                                          # noqa: BLE001
                    pass
            import sys as _s
            _root = _os_mod.path.abspath(_os_mod.path.join(
                _os_mod.path.dirname(_os_mod.path.abspath(__file__)), "..", ".."))
            _src = _os_mod.path.join(_root, "src")
            if _src not in _s.path:
                _s.path.insert(0, _src)
            from lerobot.middleware import load_project as _lp             # noqa: PLC0415
            prj = _lp(canvas=flow, ensure_modules=True, quiet=True)
            self.mw_project = prj
            st = prj.stats()
            _log = getattr(self, "_log", None)
            if callable(_log):
                _log("🧩 中间件工程已形成: %d 节点 · %d 连线 · %d 个节点模块就位 · 总线 %s"
                     % (st["nodes"], st["links"], st["module_ok"],
                        prj.bus_info.get("backend")))
        except Exception as e:                                            # noqa: BLE001
            self.mw_project = None
            _log = getattr(self, "_log", None)
            if callable(_log):
                _log("⚠️ 中间件工程加载失败: %s: %s" % (type(e).__name__, e))

    def load_flow(self, flow):
        self.clear()
        # 🔢 2026-12-04 老倪: 单线程按画布编号 01→86 依次执行 (画布 exec.order 优先于拓扑)
        _no = [str(x) for x in (((flow or {}).get("exec") or {}).get("order") or [])]
        if _no:
            self._exec_order = _no          # 🔢 只在新画布确实带顺序时才覆盖 (工程存档可能不带 exec 段)
        else:
            self._exec_order = getattr(self, "_exec_order", None) or []
        _nn = [str(x) for x in (((flow or {}).get("exec") or {}).get("names") or [])]
        if _nn:
            self._exec_names = _nn
        self._exec_mode = str(((flow or {}).get("exec") or {}).get("mode") or "")
        for n in flow.get("nodes", []):
            node = dict(n)
            # 🐛 2026-08-22 老倪"字大框小": JSON 里固化 w=150/180 旧尺寸, setdefault
            #   被旧值压制 → 字体已放大但框没变大。强制普通节点最小 240×84 (row_bg 保留自定义)。
            if node.get("type") != "row_bg":
                _w = node.get("w") or 0
                _h = node.get("h") or 0
                node["w"] = max(_w, DW)      # 🎨 2026-09-12: 240→DW(280), 与统一字号配套
                node["h"] = max(_h, DH)
                # 🎨 2026-09-12 老倪「不裁字」: 名字放不下就按统一字号把框撑到放得下 (≤380px)
                try:
                    _before = node["w"]
                    if autofit_node_width(node):
                        _fit_n = getattr(self, "_autofit_n", 0) + 1
                        self._autofit_n = _fit_n
                        self._autofit_log = getattr(self, "_autofit_log", [])
                        if len(self._autofit_log) < 6:
                            self._autofit_log.append(f"{node.get('name','')[:16]}: {_before}→{node['w']}px")
                except Exception:
                    pass
            else:
                node.setdefault("w", 240)
                node.setdefault("h", DH)
            node.setdefault("params", {})
            node.setdefault("inputs", [{"id": "in1", "label": "in", "dtype": "any"}])
            node.setdefault("outputs", [{"id": "out1", "label": "out", "dtype": "any"}])
            self.nodes.append(node)
            item = SimNodeItem(node, self)
            self._items[node["id"]] = item
            self.canvas._scene.addItem(item)
        for l in flow.get("links", []):
            self.links.append(dict(l))
        # 🧩 2026-10-17 老倪「加载工程的时候, 能够读取状态空间工程的 JSON 配置连线文件, 形成完整工程」
        #   画布一加载完就把中间件工程建起来: 每个节点一个模块, 端口/连线 = 总线路由表。
        self._mw_build_project(flow)
        # 🐛 2026-08-22 老倪: 统一左移 row_bg, 模型名区固定 250px 宽 (不遮挡节点列)
        #   (状态空间/原子条件等 JSON 画布 row_bg x=-20, 节点 x=100/0 → 模型名区仅 112px 被节点盖住)
        try:
            _fns = [n for n in self.nodes if n.get("type") != "row_bg"]
            if _fns:
                _minx = min(n.get("x", 0) for n in _fns)
                for n in self.nodes:
                    if n.get("type") == "row_bg":
                        _oldx = n.get("x", 0)
                        _newx = _minx - 266
                        if _newx != _oldx:
                            n["x"] = _newx
                            n["w"] = n.get("w", 240) + (_oldx - _newx)  # 右界不变, 宽度左扩
                            _it = self._items.get(n["id"])
                            if _it is not None:
                                _it.setPos(_newx, n.get("y", 0))
                                _it.w = n["w"]
        except Exception:
            pass
        self._draw_links()
        self.canvas._scene.update()
        self._update_back_btn()

    def clear(self):
        self._clear_model_rows()          # 先清五模型背景条 (2026-08-05)
        # 🐛 2026-08-15 老倪: 清画布前先停掉所有连线流动 timer — 否则旧 item 的 QTimer
        #   还在跑 (VcXsrv 下 80ms 重绘 + 跨线程析构 → 崩溃 SIGSEGV)
        for li in getattr(self, "_link_items", []):
            try:
                t = getattr(li, "_anim_timer", None)
                if t is not None and t.isActive():
                    t.stop()
            except Exception:
                pass
        self.canvas._scene.clear()
        # 🐛 2026-08-18: 清 hover 集合 — 旧 item wrapper 悬挂, hover timer 访问已删
        # C++ item → it.scene() SIGSEGV (try/except 抓不住 C 层崩)
        try:
            self.canvas._hover_items = set()
        except Exception:
            pass
        self.nodes = []
        self.links = []
        self._items = {}
        self._link_items = []
        # ↩️ 新画布 = 旧撤销栈作废 (2026-08-07: 避免撤销到上一个模板的节点)
        self._undo_stack = []

    # ── 🎨 Model Zoo: 5 行彩色背景 node (row_bg) + 左侧大字模型名 (2026-08-05 老倪) ──
    def _clear_model_rows(self):
        """删除背景行 row_bg 节点 (真节点, 随 clear 一起清)"""
        for n in list(self.nodes):
            if n.get("type") == "row_bg":
                try:
                    it = self._items.get(n["id"])
                    if it is not None:
                        self.canvas._scene.removeItem(it)
                        self._items.pop(n["id"], None)
                    self.nodes.remove(n)
                except Exception:
                    pass
        self._model_row_items = []

    def _draw_model_rows(self, row_names, row_h=260, col_w=300,
                         base_x=120, base_y=80, n_cols=10):
        """在画布插入 N 个背景行 row_bg 节点 (真节点, 可右键编辑).
        row_names: 每行模型名 (大字) → 生成 name='🎨 {名}' bg=预设色 的 row_bg 节点,
        宽 = 整行跨度, 高 = 行高; 双击/右键参数框可改名改色
        ⚠️ 2026-08-07: 网格列距 260→200 (五模型布局补全后最右 x=1920),
        背景行 col_w/n_cols 必须与 layout 一致, 否则背景带与节点行错位/超宽"""
        self._clear_model_rows()
        # ↩️ 背景行批量添加不逐条入撤销栈 (整体布局操作)
        old_undo = getattr(self, "_suspend_undo", False)
        self._suspend_undo = True
        palette = {
            "YOLO 3D": "#3a5a7a", "ACT": "#26418f", "SmolVLA": "#8f6a26",
            "SmolVLA+LEW": "#1f7a4d", "VLA-Touch": "#6a2d8f", "AWE": "#8f2d4d",
            "MLP 蒸馏": "#2d6a8f", "官方专家": "#8f8a3d",  # 🏆 专家=金色(真值锚点)
        }
        x0 = base_x - 266          # 🐛 2026-08-22 老倪: -140→-266, 模型名区固定250px宽(右界=base_x-8=112<120)
        w = (base_x + n_cols * col_w + 120) - x0
        for r, name in enumerate(row_names):
            y0 = base_y + r * row_h - 20
            bg = palette.get(name, "#26418f")
            n = self.add_node("row_bg", f"🎨 {name}", x0, y0,
                              {"bg": bg, "model": name, "desc": "背景行: 右键改名/改色"})
            n["w"] = int(w)
            n["h"] = row_h - 16
            it = self._items.get(n["id"])
            if it is not None:
                it.w = int(w)          # ⚠️ 必须同步 item 尺寸 (boundingRect 用 item.w/h,
                it.h = row_h - 16      #    不同步 → 只渲染 150×50 深色小块 = "黑色块" bug)
                it.setZValue(1)        # 背景低于节点(z=10): 点空白命中背景行, 点节点命中节点
                it.update()
        self._suspend_undo = old_undo
        self.canvas._scene.update()
        # 🐛 2026-08-22 老倪: 大字区加宽左移(x0=-140)后, 初始视图滚到最左才能看全模型名
        try:
            _sb = self.canvas.horizontalScrollBar()
            _sb.setValue(_sb.minimum())
        except Exception:
            pass
        self._model_row_items = []   # 真节点由 nodes 持有, 无需单独引用

    def _sync(self):
        """节点变更 → 通知主窗口 (可用于推送 web /api/comfy/task)"""
        try:
            cb = getattr(self, "flow_synced", None) or getattr(self.window(), "on_flow_sync", None)
            if cb:
                cb({"format": "zmax-simulink", "nodes": self.nodes, "links": self.links})
        except Exception:
            pass

    def _log(self, msg):
        # 🛠 2026-09-18 (**core dump 实证的崩溃根因收口**): 本方法原来**直接** `self.log_box.append(msg)`,
        #   一旦从后台线程调用 (例: 📺 输入图像窗口的重连线程 `_recover_bg` → `module._log`) 就是
        #   **跨线程操作 QTextEdit**。实测两连崩 (06:53:40 / 07:05:53) 的栈顶就是
        #   QTextEdit::paintEvent → QTextEngine::shapeText → hb_shape → QFontEngineFT::recalcAdvances
        #   (gdb 读 /tmp/core.python.82728 得到), 伴随 Qt 告警 "Cannot queue arguments of type
        #   'QTextCursor'" —— 同文件 `_safe_log` 早就为这个原因存在, 但 `_log` 本体没设防。
        #   修法 = 收口在这一个方法里: ①文件留档总是写 (与 GUI 无关) ②非主线程一律排队回主线程
        #   再 append (禁止任何调用方跨线程碰文本控件, 也不需要各调用方各写一套)。
        try:
            with open("/tmp/simulink_log.txt", "a", encoding="utf-8") as _f:
                _f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
        except Exception:
            pass
        try:
            import threading as _th
        except Exception:                                                      # noqa: BLE001
            _th = None
        if _th is not None and _th.current_thread() is not _th.main_thread():
            try:
                from PyQt5.QtCore import QMetaObject, Qt, Q_ARG
                QMetaObject.invokeMethod(self.log_box, "append", Qt.QueuedConnection, Q_ARG(str, msg))
            except Exception:                                                  # noqa: BLE001
                pass
            return
        self.log_box.append(msg)
        self.log_box.verticalScrollBar().setValue(self.log_box.verticalScrollBar().maximum())

    def _safe_log(self, msg):
        """🛡 后台线程安全日志 (2026-08-06: _auto_finalize_work 等 threading.Thread 直接
        _log → 跨线程操作 QTextEdit → GUI 崩溃! 用 QMetaObject 队列调用回主线程)"""
        try:
            from PyQt5.QtCore import QMetaObject, Qt, Q_ARG
            QMetaObject.invokeMethod(self.log_box, "append", Qt.QueuedConnection,
                                     Q_ARG(str, msg))
            QMetaObject.invokeMethod(self.log_box.verticalScrollBar(), "setValue",
                                     Qt.QueuedConnection,
                                     Q_ARG(int, self.log_box.verticalScrollBar().maximum()))
        except Exception:
            pass

    # ── 📺 外部训练日志监视 (2026-08-06 老倪: 命令行训练, GUI 终端也要有东西) ──
    def _start_ext_log_watch(self):
        """监视命令行训练日志文件 → 过滤关键行 → append 到 log_box"""
        self._ext_log_pos = {p: 0 for p in ("/home/xspace/zmax_train4.log",
                                            "/home/xspace/zmax_deliver_latest.log")}
        if getattr(self, "_ext_log_timer", None) is None:
            from PyQt5.QtCore import QTimer as _QT
            self._ext_log_timer = _QT(self)
            self._ext_log_timer.timeout.connect(self._poll_ext_log)
        self._ext_log_timer.start(2000)

    def _poll_ext_log(self):
        """每 2s: 读外部训练日志新行, 过滤关键行 (loss/进度/完成) 显示"""
        _keep = ("loss", "step=", "✅", "❌", "===", "完成", "📈", "训练",
                 "epoch", "it/s", "step/s", "curve")
        try:
            for p, pos in list(getattr(self, "_ext_log_pos", {}).items()):
                if not os.path.exists(p):
                    continue
                sz = os.path.getsize(p)
                if sz <= pos:
                    continue
                with open(p, encoding="utf-8", errors="replace") as f:
                    f.seek(pos)
                    chunk = f.read()
                self._ext_log_pos[p] = sz
                for ln in chunk.splitlines():
                    if not ln.strip() or ln.startswith("+ "):
                        continue
                    if any(k in ln for k in _keep):
                        self.log_box.append(ln.rstrip()[:200])
            # 日志区自动滚底
            self.log_box.verticalScrollBar().setValue(
                self.log_box.verticalScrollBar().maximum())
            # ⚙ 2026-08-08 老倪: 训练中终端要看到状态 — 动态检测 lerobot_train 进程 + 进度 (去重)
            #   ⚡ 2026-11-14: 该函数在「点节点 → 右键菜单」路径上被调用, 必须极轻: 0.3s 节流 + 无子进程
            _t2 = time.time()
            if _t2 - float(getattr(self, "_ext_poll_t", 0.0) or 0.0) >= 0.3:
                self._ext_poll_t = _t2
                self._poll_train_state()
        except Exception:
            pass

    def _poll_train_state(self):
        """每 2s: 检测训练进程 → 日志框显示「训练中: 目录 · 步数」; 开始/结束各提示一次"""
        # ⚡ 2026-11-14: 原来这里每拍 spawn `pgrep`(UI 线程同步等 5s 超时), 偶发卡死 ⇒ 点节点整窗冻住。
        #    改成纯 /proc 扫描(无子进程, ~2ms) + 2s 节流。
        _t_now = time.time()
        if _t_now - float(getattr(self, "_train_poll_t", 0.0) or 0.0) < 2.0:
            return
        self._train_poll_t = _t_now
        root = self._repo_root()
        _running = _has_proc("lerobot_train")
        _state = ""
        if _running:
            _dirs = sorted(glob.glob(os.path.join(root, "outputs", "train", "*", "checkpoints")),
                           key=os.path.getmtime)
            if _dirs:
                d = _dirs[-1]
                _steps = [int(b) for b in os.listdir(d) if b.isdigit()]
                _mx = max(_steps) if _steps else 0
                _name = os.path.basename(os.path.dirname(d))
                # 🐛 2026-08-08 老倪: 日志就一句话 — 加详细: 总步数(config)/百分比/loss
                _total = 0
                _cf = os.path.join(root, f"config_{_name}.yaml")
                if os.path.exists(_cf):
                    import re as _re
                    m = _re.search(r"^steps:\s*(\d+)", open(_cf, encoding="utf-8").read(), _re.M)
                    _total = int(m.group(1)) if m else 0
                _pct = f"{_mx / _total * 100:.0f}%" if _total else "?"
                _loss = ""
                _pol = _name.split("_")[0]  # smolvla_peg_long2 → smolvla
                _cvf = os.path.join(root, "reports", f"train_curve_{_pol}.json")
                try:
                    _cv = json.load(open(_cvf, encoding="utf-8")).get("curve") or []
                    if _cv and os.path.getmtime(_cvf) > os.path.getmtime(d):
                        _loss = f" · loss {_cv[-1][1]:.4f}"
                except Exception:
                    pass
                _state = f"⚙ 训练中: {_name} · 步 {_mx}/{_total or '?'} ({_pct}){_loss}"
        _prev = getattr(self, "_last_train_state", "")
        if _state and _state != _prev:
            self._safe_log(_state)
        elif not _state and _prev:
            self._safe_log("✅ 训练完成")
        self._last_train_state = _state

    def _toggle_log_box(self):
        """📋 底部日志区 折叠/展开 (2026-08-06 老倪: 下面的终端窗口也要能隐藏)"""
        if self.log_box.isVisible():
            self.log_box.setVisible(False)
            self.btn_log_toggle.setText("▶ 展开")
            self.btn_log_toggle.setToolTip("展开底部日志区")
        else:
            self.log_box.setVisible(True)
            self.btn_log_toggle.setText("◀")
            self.btn_log_toggle.setToolTip("隐藏底部日志区")

    # ── 📡 实时采集轮询 (后台线程, 不卡 UI) ──

    def _open_page_window(self, url, title_key, profile_name, tag):
        """开一个**独立浏览器窗口**并搬回控制台那块屏 (与「🧩 场景叠加」同一套已实测的做法)

        为什么必须独立 profile (两条都是实测, 不是猜):
          ① 不带独立 profile 时, 新窗请求会被**已经在跑的 chromium 实例吞掉** —— 页面变成别的
             窗口里的一个后台标签, 看不见也搬不了屏(老倪:"网页还是没打开");
          ② 本机 chromium 是 **snap(受限)** —— profile 放 ~/.cache 会被拒(浏览器自己报
             `Failed to create .../SingletonLock` + `Failed to create a ProcessSingleton`),
             进程起来又静默退出。⇒ profile 只能放 snap 允许写的 `~/snap/chromium/common/<名字>`。

        返回 (bool 成功, str 说明)。调用方负责自己在后台线程里跑(本函数会 sleep ~12s)。
        """
        # 🔴 2026-09-27: 本模块**没有**模块级 `subprocess`(LSP + 运行时 hasattr 双实证:
        #   "module 有 subprocess 吗 = False") —— 必须显式导入, 否则下面每句 subprocess.* 都 NameError。
        import shutil, subprocess

        def _studio_geo():
            """控制台那块屏的位置尺寸 —— 页面要跟控制台并排看, 不能落到另一块屏"""
            try:
                _g = subprocess.run(["wmctrl", "-lG"], capture_output=True, text=True,
                                    timeout=4).stdout
                for _ln in _g.splitlines():
                    if "XSpace ZMAX" in _ln:
                        _p = _ln.split(None, 7)
                        return (int(_p[2]), int(_p[3]), int(_p[4]), int(_p[5]))
            except Exception:
                pass
            return None

        geo = _studio_geo()
        # ① 已有同类窗口 ⇒ 直接搬屏+最大化+置前, 不关不重开 (秒回)
        try:
            _l = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True, timeout=4).stdout
            _ex = [_ln.split(None, 1)[0] for _ln in _l.splitlines() if title_key in _ln]
        except Exception:
            _ex = []
        if _ex:
            for _w in _ex:
                if geo:
                    subprocess.run(["wmctrl", "-i", "-r", _w, "-e", "0,%d,%d,%d,%d" % geo],
                                   timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                subprocess.run(["wmctrl", "-i", "-r", _w, "-b", "add,maximized_vert,maximized_horz"],
                               timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                subprocess.run(["wmctrl", "-i", "-a", _w], timeout=5,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True, "复用已在的「%s」窗口并置前 (%d 个) — 没重开, 秒回" % (title_key, len(_ex))
        # ② 起独立实例 (snap 可写 profile ⇒ 必须新建窗口)
        _snapcommon = os.path.join(os.path.expanduser("~"), "snap", "chromium", "common")
        _prof = (os.path.join(_snapcommon, profile_name) if os.path.isdir(_snapcommon) else
                 os.path.join(os.path.expanduser("~"), ".cache", profile_name))
        try:
            os.makedirs(_prof, exist_ok=True)
        except Exception:
            pass
        _common = ["--user-data-dir=" + _prof, "--no-first-run", "--no-default-browser-check"]
        tried = []
        for exe, flags in (("chromium", ["--new-window", "--start-maximized"] + _common),
                           ("chromium-browser", ["--new-window", "--start-maximized"] + _common),
                           ("google-chrome", ["--new-window", "--start-maximized"] + _common),
                           ("firefox", ["--new-window"])):
            p = shutil.which(exe)
            if not p:
                continue
            # 🔴 2026-09-27 真根因(实测复现): snap 版 chromium 要能连**会话 D-Bus** 才能让 snapd
            #   建好 cgroup; 控制台带 `DBUS_SESSION_BUS_ADDRESS=disabled:` 起时, chromium 报
            #   "<...scope> is not a snap cgroup for tag snap.chromium.chromium" 后静默退出(exit 1, 零窗口)。
            _cmd = [p] + flags + [url]
            _env = _zmax_sane_env()
            try:
                _bf = open("/tmp/zmax_page_browser.log", "ab")   # 浏览器输出留证(起不来能看到原因)
                subprocess.Popen(_cmd, stdout=_bf, stderr=subprocess.STDOUT,
                                 start_new_session=True, env=_env)
                tried.append(exe + "(新窗最大化)")
                break
            except Exception:
                continue
        if not tried:
            for _cmd in (["xdg-open", url], ["gio", "open", url]):
                try:
                    if subprocess.run(_cmd, timeout=20, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL).returncode == 0:
                        tried.append(_cmd[0])
                        break
                except Exception:
                    continue
        if not tried:
            return False, "没找到可用浏览器 (xdg-open / gio 也不通)"
        self.log_signal.emit("%s 浏览器已启动(%s) — 页面加载中, 我去把窗口搬到控制台那块屏" % (tag, tried[0]))
        # ③ 等新窗口出现 (记下已有 id, 按"新出现的 id + 标题"认窗, 12s 内每 3s 报进度)
        _seen0 = set()
        try:
            _l0 = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True, timeout=4).stdout
            _seen0 = {_ln.split(None, 1)[0] for _ln in _l0.splitlines()}
        except Exception:
            pass
        _wins = []
        for _i in range(40):
            time.sleep(0.3)
            if _i and _i % 10 == 0:
                self.log_signal.emit("%s 还在等浏览器窗口… 已等 %.1fs (地址 %s)" % (tag, _i * 0.3, url))
            try:
                _lines = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True,
                                        timeout=4).stdout.splitlines()
            except Exception:
                continue
            _wins = [_ln.split(None, 1)[0] for _ln in _lines
                     if title_key in _ln and _ln.split(None, 1)[0] not in _seen0]
            if _wins:
                break
        # ④ 搬屏 + 最大化 + 置前 (2 轮), 再读回几何如实报告
        _g2 = None
        if _wins and geo:
            for _w in _wins:
                subprocess.run(["wmctrl", "-i", "-r", _w, "-e", "0,%d,%d,%d,%d" % geo], timeout=5,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(0.4)
            for _w in _wins:
                subprocess.run(["wmctrl", "-i", "-r", _w, "-b", "add,maximized_vert,maximized_horz"],
                               timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                subprocess.run(["wmctrl", "-i", "-a", _w], timeout=5,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                _gg = subprocess.run(["wmctrl", "-lG"], capture_output=True, text=True,
                                     timeout=4).stdout
                for _ln in _gg.splitlines():
                    if _wins[0] in _ln:
                        _p = _ln.split(None, 7)
                        _g2 = "%sx%s @ (%s,%s)" % (_p[4], _p[5], _p[2], _p[3])
                        break
            except Exception:
                pass
        if not _wins:
            _tail = ""
            try:
                with open("/tmp/zmax_page_browser.log", "r", errors="replace") as _f:
                    _tail = " | ".join(_f.read().strip().splitlines()[-2:])[-240:]
            except Exception:
                pass
            return True, ("%s (12s 内没认出窗口%s)" % (tried[0],
                          (" · 浏览器输出: " + _tail) if _tail else ""))
        return True, "%s · %d 个窗已搬屏+最大化到控制台那块屏 · 实测尺寸 %s" % (
            tried[0], len(_wins), _g2 or "未知")

    def open_dataspace_window(self):
        """🌐 独立「全局数据空间」窗口 (老倪 2026-09-29)

        与页面里的那份是**同一套视图**(dds_canoe.BusView), 但是独立顶层窗口:
        跑 L5 状态空间画布/3D 场景时, 把本窗口拖到屏幕另一侧 ⇒ 画布 + topic 实时值同时可见。
        非模态、可缩放; 关掉后再点复用同一个实例(不重建、不重复采集)。
        """
        try:
            w = getattr(self, "_ds_win", None)
            if w is None:
                # 🔴 2026-09-29 老倪「最大化按钮不好用」→ 真根因: 原来是 QDialog(且 parent=主窗口),
                #   mutter 把有 parent 的对话框当**附属窗(transient)** ⇒ 标题栏最大化钮灰着/点不动。
                #   改成 **无 parent 的真顶层 QMainWindow** + 显式 Min/Max/Close 三个钮 ⇒ 最大化/还原/
                #   最小化/双击标题栏全可用; app 级 QSS (app.setStyleSheet) 是应用级的, 深色主题不丢。
                from PyQt5.QtCore import Qt
                from PyQt5.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget
                from dds_canoe import build_view
                w = QMainWindow(None)
                w.setWindowFlags(Qt.Window | Qt.WindowMinimizeButtonHint
                                 | Qt.WindowMaximizeButtonHint | Qt.WindowCloseButtonHint)
                # 🧹 2026-10-17 老倪: 「从画布打开的独立窗口, 删除最上边的 独立窗口 CANoe 范式」
                #   标题只留功能名, 不写实现范式 (标题栏是给人看"这是什么", 不是看"照谁做的")
                w.setWindowTitle("🌐 全局数据空间")
                cw = QWidget()
                lay = QVBoxLayout(cw)
                lay.setContentsMargins(6, 6, 6, 6)
                lay.setSpacing(0)
                self._ds_view = build_view(None, standalone=True)
                lay.addWidget(self._ds_view)
                w.setCentralWidget(cw)
                _app = QApplication.instance()
                if _app is not None:                    # 控制台退出时一起关, 不留孤儿窗
                    _app.aboutToQuit.connect(w.close)
                self._ds_win = w
                self._ds_win_placed = False
                self.log_signal.emit("🌐 数据空间独立窗口已创建 (真顶层窗: 最大化/还原/最小化可用)")
            if not getattr(self, "_ds_win_placed", False):
                # 首次摆位: 摆在控制台那块屏的右下角 (占屏 56%×60%) ⇒ 既看得见画布,
                # 最大化时也一定落在**同一块屏**上 (双屏 3200×2000 + 3840×2160 混合, 不能乱飞)
                try:
                    from PyQt5.QtWidgets import QApplication
                    _scr = None
                    try:
                        _scr = self.window().screen()
                    except Exception:
                        _scr = None
                    if _scr is None:
                        _scr = QApplication.primaryScreen()
                    g = _scr.availableGeometry()
                    _gw, _gh = int(g.width() * 0.56), int(g.height() * 0.60)
                    w.resize(_gw, _gh)
                    w.move(g.x() + g.width() - _gw - 40, g.y() + g.height() - _gh - 40)
                    self._ds_win_placed = True
                    self.log_signal.emit("🌐 数据空间窗口摆位: 屏%s 右下角 %dx%d @ (%d,%d)"
                                         % (g.width(), _gw, _gh, w.x(), w.y()))
                except Exception as _e:                                         # noqa: BLE001
                    w.resize(1500, 1000)
                    self.log_signal.emit("🌐 数据空间窗口摆位失败(用默认尺寸): %s" % str(_e)[:80])
            w.show()
            # 🧭 首次显示后按"实测几何"夹回屏内 —— 本机 Qt 的 move()/resize() 与
            #   screen().geometry() 在 fractional scaling 下不是同一坐标空间 (实测: 按 56% 算出的
            #   2640x1200 会摆到 y+1200=2098 > 屏高 2000, 底部出屏), 所以统一在 show() 之后
            #   用真实 frameGeometry 夹紧, 不靠推算。
            from PyQt5.QtCore import QTimer

            def _clamp_ds_win():
                try:
                    from PyQt5.QtWidgets import QApplication
                    sc = QApplication.primaryScreen().availableGeometry()
                    r = w.frameGeometry()
                    _nx, _ny = r.x(), r.y()
                    if r.right() > sc.right() - 24:
                        _nx = sc.right() - r.width() - 24
                    if r.bottom() > sc.bottom() - 24:
                        _ny = sc.bottom() - r.height() - 24
                    _nx = max(_nx, sc.x() + 8)
                    _ny = max(_ny, sc.y() + 8)
                    if (_nx, _ny) != (r.x(), r.y()):
                        w.move(_nx, _ny)
                        self.log_signal.emit("🌐 数据空间窗口出屏 → 已夹回 (%d,%d)" % (_nx, _ny))
                except Exception:
                    pass

            QTimer.singleShot(350, _clamp_ds_win)
            w.raise_()
            w.activateWindow()
            self._log("🌐 数据空间独立窗口已打开 —— 可拖到屏幕另一侧, 与画布/3D 同屏看")
            return True
        except Exception as e:                                                  # noqa: BLE001
            self.log_signal.emit("🌐 数据空间独立窗口打开失败: %s: %s" % (type(e).__name__, str(e)[:120]))
            return False

    def _open_portal_window(self):
        """🖥 产品服务 · 全服务总索引 (:8788) —— 控制台**内嵌**窗打开。

        外挂浏览器在本机不可靠: 默认浏览器是 snap 版 chromium, 从 studio 的 cgroup 里
        拉起来会被 snapd 拒, xdg-open 又只把页面塞进已有窗口的标签页 ⇒ 用户眼前零变化
        (2026-11-25 老倪「点击产品服务没反应」)。与 8810 切面页同一套做法。
        """
        # 2026-11-27 老倪:「控制台的总索引 产品服务, 应该打开 8888 服务」
        #   原来硬编码 127.0.0.1:8788, Windows 上没有 8788 网关 ⇒ 点了只弹不可达。
        #   改走 portal_urls 候选链: 环境变量 > 本机 8788 > 中枢 :8888 > 登记主机 > 8799。
        # 🔴 2026-12-05: 内嵌 WebEngine 开 8788 在本机必崩 (trap int3 in libQt5WebEngineCore),
        #   AA_ShareOpenGLContexts + --disable-gpu/--no-sandbox 都试过无效 ⇒ 默认走外部浏览器,
        #   要内嵌请显式 ZMAX_PORTAL_EMBED=1。
        url = os.environ.get("ZMAX_PORTAL_URL")
        if not url:
            try:
                import portal_urls as _purls
                url, _tried = _purls.resolve()
                url = url or _purls.fallback()
            except Exception as _e:                                        # noqa: BLE001
                self._log("⚠ portal_urls 不可用(%s) — 退回 127.0.0.1:8788" % _e)
                url = "http://127.0.0.1:8788/"
        if os.environ.get("ZMAX_PORTAL_EMBED") != "1":
            self._log("🖥 产品服务 · 总索引 (外部浏览器): %s" % url)
            try:
                self._open_page_window(url, "Z-MAX 产品服务", "zmax_portal_profile", "portal")
            except Exception as _e:                                        # noqa: BLE001
                self._log("⚠ 产品服务打开失败: %r" % (_e,))
            return url
        try:
            _w = getattr(self, "_portal_win", None)
            if _w is not None and _w.isVisible():
                try:
                    from PyQt5.QtCore import QUrl as _QUrl
                    _w.view.load(_QUrl(url))
                except Exception:                                          # noqa: BLE001
                    pass
                _w.raise_()
                _w.activateWindow()
                self._log("🖥 复用已打开的产品服务窗: %s" % url)
                return url
        except Exception:                                                  # noqa: BLE001
            pass
        try:
            from PyQt5.QtCore import Qt as _Qt
            from PyQt5.QtCore import QUrl as _QUrl
            from PyQt5.QtWebEngineWidgets import QWebEngineView as _QWV
            from PyQt5.QtWidgets import QDialog as _QD
            from PyQt5.QtWidgets import QVBoxLayout as _QVB
            _dlg = _QD(self)
            # 去掉 Qt.Dialog 位: 否则窗口类型=DIALOG, GNOME 不给最大化能力 (按钮灰/无效)
            _dlg.setWindowFlags(_Qt.Window | _Qt.WindowTitleHint | _Qt.WindowSystemMenuHint
                                | _Qt.WindowMinMaxButtonsHint | _Qt.WindowCloseButtonHint)
            _dlg.setWindowTitle("🖥 产品服务 · 全服务总索引")
            _dlg.setWindowModality(_Qt.NonModal)
            _dlg.resize(1420, 900)
            _lay = _QVB(_dlg)
            _lay.setContentsMargins(0, 0, 0, 0)
            _v = _QWV(_dlg)
            _v.load(_QUrl(url))
            _lay.addWidget(_v)
            _dlg.view = _v
            self._portal_win = _dlg
            _dlg.show()
            self._log("✅ 产品服务窗已开 (内嵌 QtWebEngine): %s" % url)
            print("✅ 产品服务窗已开 (内嵌): %s" % url, flush=True)
            return url
        except Exception as _e:                                            # noqa: BLE001
            self._log("⚠ 内嵌开窗失败 (%s) — 改外挂浏览器" % _e)
        try:
            import webbrowser as _wb
            _wb.open(url)
            return url
        except Exception:                                                  # noqa: BLE001
            return None

    def open_station_overview(self):
        """🛰 工位总览 (6 路同屏 · :8793/station) —— 直达入口 (2026-12-05 找回)。

        与 open_station_page 的区别: 那个走「产品服务总索引 8788」, 8793/station 只是索引里一张卡;
        这个直接就开 8793/station, 且走外部浏览器 (内嵌 QtWebEngine 在 Xorg + 本机会 abort)。
        """
        import urllib.request
        url = "http://127.0.0.1:8793/station"
        ok = False
        try:
            with urllib.request.urlopen(url, timeout=2.5) as _r:
                ok = (_r.status == 200)
        except Exception:                                                  # noqa: BLE001
            ok = False
        if not ok:
            self._log("🛰 工位总览: %s 不可达 —— 视频流服务没在跑 (tools/cam_live_stream.py)" % url)
            return
        self._log("🛰 工位总览: %s (外部浏览器打开)" % url)
        try:
            self._open_page_window(url, "Z-MAX 工位总览", "zmax_station_profile", "station")
        except Exception as _e:                                            # noqa: BLE001
            self._log("❌ 工位总览打开失败: %r" % (_e,))

    def open_station_page(self):
        # 🔴 2026-11-08 老倪「我要一个完整功能的 windows 版本」: Windows 上没有 bash/snap/产线常驻服务,
        #   这条分支用冻结包自带的 Python 把本机服务拉起来(没起才起), 再用默认浏览器打开。
        if os.name == "nt":
            try:
                import local_services as _ls
                # 产品大屏 = 8793/station (与主脑那台机器同一套 6 路同屏 + 手动控制区)。
                # 老倪 2026-11-08: 「不是 8799 服务, 应该是跟静静一样的 http://<主脑>:8793/station」
                _url = _ls.station_url()
                self._log("🖥 产品服务 · 总索引: %s" % _url)
                import webbrowser as _wb
                _wb.open(_url)
            except Exception as _e:                                          # noqa: BLE001
                self._log("❌ 产品服务打开失败: %r" % (_e,))
            return
        """🛰 工位总览 (6 路同屏 + 右侧控制区) — 老倪 2026-09-27「那个网页怎么搞丢了?」

        页面地址: http://<本机LAN>:8793/station (由 tools/cam_live_stream.py 服务)
        6 路源: arm(臂上 D405, 来自 Orin) / local(笔记本内置) / local2(MAXHUB 电视摄像头)
                / depth(realsense 深度双目) / aoi_gold(OPT 金手指 10082) / aoi_surface(OPT 表面 10083)
        """
        self._log("🛰 工位总览: 收到点击 → 正在打开 6 路同屏网页 (视频流没在跑会先拉起, 最多 12s)")
        # 🔴 2026-09-27: 本模块没有模块级 subprocess/urllib/socket(实测 hasattr=False) ⇒ 显式导入
        import subprocess, socket, urllib.request

        def _stats_ok(timeout=2.5):
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/stats" % self.OV_LIVE_PORT,
                                            timeout=timeout) as r:
                    return r.status == 200
            except Exception:
                return False

        def _lan_ip():
            try:
                _s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                _s.connect(("8.8.8.8", 80))
                _ip = _s.getsockname()[0]
                _s.close()
                return _ip
            except Exception:
                return "127.0.0.1"

        def _work():
            # 🖥 2026-11-27 起候选链统一走 portal_urls(本机 8788 → 中枢 :8888 → 登记主机 → 8799),
            #    总索引不通才走下面的回退。
            try:
                import portal_urls as _purls
                _portal_cands = _purls.candidates()
            except Exception:                                              # noqa: BLE001
                _portal_cands = ["http://127.0.0.1:8788/"]
            for _pu in _portal_cands:
                try:
                    with urllib.request.urlopen(_pu, timeout=3) as _r:
                        if _r.status == 200:
                            self.log_signal.emit("🖥 产品服务 · 总索引: %s (控制台内嵌窗)" % _pu)
                            self._open_portal_window()
                            return
                except Exception as _e:                                          # noqa: BLE001
                    self.log_signal.emit("⚠️ 总索引 %s 不可达 (%s)" % (_pu, _e))
            # 1) 视频流在不在 —— 总览页和叠加页由**同一个进程**服务(cam_live_stream.py)
            if not _stats_ok():
                self.log_signal.emit("🛰 工位总览: 视频流未运行 → 自动启动 (6 路源 + 总览页) …")
                orin_host = os.environ.get("ZMAX_ORIN_HOST", "tashan@192.168.23.66").split("@")[-1]
                _ld, _l2 = _resolve_cam_devs()      # 2026-09-28: 按卡名+能力解析, 不再预先固定 2/0(串线+IR近黑)
                _local_args = _local_src_args(self, _ld, _l2)   # 2026-10-17: kind=off ⇒ 不打开本机摄像头
                self.log_signal.emit("🛰 相机映射: 笔记本彩色 /dev/video%d · MAXHUB 顶视 %s"
                                     % (_ld, ("/dev/video%d" % _l2) if _l2 >= 0 else "(未找到)"))
                cmd = [sys.executable, os.path.join(self._repo_root(), "tools", "cam_live_stream.py"),
                       "--port", str(self.OV_LIVE_PORT), "--quality", "72", "--fps", "30",
                       "--arm-http", "http://%s:8792/frame.jpg" % orin_host, "--arm-fps", "30",
                       *_local_args,
                       "--depth-fps", "4", "--aoi-fps", "0.25", "--ctl-motion",
                       # 总览页自己的端口 —— 漏了它 /station 就 404(总览页"消失"的真根因之一)
                       "--station-port", "8793",
                       *_cam_central_args(),        # 🎥 中央相机 (Intel USB) —— 漏了这格就空白
                       "--overlay", "--overlay-src", "all", "--overlay-fps", "10"]
                try:
                    _how = _spawn_cam_stream(cmd, self._repo_root())
                    for _ in range(12):
                        if _stats_ok():
                            break
                        time.sleep(1.0)
                except Exception as e:                                          # noqa: BLE001
                    self.log_signal.emit("❌ 工位总览: 启动视频流失败 — %s" % e)
                    return
            # 2) 页面地址: 现取 LAN IP(工位机 DHCP 会变) + 真 GET 验一次, 再用 127.0.0.1 保障
            _ip = _lan_ip()
            url = None
            for _u in ("http://%s:8793/station" % _ip, "http://127.0.0.1:8793/station"):
                try:
                    with urllib.request.urlopen(_u, timeout=4) as r:
                        if r.status == 200:
                            url = _u
                            break
                except Exception as e:                                          # noqa: BLE001
                    self.log_signal.emit("⚠️ 工位总览地址不可达 (%s → %s)" % (_u, e))
            if not url:
                self.log_signal.emit("❌ 工位总览: 页面拿不到 (8793/station 不可达) · "
                                     "看 /tmp/zmax_scene_overlay.log")
                return
            # 3) 开浏览器新窗(独立 profile ⇒ 和叠加页各占一个窗, 可同时开着) + 搬回控制台那块屏
            _ok, _how = self._open_page_window(url, "工位总览", "zmax_station_profile", "🛰 工位总览:")
            if _ok:
                self.log_signal.emit("🛰 工位总览页已打开（浏览器）: %s" % _how)
            else:
                self.log_signal.emit("❌ 工位总览页没能打开: %s" % _how)
            self.log_signal.emit("   地址（可复制）: %s" % url)
            self.log_signal.emit("   6 路: 臂上(Orin) / 笔记本内置 / MAXHUB / realsense 深度 / "
                                 "金手指(10082) / 表面(10083) · 右侧控制区默认未授权(授权 300s 自动失效)")

        import threading as _th
        _th.Thread(target=_work, daemon=True).start()

    def open_scene_overlay(self):
        """🧩 场景叠加 (老倪 2026-09-27): 真实视频流 + 仿真场景检测框

        页面: http://<本机LAN>:8791/overlay
          · 左 原始真实画面 / 右 叠加后 (仿真投影 / L5大模型 / 真机检测, 颜色区分)
          · 四个来源按钮: 🎯仿真场景投影 · 🧠L5大模型理解 · 📋场景契约框 · 🔍真机检测
        视频流不在跑 ⇒ 自动带 --overlay 启动 (含手臂相机 Orin HTTP 高速源)。
        链路: 物体3D(base) → 手眼 X=T_cam2tcp → 实时 /robot/tcp_pose 真值 → K → 像素。
        """
        import os
        import socket
        import subprocess
        import sys
        import threading
        import urllib.request

        # 🔴 2026-09-27 老倪(两次纠回 + 一句明说): 「不要在画布上放小窗口, 直接打开浏览器」——
        #   本按钮**不再**往画布节点上贴实时画面(那 572x344 的小方块就是老倪说的"小窗口");
        #   以前点出来的残留实时帧在这里撤掉(这里是主线程, 安全)。
        try:
            if self.canvas_live_overlay_active():
                self.stop_canvas_live_overlay(quiet=True)
                self._log("🧩 场景叠加: 已撤掉画布上的实时画面 —— 只开浏览器大图页")
        except Exception:                                              # noqa: BLE001
            pass

        # 🔴 2026-09-27 老倪: 「点击后很久没反应」⇒ 点下去先给回执, 别等后台跑完才出声
        self._log("🧩 场景叠加: 收到点击 → 正在打开浏览器叠加页 (画布不再放小窗口; "
                  "视频流没在跑会先拉起, 最多 12s)")

        def _stats_ok(timeout=2.5):
            """8791 真活着吗 —— 只看 HTTP 状态, 不猜"""
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/stats" % self.OV_LIVE_PORT,
                                            timeout=timeout) as r:
                    return r.status == 200
            except Exception:
                return False

        def _lan_ip():
            """开页前**现取** LAN IP —— 工位机 WiFi 走 DHCP, 重租一分钟内就换地址
            (实测 10.163.148.36 → 10.163.146.78), 缓存/先打印出来的 URL 会当场作废"""
            try:
                _s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                _s.connect(("8.8.8.8", 80))
                _ip = _s.getsockname()[0]
                _s.close()
                return _ip
            except Exception:
                return "127.0.0.1"

        def _http_status(u, timeout=3.5):
            """不是"打印了就等于能开" —— 真 GET 一次拿状态码"""
            try:
                with urllib.request.urlopen(u, timeout=timeout) as r:
                    return r.status
            except Exception as e:
                return "%s" % e

        def _open_browser(u):
            """显式开浏览器**新窗口并最大化** (老倪 2026-09-27: 「应该显示一个浏览器网页…图像要大一些」)

            🐛 原实现只 xdg-open: 它会把地址塞进**已经开着的小窗口**里(甚至另一台显示器),
               用户看到的就是"一个小窗口, 什么都看不到"。xdg-open 也无法指定窗口尺寸。
               ⇒ 改成: 认到具体浏览器就用 `--new-window --start-maximized`, 再用 wmctrl
                 把标题含"场景叠加"的窗口激活+最大化 (浏览器起在哪都能拉回正视野)。
            返回 (bool 成功, str 说明)。
            """
            import shutil, subprocess   # 🔴 本模块无模块级 subprocess(实测 hasattr=False) ⇒ 显式导入
            # 🔴 2026-09-27 老倪: 「点了很久没反应」—— 两个提速点:
            #   ① 已经有"场景叠加"窗口 ⇒ **直接搬屏+最大化+激活就返回**(不关不重开, 秒回);
            #   ② 真要新开时: 浏览器进程一启动就先报一声"在加载", 认窗预算 25s→12s, 每 0.3s 探一次,
            #      途中每 3s 报一次进度(不再长时间静默)。
            _geo0 = None
            try:
                _g0 = subprocess.run(["wmctrl", "-lG"], capture_output=True, text=True,
                                     timeout=4).stdout
                for _ln in _g0.splitlines():
                    if "XSpace ZMAX" in _ln:
                        _p = _ln.split(None, 7)
                        _geo0 = (int(_p[2]), int(_p[3]), int(_p[4]), int(_p[5]))
                        break
            except Exception:
                _geo0 = None
            try:
                _o0 = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True,
                                     timeout=4).stdout
                _exist = [_ln.split(None, 1)[0] for _ln in _o0.splitlines() if "场景叠加" in _ln]
            except Exception:
                _exist = []
            if _exist:
                for _w in _exist:
                    if _geo0:
                        subprocess.run(["wmctrl", "-i", "-r", _w, "-e", "0,%d,%d,%d,%d" % _geo0],
                                       timeout=5, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
                    subprocess.run(["wmctrl", "-i", "-r", _w, "-b", "add,maximized_vert,maximized_horz"],
                                   timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    subprocess.run(["wmctrl", "-i", "-a", _w], timeout=5,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True, "复用已在的叠加页窗口并置前 (%d 个) — 没重开, 所以是秒回" % len(_exist)
            tried = []
            # 🔴 2026-09-27 定因(老倪贴的控制台日志 + 浏览器自己的报错):
            #   点按钮 → "浏览器已启动" 后 12s 内**没有任何新窗口**。原因两层:
            #   ① 请求被**已经在跑的 chromium 实例吞掉**(页面成了已有窗口里的后台标签, 看不见也搬不了屏);
            #   ② 想用独立 profile 绕开时, 本机 chromium 是 **snap(受限)**, 写不了 ~/.cache 里的
            #      profile —— 它自己报 "Failed to create .../SingletonLock" + "Failed to create a
            #      ProcessSingleton for your profile directory"，于是进程起来又静默退出。
            #   ⇒ profile 必须放在 **snap 允许写**的目录: ~/snap/chromium/common/<名字>。
            #   实测: 独立 profile 起 → 新窗口 12s 内必现(可能在另一块屏, 由下面搬屏那步拉回控制台那块屏)。
            _snapcommon = os.path.join(os.path.expanduser("~"), "snap", "chromium", "common")
            _prof = (os.path.join(_snapcommon, "zmax_overlay_profile")
                     if os.path.isdir(_snapcommon) else
                     os.path.join(os.path.expanduser("~"), ".cache", "zmax_overlay_browser"))
            try:
                os.makedirs(_prof, exist_ok=True)
            except Exception:
                pass
            _common = ["--user-data-dir=" + _prof, "--no-first-run", "--no-default-browser-check"]
            for exe, flags in (("chromium", ["--new-window", "--start-maximized"] + _common),
                               ("chromium-browser", ["--new-window", "--start-maximized"] + _common),
                               ("google-chrome", ["--new-window", "--start-maximized"] + _common),
                               ("firefox", ["--new-window"])):
                p = shutil.which(exe)
                if not p:
                    continue
                # 🔴 2026-09-27 真根因(实测复现, 浏览器自己的报错为证):
                #   snap 版 chromium 要**能连会话 D-Bus** 才能让 snapd 建好它的 cgroup;
                #   控制台若带着 `DBUS_SESSION_BUS_ADDRESS=disabled:` 起(从终端/服务启动常见),
                #   chromium 会报 "<...scope> is not a snap cgroup for tag snap.chromium.chromium"
                #   然后**静默退出(exit 1, 零窗口)** —— 老倪:"点了什么都没打开"。
                #   同机对照: DBUS=disabled → 退出码 1/0 窗; DBUS=unix:path=/run/user/1000/bus → 正常。
                #   ⇒ 拉起前用 _zmax_sane_env() 把 env 修好再 Popen。
                _cmd = [p] + flags + [u]
                _env = _zmax_sane_env()
                try:
                    # 浏览器自己的输出留证: 起不来时日志里直接能看到原因(原来丢 DEVNULL, 出了事两眼一抹黑)
                    _bf = open("/tmp/zmax_overlay_browser.log", "ab")
                    try:
                        with open("/tmp/zmax_browser_cmd.log", "a") as _cf:
                            _cf.write("=== %s\nCMD: %r\nCWD: %s\nCGROUP: %s\nDBUS(修前)=%s → (修后)=%s\n"
                                      % (time.strftime("%H:%M:%S"), _cmd, os.getcwd(),
                                         open("/proc/self/cgroup").read().strip(),
                                         os.environ.get("DBUS_SESSION_BUS_ADDRESS"),
                                         _env.get("DBUS_SESSION_BUS_ADDRESS")))
                    except Exception:
                        pass
                    subprocess.Popen(_cmd, stdout=_bf,
                                     stderr=subprocess.STDOUT, start_new_session=True, env=_env)
                    tried.append(exe + "(新窗最大化)")
                    break
                except Exception:
                    continue
            if not tried:
                for _cmd in (["xdg-open", u], ["gio", "open", u]):
                    try:
                        r = subprocess.run(_cmd, timeout=20, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL)
                        if r.returncode == 0:
                            tried.append(_cmd[0])
                            break
                    except Exception:
                        continue
            if not tried:
                # 🔴 2026-09-27: 这里**删掉了**原来的 QDesktopServices.openUrl 保障 ——
                #   它是在 _work 的工作线程里调 Qt GUI API ⇒ 实测把整个控制台打成
                #   "QThread: Destroyed while thread is still running / Fatal Python error: Aborted"。
                #   保障只留 xdg-open / gio (纯进程调用, 不碰 Qt)。
                return False, "没找到可用的浏览器 (只找到 xdg-open/gio 也不通)"
            # 🔴 「点了很久没反应」：浏览器进程已经起来了, 立刻报一声(不再等认窗才出声)
            self.log_signal.emit("🧩 场景叠加: 浏览器已启动(%s) — 页面加载中, 我去把窗口搬到控制台那块屏"
                                 " (最多等 12s)" % tried[0])
            # 🔴 2026-09-27 定因(这条是"点了按钮还是一个小窗口"的真根因):
            #   老写法只在 **8 秒** 内找"标题含场景叠加"的窗口 —— 实测本机 chromium 把新窗开在
            #   **外接屏**(x≈3884), 而窗口标题要等页面加载完才更新; 8s 到点就 return "窗口没认出来,
            #   未最大化" ⇒ 窗口既没搬屏也没最大化, 用户在那块屏上看到的就是一个不认识的小窗,
            #   而控制台这块屏上只多了画布上 572x344 的节点 ⇒ 老倪说的"打开的还是小窗口"。
            #   现在: ①启动前记下已有窗口 id ②按"新出现的 id"认窗(不依赖标题) ③等足 25s
            #   ④搬屏+最大化+激活各做 2 轮 ⑤读回几何, 报告到底落在哪块屏
            _seen = set()
            try:
                _o0 = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True,
                                     timeout=4).stdout
                _seen = {_ln.split(None, 1)[0] for _ln in _o0.splitlines()}
            except Exception:
                pass
            _geo = None
            try:
                _gout = subprocess.run(["wmctrl", "-lG"], capture_output=True, text=True,
                                       timeout=4).stdout
                for _ln in _gout.splitlines():
                    if "XSpace ZMAX" in _ln:
                        _p = _ln.split(None, 7)
                        _geo = (int(_p[2]), int(_p[3]), int(_p[4]), int(_p[5]))
                        break
            except Exception:
                _geo = None
            _wins = []
            for _i in range(40):                      # 12s (每 0.3s 探一次; 之前 25s/0.5s 太慢)
                time.sleep(0.3)
                if _i and _i % 10 == 0:               # 每 3s 报一次进度 → 不再长时间静默
                    self.log_signal.emit("🧩 场景叠加: 还在等浏览器窗口… 已等 %.1fs (地址 %s)"
                                         % (_i * 0.3, u))
                try:
                    _out = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True,
                                          timeout=4).stdout
                except Exception:
                    _out = ""
                _lines = _out.splitlines()
                _new = [_ln.split(None, 1)[0] for _ln in _lines
                        if _ln.split(None, 1)[0] not in _seen
                        and ("场景叠加" in _ln or "Chromium" in _ln or "Firefox" in _ln)]
                if _new:
                    _wins = sorted(set(_new))
                    break
                _t = [_ln.split(None, 1)[0] for _ln in _lines if "场景叠加" in _ln]
                if _t:
                    _wins = sorted(set(_t))
                    break
            if not _wins:
                return True, "%s (窗口 25s 内没认出来, 未搬屏/最大化)" % tried[0]
            # 🐛 实测: ①`--start-maximized` 在本机 GNOME 下不生效 ⇒ 必须 wmctrl 补一刀;
            #   ②新窗会落在另一块显示器 (x≈3884) ⇒ 先按 studio 的坐标搬屏。
            _g2 = ""
            for _round in range(2):
                for _w in _wins:
                    _cmds = []
                    if _geo:
                        _cmds.append(["wmctrl", "-i", "-r", _w, "-e", "0,%d,%d,%d,%d" % _geo])
                    _cmds += [["wmctrl", "-i", "-r", _w, "-b", "add,maximized_vert,maximized_horz"],
                              ["wmctrl", "-i", "-a", _w]]
                    for _cmd in _cmds:
                        try:
                            subprocess.run(_cmd, timeout=5, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL)
                        except Exception:
                            pass
                time.sleep(0.7)
                # 🔎 读回几何: 不能"发了命令就宣布成功"
                try:
                    _o2 = subprocess.run(["wmctrl", "-lG"], capture_output=True, text=True,
                                         timeout=4).stdout
                except Exception:
                    _o2 = ""
                for _ln in _o2.splitlines():
                    if _wins and _ln.split(None, 1)[0] in _wins:
                        _q = _ln.split(None, 7)
                        _g2 = "%sx%s @ (%s,%s)" % (_q[4], _q[5], _q[2], _q[3])
                        break
            _onscreen = False
            try:
                if _g2 and _geo:
                    _x = int(_g2.split("@ (")[1].split(",")[0])
                    _onscreen = abs(_x - _geo[0]) < 200
            except Exception:
                _onscreen = False
            if not _onscreen:
                return True, ("%s · ⚠️ 开了 %d 个窗但仍不在控制台那块屏 (实测 %s) —— "
                              "如果看不到页面, 点控制台日志里那条地址手动看"
                              % (tried[0], len(_wins), _g2 or "未知"))
            return True, "%s · %d 个窗已搬屏+最大化到控制台那块屏 · 实测尺寸 %s" % (
                tried[0], len(_wins), _g2)

        def _work():
            # 1) 视频流在不在 (不在 ⇒ 第 3 步带叠加起)
            port = self.OV_LIVE_PORT
            up = _stats_ok()
            # 3) 不在跑 ⇒ 带叠加启动 (手臂源沿用 Orin HTTP, 见 ZMAX_ORIN_HOST)
            if not up:
                self.log_signal.emit("🧩 场景叠加: 视频流未运行 → 自动启动 (含叠加) …")
                orin_host = os.environ.get("ZMAX_ORIN_HOST", "tashan@192.168.23.66").split("@")[-1]
                _ld, _l2 = _resolve_cam_devs()      # 2026-09-28: 按卡名+能力解析, 不再预先固定 2/0(串线+IR近黑)
                _local_args = _local_src_args(self, _ld, _l2)   # 2026-10-17: kind=off ⇒ 不打开本机摄像头
                self.log_signal.emit("🧩 相机映射: 笔记本彩色 /dev/video%d · MAXHUB 顶视 %s"
                                     % (_ld, ("/dev/video%d" % _l2) if _l2 >= 0 else "(未找到)"))
                cmd = [sys.executable, os.path.join(self._repo_root(), "tools", "cam_live_stream.py"),
                       "--port", str(port), "--quality", "72", "--fps", "30",
                       "--arm-http", "http://%s:8792/frame.jpg" % orin_host, "--arm-fps", "30",
                       # 🎥 2026-09-27 三相机: ①臂上(Orin) ②笔记本内置(彩色 MJPG 那一路) ③MAXHUB 电视顶摄
                       #   ⚠️ 设备号来自 _resolve_cam_devs() 实测解析 —— 预先固定 2/0 会选中 IR(近黑)并让两格串线
                       *_local_args,
                       # 🛰 2026-09-27 工位总览 6 窗: 深度源 + 工控机金手指/表面检测 + 手动控制区
                       "--depth-fps", "4", "--aoi-fps", "0.25", "--ctl-motion",
                       # 🔴 2026-09-27 老倪: 「6 个窗口那个网页怎么搞丢了?」——
                       #   根因之一: 这里自动拉起视频流时**没带 --station-port**, 于是新起的流只服务
                       #   /overlay, `8793/station`(6 路同屏 + 控制区)直接 404 ⇒ 总览页就"没了"。
                       #   补上 8793, 只要这个按钮把流拉起来, 总览页就同时在。
                       "--station-port", "8793",
                       *_cam_central_args(),        # 🎥 中央相机 (Intel USB) —— 漏了这格就空白
                       "--overlay", "--overlay-src", "all", "--overlay-fps", "10"]
                try:
                    _how = _spawn_cam_stream(cmd, self._repo_root())
                    for _ in range(12):        # 🐛 2026-09-27: 原死等 7s 就开页 (流可能还没就绪) → 轮询到真就绪
                        if _stats_ok():
                            break
                        time.sleep(1.0)
                except Exception as e:
                    self.log_signal.emit("❌ 场景叠加: 启动视频流失败 — %s" % e)
                    return
                up = _stats_ok(timeout=4)
            # 4) 🔴 2026-09-27 老倪明说: 「不要在画布上放小窗口, 直接打开浏览器」
            #    ⇒ 这里**删掉了** start_canvas_live_overlay(那才是画布上那个小方块的来源)。
            #    本按钮的唯一可见结果 = 下面的浏览器大图页; 画布保持原样。
            if not up:
                self.log_signal.emit("⚠️ 视频流未就绪 ⇒ 页面拿不到帧 · 看 /tmp/zmax_scene_overlay.log")
            # 5) 再开页面: 现取 LAN IP + 实测可达 + 显式开浏览器并检查返回值
            url = "http://127.0.0.1:%d/overlay" % self.OV_LIVE_PORT
            for _mode in ("lan", "loop"):
                _ip = _lan_ip() if _mode == "lan" else "127.0.0.1"
                _u = "http://%s:%d/overlay" % (_ip, self.OV_LIVE_PORT)
                _st = _http_status(_u)
                if _st == 200:
                    url = _u
                    break
                self.log_signal.emit("⚠️ 场景叠加页地址不可达 (%s → %s)" % (_u, _st))
            _ok, _how = _open_browser(url)
            if _ok:
                self.log_signal.emit("🧩 场景叠加页已打开（浏览器）: %s" % _how)
                self.log_signal.emit("   地址（可复制）: %s" % url)
                self.log_signal.emit("   页内: 🧩叠加图 / 📷原始图 / ▣并排 / ⛶全屏 · **只有臂上相机 D405 这一路**"
                                     "(唯一有手眼标定) · 仿真元素是 **3D 线框**(8 角点/12 棱, 近粗远细) · "
                                     "**点框可选中→🗑 删除错的框→🗑 后用提示词让 L5 大模型重标** · "
                                     "点画面=全屏 · 底部真值带含帧龄/拍照时间/速率 · "
                                     "其它通道看「🛰 工位总览」")
            else:
                self.log_signal.emit("⚠️ 浏览器没起来 (%s) — 地址自取: %s" % (_how, url))

        threading.Thread(target=_work, daemon=True, name="scene-overlay-open").start()

    # ════════════════════════════════════════════════════════════════
    # 🧩 2026-09-27 老倪: 「场景叠加」的结果必须落在**画布**上 (原实现只 Popen 起流 + 开外链
    #   ⇒ 结构上画布不可能有反应)。做法: 后台线程按 fps 拉 8791 的**单帧快照**
    #   (/snapshot/overlay_arm.jpg, 实测 200 / ~55KB / 0.8ms) → 主线程 QTimer 转 QPixmap
    #   → 节点 video_pixmap/video_overlay → update() 重绘。不嵌 MJPEG: 对推流零影响。
    #   画面自带真值带 (源/帧龄/拉帧率/框数/真值链/规格龄) —— 用户会把画面当结果。
    # ════════════════════════════════════════════════════════════════
    def _ov_live_target_item(self):
        """画布上的「🎥 真实场景叠加」节点 (先按 id, 再按名字关键字; 没有 → None)
        ⚠️ 实测: load_flow_file 会给每个节点**重新 gen_id()** ⇒ 文件里的 id (n_realscene)
           在 _items 里查不到, 真正生效的是**名字关键字**这条 (别只留 id 那条)"""
        it = self._items.get("n_realscene")
        if it is not None:
            return it
        for _i in self._items.values():
            _n = _i.node.get("name", "")
            if "真实场景叠加" in _n or "双眼叠加" in _n:
                return _i
        return None

    def _ov_live_enlarge(self, item, nw=380, nh=246):
        """把节点放大到能看清画面 (只有**零重叠**才放; 只改内存, 用户保存画布才落 flow)"""
        try:
            if item.w >= nw - 20 and item.h >= nh - 20:
                return "尺寸已够 (%dx%d)" % (item.w, item.h)
            box = {"x": item.node["x"], "y": item.node["y"], "w": nw, "h": nh}
            for _i in self._items.values():
                n = _i.node
                if n.get("type") in ("bg", "row_bg") or n["id"] == item.node["id"]:
                    continue
                if not (box["x"] + box["w"] + 8 <= n["x"] or n["x"] + n.get("w", DW) + 8 <= box["x"] or
                        box["y"] + box["h"] + 8 <= n["y"] or n["y"] + n.get("h", DH) + 8 <= box["y"]):
                    return "有邻居 → 保持 %dx%d" % (item.w, item.h)
            item.w, item.h = nw, nh
            item.node["w"], item.node["h"] = nw, nh
            item.update()
            return "放大到 %dx%d (零重叠)" % (nw, nh)
        except Exception as e:                                                    # noqa: BLE001
            return "放大跳过 (%s)" % e

    def canvas_live_overlay_active(self):
        return bool(self._ov_live.get("on"))

    def toggle_canvas_live_overlay(self, src=None, fps=None):
        """双击节点 / 再点按钮: 开 ⇄ 关"""
        if self.canvas_live_overlay_active():
            self.stop_canvas_live_overlay()
            return True
        return self.start_canvas_live_overlay(src=src, fps=fps)

    def _ov_live_start_slot(self, _flag=True):
        """主线程槽: 后台线程请求开画布实时帧 (见 _ov_live_start_sig 的线程护栏)"""
        p = self._ov_live_pending or {}
        self._ov_live_pending = None
        self.start_canvas_live_overlay(srcs=p.get("srcs") or ["arm", "local", "local2"],
                                       fps=p.get("fps") or 4.0)

    def start_canvas_live_overlay(self, src=None, fps=None, srcs=None):
        """把 8791 的叠加流拉进画布节点 ⇒ 画布上直接出画面

        🎥 2026-09-27 老倪(三相机): 默认**三路并排**显示 ——
          ① arm   机器人臂上 D405 (走 Orin 网络, 只有它有手眼真几何投影)
          ② local  笔记本内置相机 (USB)
          ③ local2 MAXHUB 电视顶摄 (USB 或 rtsp:// 网络流)
        只有真取到帧的相机会被画进画布里 (取不到就在带里标"未接", 不假装有画面)。

        ⚠️ 线程护栏 (2026-09-27 实测踩到): 「🧩 场景叠加」按钮的 handler 在**后台线程**里
           调用本方法, 而 QTimer(self) 必须在主线程建 —— 后台线程里建会报
           "QObject: Cannot create children for a parent that is in a different thread" +
           "Timers can only be used with threads started with QThread" ⇒ timer 不生效,
           画面永远不出来 (正是"点了没反应"的形态)。修法: 非主线程一律发信号排队回主线程。
        """
        import threading
        import urllib.request

        want = list(srcs or ([src] if src else ["arm", "local", "local2"]))
        if QThread.currentThread() is not self.thread():
            self._ov_live_pending = {"srcs": want, "fps": float(fps or 4.0)}
            self._ov_live_start_sig.emit(True)
            return True
        fps = float(fps or 4.0)
        item = self._ov_live_target_item()
        if item is None:
            # 🔴 老倪铁律: 工具按钮点了必出结果。画布空(重启控制台后常见)时**自动把工作流读进来**,
            #   而不是只弹一句"没节点"。只在画布**一个真节点都没有**时才这么做 ——
            #   画布上有东西(可能正编辑)时绝不擅自替换, 只如实提示。
            real = [i for i in self._items.values()
                    if (i.node.get("type") or "") not in ("bg", "row_bg")]
            flow = os.path.join(self._repo_root(), "flows", "state_space_obs.json")
            if not real and os.path.exists(flow):
                self._log("🧩 场景叠加: 画布是空的 → 先加载 %s" % os.path.basename(flow))
                try:
                    self.load_flow_file(flow, confirm=False)
                    item = self._ov_live_target_item()
                except Exception as e:                                            # noqa: BLE001
                    self._log("❌ 场景叠加: 加载工作流失败 — %s" % str(e)[:160])
            if item is None:
                self._log("⚠️ 场景叠加: 画布上没有「🎥 真实场景叠加 · 双眼」节点 ⇒ 无处出画面 "
                          "(节点库拖入, 或跑 tools/canvas_add_realscene_node.py)")
                return False
        base = "http://127.0.0.1:%d" % self.OV_LIVE_PORT
        # 先探一遍: 哪几路真有帧 (取不到的不画, 但要如实报出来)
        online, offline = [], []
        for nm in want:
            try:
                with urllib.request.urlopen("%s/snapshot/overlay_%s.jpg" % (base, nm),
                                            timeout=4) as r:
                    b = r.read()
                (online if b[:2] == b"\xff\xd8" else offline).append(nm)
            except Exception:
                offline.append(nm)
        if not online:
            self._log("⚠️ 场景叠加: 三路都没有帧 (%s) ⇒ 先起「📡 视频流」(含 --overlay-src all)" % base)
            return False
        if offline:
            self._log("⚠️ 场景叠加: %s 这一(几)路拿不到叠加帧 → 画布上标'未接', 不画假画面"
                      % "/".join(offline))
        if self._ov_live.get("on"):
            self.stop_canvas_live_overlay(quiet=True)

        d = {"on": True, "node_id": item.node["id"], "srcs": online, "offline": offline,
             "snap": {nm: "%s/snapshot/overlay_%s.jpg" % (base, nm) for nm in online},
             "bytes": {nm: None for nm in online}, "seq": {nm: 0 for nm in online},
             "applied": {nm: 0 for nm in online}, "meta": {}, "frames": 0,
             "fetch_err": 0, "last_ok": time.time(), "warned": False}
        self._ov_live = d
        stop = threading.Event()
        self._ov_live_stop = stop

        def _worker():
            per = max(0.15, 1.0 / max(0.5, fps))
            n = 0
            while not stop.is_set():
                t0 = time.time()
                n += 1
                for nm in list(d["srcs"]):
                    try:
                        with urllib.request.urlopen(d["snap"][nm], timeout=3) as r:
                            b = r.read()
                        if b[:2] == b"\xff\xd8":
                            d["bytes"][nm] = b
                            d["seq"][nm] += 1
                            d["last_ok"] = time.time()
                        else:
                            d["fetch_err"] += 1
                    except Exception:
                        d["fetch_err"] += 1
                if n % max(1, int(round(fps))) == 0:      # ~1Hz: 帧龄/fps/框统计/真值链
                    try:
                        with urllib.request.urlopen(base + "/stats", timeout=2.5) as r:
                            st = json.loads(r.read().decode("utf-8", "ignore"))
                        for nm in list(d["srcs"]):
                            s = st.get("ov_" + nm) or {}
                            m = d["meta"].setdefault(nm, {})
                            m["age"], m["fps"] = s.get("age_s"), s.get("fps")
                            m["label"] = s.get("label") or nm
                    except Exception:
                        pass
                    try:
                        with urllib.request.urlopen(base + "/scene.json", timeout=2.5) as r:
                            sc = json.loads(r.read().decode("utf-8", "ignore"))
                        for nm in list(d["srcs"]):
                            cam = ((sc.get("_overlay_info") or {}).get(nm) or {})
                            m = d["meta"].setdefault(nm, {})
                            m["boxes"] = cam.get("origins")
                            m["tcp_ok"] = cam.get("tcp_ok")
                            m["spec_age"] = cam.get("spec_age_s")
                    except Exception:
                        pass
                dt = time.time() - t0
                if dt < per:
                    time.sleep(per - dt)

        self._ov_live_thread = threading.Thread(target=_worker, daemon=True,
                                               name="canvas-live-overlay")
        self._ov_live_thread.start()
        self._ov_live_timer = QTimer(self)
        self._ov_live_timer.setInterval(250)          # 4Hz 应用 (拉帧 4Hz, 画面不抖)
        self._ov_live_timer.timeout.connect(self._ov_live_apply)
        self._ov_live_timer.start()
        # 🐛 2026-09-27: 逐级尝试 —— 直接要 900x560 遇到邻居会被整体否决(退回 280x110, 反而更小);
        #   按 大→中→原尺寸 依次试, 能放多大就多大(实测 harness 里 900x560 有邻居 → 落到 580x350)。
        grew = ""
        _cands = ((900, 560), (700, 430), (580, 350), (420, 270)) if len(online) >= 2 \
            else ((560, 360), (420, 270))
        for _nw, _nh in _cands:
            grew = self._ov_live_enlarge(item, _nw, _nh)
            if "放大到" in grew or "尺寸已够" in grew:
                break
        self._log("🧩 场景叠加 → 画布: 节点「%s」实时出画面 %d 路 [%s] · 拉帧 %.0fHz · %s"
                  % (item.node.get("name", "?"), len(online), "+".join(online), fps, grew))
        return True

    def stop_canvas_live_overlay(self, quiet=False):
        d = dict(self._ov_live or {})
        if not d.get("on"):
            return False
        self._ov_live["on"] = False
        try:
            if self._ov_live_stop is not None:
                self._ov_live_stop.set()
        except Exception:                                                         # noqa: BLE001
            pass
        try:
            if self._ov_live_timer is not None:
                self._ov_live_timer.stop()
                self._ov_live_timer = None
        except Exception:                                                         # noqa: BLE001
            pass
        it = self._items.get(d.get("node_id"))
        if it is not None:
            it.video_pixmap = None
            it.video_overlay = ""
            it.update()
        if not quiet:
            self._log("🧩 场景叠加: 画布实时帧已停 (共应用 %d 帧)" % d.get("frames", 0))
        return True

    def _ov_live_mosaic(self, d, srcs, tile=(452, 254), band=22):
        """🎥 多路叠加快照 → 一张拼图 (2 列; 顶部真值带 + 每格相机名/框数/真值链/规格龄)"""
        cols = 1 if len(srcs) <= 1 else 2
        rows = 1 if len(srcs) <= cols else 2
        W, H = cols * tile[0], band + rows * tile[1]
        pm = QPixmap(W, H)
        pm.fill(QColor("#0b0f14"))
        p = QPainter(pm)
        try:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            parts = []
            for nm in srcs:
                m = d["meta"].get(nm) or {}
                a = m.get("age")
                parts.append("%s %s" % (nm, ("%.1fs" % a) if isinstance(a, (int, float)) else "?"))
            head = "场景叠加 · 实时帧龄 " + " · ".join(parts)
            if d.get("offline"):
                head += " · 未接: " + "+".join(d["offline"])
            p.setPen(QColor("#7ee787"))
            p.setFont(_node_font(11))
            p.drawText(QRectF(6, 2, W - 12, band - 4), Qt.AlignVCenter | Qt.AlignLeft,
                       p.fontMetrics().elidedText(head, Qt.ElideRight, W - 12))
            for i, nm in enumerate(srcs):
                cx, cy = (i % cols) * tile[0], band + (i // cols) * tile[1]
                b = d["bytes"].get(nm)
                sub = QPixmap()
                if b and sub.loadFromData(b, "JPG") and not sub.isNull():
                    sub = sub.scaled(tile[0] - 4, tile[1] - 20, Qt.KeepAspectRatio,
                                     Qt.SmoothTransformation)
                    p.drawPixmap(QRectF(cx + 2, cy + 2, sub.width(), sub.height()), sub,
                                 QRectF(0, 0, sub.width(), sub.height()))
                m = d["meta"].get(nm) or {}
                bo = m.get("boxes") or {}
                bs = " ".join("%s%d" % (k, v) for k, v in sorted(bo.items())) if bo else "-"
                sa = m.get("spec_age")
                p.setPen(QColor("#e6edf3"))
                p.setFont(_node_font(11, bold=True))
                p.drawText(QRectF(cx + 4, cy + tile[1] - 22, tile[0] - 8, 20),
                           Qt.AlignVCenter | Qt.AlignLeft,
                           "%s · 框 %s · 真值链 %s · 规格 %s" %
                           (nm, bs,
                            "OK" if m.get("tcp_ok") else ("断" if m.get("tcp_ok") is False else "?"),
                            ("%.0fm" % (sa / 60.0)) if isinstance(sa, (int, float)) else "?"))
        finally:
            p.end()
        return pm

    def _ov_live_apply(self):
        """主线程: 各路最新帧 → 拼图 QPixmap → 节点 (video_pixmap / update)"""
        d = self._ov_live
        if not d.get("on"):
            return
        it = self._items.get(d.get("node_id"))
        if it is None:
            self.stop_canvas_live_overlay(quiet=True)
            self._log("⚠️ 场景叠加: 节点已不在画布 (被删/重载) → 实时帧已停")
            return
        srcs = list(d.get("srcs") or [])
        fresh = [nm for nm in srcs
                 if d.get("bytes", {}).get(nm) and d["seq"].get(nm) != d["applied"].get(nm)]
        if fresh:
            pm = self._ov_live_mosaic(d, srcs)
            if pm is not None and not pm.isNull():
                it.video_pixmap = pm
                for nm in fresh:
                    d["applied"][nm] = d["seq"][nm]
                d["frames"] += 1
                if d["frames"] == 1:
                    self._log("✅ 场景叠加: 画布节点已出画面 %dx%d (%d 路: %s)"
                              % (pm.width(), pm.height(), len(srcs), "+".join(srcs)))
        it.video_overlay = ""       # 真值带已画在拼图顶部 (避免与 paint 小字重叠)
        it.update()
        stale = d.get("last_ok") and (time.time() - d["last_ok"] > 6.0)
        if stale and not d.get("warned"):
            d["warned"] = True
            self._log("⚠️ 场景叠加: 画布取帧已断 >6s (失败 %d 次) ⇒ 查视频流/相机"
                      % d.get("fetch_err", 0))
        elif not stale:
            d["warned"] = False

    def _repo_root(self):
        """仓库根 (frozen exe → _MEIPASS; 源码 → tools/gui/ 上溯三级)"""
        return _repo_root_path()

    def _run_cmd(self, cmd, cwd=None, collect=None, line_hook=None, timeout=None):
        """(后台线程内) 执行命令, 输出流式进日志; collect(list) 可选收集原始行; line_hook(ln) 每行回调
        🐛 2026-08-08 老倪: tqdm 用 \\r 刷新不换行 — for line 阻塞 → 块读按 \\r/\\n 分行, 实时全量输出
        🐛 2026-08-20 静静: 无超时 → 子进程挂起 (docker/SSH/网络) 永久卡 worker 线程 → 防重入
           拦截后续所有训练 (GUI"点训练没反应")。加 select 非阻塞读 + deadline (默认 3600s), 超时 kill"""
        import subprocess
        import select as _sel
        try:
            p = subprocess.Popen(cmd, cwd=cwd or self._repo_root(),
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            buf = b""
            deadline = time.time() + (timeout if timeout else 3600)
            while True:
                if time.time() > deadline:
                    self.log_signal.emit(f"❌ 执行超时 ({timeout or 3600}s) 已终止: {cmd[0]}")
                    try:
                        p.kill()
                    except Exception:
                        pass
                    return -1
                r, _, _ = _sel.select([p.stdout], [], [], 1.0)
                if not r:
                    continue
                chunk = os.read(p.stdout.fileno(), 4096)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf or b"\r" in buf:
                    if b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                    elif b"\r" in buf:
                        line, buf = buf.split(b"\r", 1)
                    txt = line.decode("utf-8", "replace").rstrip("\r").strip()
                    if not txt:
                        continue
                    self.log_signal.emit(txt[:600])  # 🐛 老倪: 不要简化 — 完整终端信息
                    if collect is not None:
                        collect.append(txt)
                    if line_hook is not None:
                        try:
                            line_hook(txt)
                        except Exception:
                            pass
            p.wait()
            return p.returncode
        except Exception as ex:
            self.log_signal.emit(f"❌ 执行失败: {ex}")
            return -1

    def _flow_dict(self):
        """当前画布 → flow JSON dict"""
        return {"format": "zmax-simulink", "version": "1.0", "name": "canvas",
                "sim": {"dt": self._sim_dt, "t_end": self._sim_t_end, "solver": "fixed-step"},
                "nodes": self.nodes, "links": self.links}

    @staticmethod
    def _parse_loss_curve(lines, prefer_action=False):
        """训练日志行 → [(step, loss), ...] (宽松解析: step在前或loss在前都认, 失败返回空)
        prefer_action=True (2026-08-05): 优先解析 action_loss:xxx 字段 (剔除 lew_loss,
        三模型 loss 口径统一可比); 无 action_loss 的行回退 loss:xxx"""
        import re
        dedup = {}
        for ln in lines:
            if "loss" not in ln.lower():
                continue
            m = None
            if prefer_action and "action_loss" in ln:
                # 新格式: "action_loss:1.2345 lew_loss:0.5678" (无 step → 用日志累积步数)
                ma = re.search(r"action_loss[:=\s]+([\d.eE+-]+)", ln)
                if ma:
                    loss = float(ma.group(1))
                    # 该行无 step; 用已有最大步数 + log_freq(5) 推断 (2026-08-05: log_freq 50→10→5,
                    # 12%训练时即可见曲线)
                    step = (max(dedup, default=0) + 5) if dedup else 5
                    dedup[step] = loss
                    continue
            pat1 = re.compile(r"step\s*[=:]?\s*(\d+).*?loss[=:\s]+([\d.eE+-]+)")
            pat2 = re.compile(r"loss[=:\s]+([\d.eE+-]+).*?step\s*[=:]?\s*(\d+)")
            m = pat1.search(ln)
            if m:
                step, loss = int(m.group(1)), float(m.group(2))
            else:
                m = pat2.search(ln)
                if not m:
                    continue
                step, loss = int(m.group(2)), float(m.group(1))
            dedup[step] = loss
        return sorted(dedup.items())

    # ── 启动器: 每个操作开一个后台线程, UI 不卡 ──
    def _start_worker(self, fn, busy_msg, stage=None):
        """开后台线程执行 fn, 期间防重入; stage 更新 CI/CD 面板状态"""
        w = getattr(self, "_worker", None)
        if w is not None:
            # 🐛 2026-08-06 修复: worker 终止竞态 — _done(主线程) 触发 _flow_next 时,
            #   worker 线程刚 emit 完还在收尾, isRunning() 短暂 True → 防重入误拦截
            #   后续任务 (Model Zoo VLA-Touch 阻塞不启动!); wait(300) 等正常收尾放行
            if w.isRunning() and not w.wait(300):
                # 🔎 2026-08-06 老倪: "什么叫上一个任务还在跑? 要显示详细信息" — 详细提示
                self._log(self._busy_hint())
                return  # 任务未启动 → 引导不推进 (等上一个完成后用户再点)
        if stage:
            self._cicd_state[stage] = 1  # 运行中
            # 数据闭环引导: 任务真正启动才推进 (防重入 return 时不能推进)
            self._tutorial_on_action(stage)
            # 🧠 ACT-Meta 引导: 训练启动/完成时继续提示, 直到训练完成
            if stage == "train" and getattr(self, "_act_train_guided", False):
                self._log("🚀 训练已启动 (约40s, 4060 CUDA)… 完成后我会继续提示 👇")
        self._log(f"⏳ {busy_msg} (后台执行, UI 可继续操作)…")
        # 🐛 2026-08-12 老倪: ▶运行=left_right 自动训练时 ⏹停止一直灰 (start_sim 的
        # left_right 分支直接 on_train 就 return, 不设按钮状态) → 训练类 worker 启动
        # 时统一启用停止按钮 (stop_sim 会 sudo pkill + docker kill 容器训练)
        if stage == "train":
            try:
                self.btn_run.setText("⏳ 训练中…")
                self.btn_run.setEnabled(False)
                self.btn_stop.setEnabled(True)
            except Exception:
                pass

        def _emit_log(msg):
            self._log(msg)

        def _done(ok, summary):
            if stage:
                self._cicd_state[stage] = 2 if ok else 3  # 成功/失败
            if ok:
                self._log(f"✅ {summary}")
            else:
                self._log(f"❌ {summary}")
            # 🧠 ACT-Meta 引导: 训练完成 → 自动追加下游节点 + 高亮引导下一步
            if stage == "train" and getattr(self, "_act_train_guided", False):
                if ok:
                    self._log("🎉 训练完成! 全新 ACT-Meta 模型已就绪 ✓")
                    self._act_append_after_train()
                else:
                    self._log("❌ 训练失败, 请查看上方日志定位原因")
            # 🎬 双脑训练完成 → 自动后台生成插拔视频 (2026-08-12 老倪: 用户点节点秒开, 不等生成)
            if stage == "train" and ok and "left_right" in summary.lower():
                from PyQt5.QtCore import QTimer as _QT
                self._log("🎬 双脑训练完成, 自动生成插拔视频 (后台, 完成后可秒开)…")
                _oneshot(self, 800, lambda: self.on_insert_video(force=True))
                # 📤 飞书训练报告 (2026-08-12 老倪: 在飞书等报告)
                _msg = f"✅ Z700 训练完成报告\n· 策略: LeftRight 双脑 (左脑MLP+右脑WM)\n· 输出: {summary.split('·')[-1].strip() if '·' in summary else summary}\n· 视频: 后台生成中 (完成后另发)"
                self._feishu_send_text_async(_msg)
                # 📄 训练报告 PDF 自动生成+发飞书 (2026-08-14 老倪: 训练完自动发 PDF, 不等双击)
                _oneshot(self, 5000, self._auto_train_report_pdf)
            # ⚔️ 对比评估完成 → 自动弹出对比图表 (非模态, 2026-08-05 防卡死)
            if stage == "compare" and ok:
                try:
                    from simulink_scope import ModelCompareDialog
                    dlg = ModelCompareDialog(self)
                    self._show_nonmodal(dlg)
                except Exception as ex:
                    self._log(f"⚠️ 对比图表打开失败: {ex}")
            # 📤 PDF 报告完成 → 自动发飞书 dataworld 群 (2026-08-06 老倪:
            #   最后的 PDF 报告也要发到飞书 dataworld 群里; 后台线程发送不卡 UI)
            if stage == "report" and ok:
                self._log("📤 正在发送报告到飞书 dataworld 群…")
                self._send_report_to_feishu_async(summary)
            self._flow_next()  # 全流程流转钩子 (无队列时无操作)
            # 🗑 2026-10-09: 原「有打开的全链路面板则自动刷新」(CICDPanel) — 面板已删, 钩子去掉

        worker = CICDWorker(fn)
        worker.log.connect(_emit_log)
        worker.finished_ok.connect(_done)
        # 2026-08-05 崩溃修复#10: 原 lambda setattr(self,"_worker",None) → finished 回调里
        # 置 None → worker 无引用被 GC, 而 QThread 底层线程未完全终止 → QThread destroyed
        # SIGABRT (PyQt 竞态, 实测 3404 行崩溃); 改: 不置 None, 引用保留到下次覆盖回收
        worker.finished.connect(lambda: None)
        self._worker = worker
        # 🐛 2026-08-19 Segfault 根治: QThread 对象永不 GC — 原"保留到下次覆盖回收",
        # 覆盖时旧 QThread 析构, 其内部 timer 注册在已退出 worker 线程 →
        # killTimer cross-thread → Qt timer 表损坏 → 稍后主线程 activateTimers 悬垂 SIGSEGV
        if not hasattr(self, "_workers"):
            self._workers = []
        self._workers.append(worker)
        # 🔎 2026-08-06 老倪: 记录当前任务详情 (防重入提示用) — 任务名/开始时间/队列剩余
        import re as _re
        self._busy_info = {
            "name": (busy_msg or stage or "任务").split("(")[0].strip().lstrip("⏳ "),
            "start": time.time(),
            "queue_len": max(0, len(getattr(self, "_flow_queue", []) or []) - 1),
            "policy": None,
            "total_steps": None,
        }
        # policy 从 busy_msg 提取 (如 "正在准备 vla_touch 训练") → 训练实时进度读取用
        m = _re.search(r"(act|smolvla_?lew?|vla_touch|awe_zflow)", str(busy_msg))
        if m:
            self._busy_info["policy"] = m.group(1)
        worker.start()


    def open_pipeline_panel(self):
        """打开三阶段渐进式训练管线面板 (仿真→零样本测试→真机微调)"""
        if not getattr(self, "_pipeline_panel", None):
            self._pipeline_panel = PipelinePanel(self)
        self._pipeline_panel.show()
        self._pipeline_panel.raise_()
        self._pipeline_panel.activateWindow()
        self._tutorial_on_action("pipeline")

    # 🧠 ACT-Meta 逐步搭建引导: 从模块库逐模块搭建成最终模型 (2026-08-04 老倪)
    # 每步: 高亮模块库按钮 + 日志提示 → 用户点击添加 → 匹配推进 → 8步搭完自动连线
    # 🗑 2026-08-10 老倪: 视觉主干/VAE 子模块已删 (VEH.5.16/17) → 引导同步去 2 步 (变 7 步)
    ACT_BUILD_STEPS = [
        ("📦 metaworld_peg", "hardware", "第1/7步 数据源: 点击左侧模块库「📦 metaworld 数据」(4D/4D, sawyer 关节)"),
        ("🔤 Transformer Encoder", "model", "第2/7步 上下文编码: 点击「🔤 Transformer Encoder」(官方 ACT.encoder, 4层)"),
        ("🔡 Transformer Decoder", "model", "第3/7步 动作解码: 点击「🔡 Transformer Decoder」(官方 ACT.decoder, DETR queries)"),
        ("🎯 Action Head 4D", "action", "第4/7步 输出适配: 点击「🎯 Action Head 4D」(★适配 metaworld 4D, 真机6D)"),
        ("⏳ Temporal Ensemble", "condition", "第5/7步 动作平滑: 点击「⏳ Temporal Ensemble」(官方 ACTTemporalEnsembler)"),
        ("🚀 全新训练", "system", "第6/7步 训练入口: 点击「🚀 全新训练」(双击启动 metaworld 训练)"),
        ("📊 Scope 示波器", "action", "第7/7步 效果观察: 点击「📊 Scope 示波器」(训练完双击它看 loss 波形)"),
    ]

    def open_model_engine_window(self):
        """🧠 模型引擎 → **独立窗口** (老倪 2026-10-14: 「在状态空间工程, 增加一个模型引擎按钮,
        用于打开模型引擎的独立窗口」)。

        内容 = 与主控制台功能区**同一个 `ModelEnginePanel`** (同一份代码 ⇒ 列宽/逐格文字/颜色逐像素一致,
        判据 `tools/verify_model_engine_same_render.py`), 数据唯一依据 = `model_inventory --json` + 8796 `/status/all`
        (面板自带 5s 轮询, 所以训练状态/推理状态会自己刷新, 不是打开那一刻的快照)。
        非模态: 可与画布/3D 并排看; 关掉再点即复用, 不新开第二个。
        """
        w = getattr(self, "_me_win", None)
        try:
            if w is not None and w.isVisible():
                w.raise_()
                w.activateWindow()
                return w
        except Exception:                                                       # noqa: BLE001
            pass
        try:
            _d = os.path.dirname(os.path.abspath(__file__))
            if _d not in sys.path:
                sys.path.insert(0, _d)
            from model_engine_window import ModelEngineWindow
        except Exception as e:                                                  # noqa: BLE001
            self._log("⛔ 模型引擎独立窗口无法打开: %r" % (e,))
            return None
        try:
            # 🖥 2026-10-14 老倪「无法最大化」真根因: 传了 parent ⇒ WM_TRANSIENT_FOR 被设上 ⇒
            #   GNOME 不给瞬态窗口 MAXIMIZE 权限 (_NET_WM_ALLOWED_ACTIONS 里没有 MAXIMIZE_*), 实测按钮无效。
            #   ⇒ 不传父窗口 (真·独立顶层窗), 实例由 self._me_win 持有 (复用不重开, 生命周期照样管住)。
            win = ModelEngineWindow(None)
            self._me_win = win
            win.show()
            win.raise_()
            win.activateWindow()
            self._log("🧠 模型引擎: 独立窗口已打开 (L2~L5 在役 + 🔎 候选行; 与功能区同一界面同一唯一依据)")
            return win
        except Exception as e:                                                  # noqa: BLE001
            self._log("⚠️ 模型引擎独立窗口打开失败: %r" % (e,))
            return None

    def open_config_window(self):
        """🗂 配置中心 → **独立窗口** (老倪 2026-10-13)。

        数据一致性口径: 独立窗口与主控制台**同一唯一依据** — 页面类 ConfigCenterPage 每次 _j() 直读磁盘
        (无缓存), 本方法打开即 reload_from_source(), 之后每 3s 比对唯一依据指纹 (sha256), 变了就重读;
        因此主控制台/别的会话改了 config/ 或工程库, 这个窗口会自动跟上, 不会显示陈旧副本。
        再点按钮: 复用已有窗口 → 重读唯一依据 → 置顶 (不新开第二个)。
        """
        from PyQt5.QtCore import QTimer as _QT
        w = getattr(self, "_cfg_win", None)

        def _src_mtime():
            """配置页源码 mtime —— 源码改过就必须重建页面对象 (老对象里跑的永远是旧类)。"""
            try:
                return os.path.getmtime(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                     "veh6_config_page.py"))
            except OSError:
                return 0.0
        try:
            if w is not None and w.isVisible():
                _mt = _src_mtime()
                if _mt and _mt > float(getattr(w, "_cfg_src_mtime", 0.0) or 0.0) + 0.5:
                    # 🆕 2026-10-28: 老倪改的是配置中心界面本身 —— 复用旧窗口只会显示旧代码。
                    #   源码变了 ⇒ 关掉重建这个页面 (只重建配置中心, 不动主控制台: 控制台禁反复重启)。
                    self._log("♻️ 配置中心源码已更新 ⇒ 重建页面 (主控制台不动)")
                    try:
                        w.close()
                        w.deleteLater()
                    except Exception:                                           # noqa: BLE001
                        pass
                    self._cfg_win = None
                    w = None
                else:
                    try:
                        w._cfg_page.reload_from_source()
                    except Exception:                                           # noqa: BLE001
                        pass
                    w.raise_()
                    w.activateWindow()
                    return w
        except Exception:                                                       # noqa: BLE001
            pass
        try:
            # 🆕 2026-10-28: 主控制台**不重启**也要能看到配置中心的新界面 ——
            #   sys.modules 里是 import 那一刻的旧模块, 只 close/reopen 窗口还是旧类。
            #   源码 mtime 变过 ⇒ importlib.reload 一次; 已实例化的老页面不受影响 (各用各的类)。
            import importlib as _il_cfg
            import veh6_config_page as _vcp_mod
            _mt_cfg = _src_mtime()
            if _mt_cfg and _mt_cfg > float(getattr(self, "_cfg_mod_mtime", 0.0) or 0.0) + 0.5:
                _il_cfg.reload(_vcp_mod)
                self._cfg_mod_mtime = _mt_cfg
                self._log("♻️ 配置中心模块已重载 (源码 mtime %.0f)" % _mt_cfg)
        except Exception as _erc:                                               # noqa: BLE001
            try:
                self._log("⚠️ 配置中心模块重载失败 (用已加载版本): %r" % (_erc,))
            except Exception:                                                   # noqa: BLE001
                pass
        try:
            from veh6_config_page import ConfigCenterPage
        except Exception as e:                                                  # noqa: BLE001
            self._log("⛔ 配置中心独立窗口无法打开: %r" % (e,))
            return None
        dlg = QDialog(self.window() or self)
        dlg.setWindowTitle("🗂 配置中心 · 独立窗口 (与主控制台同一唯一依据)")
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowMaximizeButtonHint | Qt.WindowMinimizeButtonHint)
        # 🔴 老倪 2026-10-15: 「任务配置的窗口, 太矮了, 看不到任务, 调高, 优化UI显示」
        #   原来固定 resize(1480, 900): 离屏实测该尺寸下**上方工作区只有 ~450px**
        #   (底部信息窗按"窗口高度的 50%"默认拿走 ~450px), 任务表被布局压到 192px ⇒ 7 行任务只见 1 行。
        #   改成按**屏幕可用区**给够 (仍留边距, 不出屏), 并给一个不许再拖矮的最小高度。
        _dlg_w, _dlg_h = 1480, 900
        try:
            from PyQt5.QtWidgets import QApplication as _QApp
            _scr = (_QApp.primaryScreen() or None)
            _ag = _scr.availableGeometry() if _scr is not None else None
            if _ag is not None and _ag.width() > 100 and _ag.height() > 100:
                # 宽度: 0.62~1700 之间 (保持左右有主控制台余光); 高度: 0.92 可用高, 上限 1700
                # (任务配置页装下「任务表(7 行真实行高 ~552px) + 元任务表(300px)」实测需 **1054px** 工作区,
                #  再加页签/阵图条 35px ⇒ 窗口要 1500+ 才一屏放得下; 高度上限 1700 是给底部信息窗留够余量)
                _dlg_w = max(1280, min(1700, int(_ag.width() * 0.62)))
                _dlg_h = max(980, min(1700, int(_ag.height() * 0.92)))
        except Exception:                                                       # noqa: BLE001
            pass
        dlg.resize(_dlg_w, _dlg_h)
        dlg.setMinimumSize(1280, 900)           # 比这更矮就一定看不到任务 ⇒ 不让拖到那儿
        dlg.setToolTip("默认窗口 %dx%d (按屏幕可用区算, 不出屏) —— 上方工作区要够高才看得到全部任务行; "
                       "底部信息窗高度可用分隔条拖, 或点「▾ 收起信息窗」把空间让给任务表" % (_dlg_w, _dlg_h))
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        page = ConfigCenterPage(model_page=None)
        lay.addWidget(page, 1)
        try:                                        # 顶栏「← 返回主窗口」在独立窗口里 = 关窗 (语义一致)
            page.back_btn.clicked.disconnect()
        except Exception:                                                       # noqa: BLE001
            pass
        try:
            page.back_btn.clicked.connect(dlg.close)
        except Exception:                                                       # noqa: BLE001
            pass
        fp0 = {}
        try:
            fp0 = page.reload_from_source()          # 打开即对齐唯一依据
        except Exception:                                                       # noqa: BLE001
            pass
        dlg._cfg_page = page
        dlg._cfg_fp0 = fp0
        dlg._cfg_src_mtime = _src_mtime()          # 记住建这个页面时的源码 mtime (变了就重建, 见上)

        def _sync():                                 # 每 3s 与磁盘唯一依据比对 (跨窗口一致性)
            try:
                cur = page.source_fingerprint()
                prev = getattr(dlg, "_cfg_fp", None) or fp0
                if cur != prev:
                    page.reload_from_source()
                    dlg._cfg_fp = cur
                    self._log("🔗 配置中心独立窗口: 唯一依据已变 → 已重读对齐 (%d 个唯一依据文件)" % len(cur))
            except Exception:                                                   # noqa: BLE001
                pass
        tmr = _QT(dlg)
        tmr.setInterval(3000)
        tmr.timeout.connect(_sync)
        tmr.start()
        dlg._cfg_timer = tmr

        def _on_close(*_a):
            try:
                tmr.stop()
            except Exception:                                                   # noqa: BLE001
                pass
            try:
                page.deleteLater()
            except Exception:                                                   # noqa: BLE001
                pass
            self._cfg_win = None
        dlg.finished.connect(_on_close)
        self._cfg_win = dlg
        dlg.show()
        self._log("🗂 配置中心独立窗口已打开 (同一唯一依据 · 指纹 %s)" %
                  (", ".join("%s=%s" % (k.split("/")[-1], v[:8]) for k, v in list(fp0.items())[:3]) or "—"))
        return dlg

    def _open_float_workflow(self, title, setup_fn):
        """在独立浮动窗口打开一个新流程实例 (2026-08-05 老倪:
        "点击 ACT-Meta 引导后主屏幕没有切换, 你应该再打开一个独立窗口, 直接打开新流程,
         用户可以自主决定是否关掉这个独立窗口")
        新实例自带 模块库+画布+日志, 停掉采集轮询; 窗口可最大化, 关闭即丢弃新流程。
        """
        new_w = self.__class__()          # 独立实例 (不碰主画布)
        try:
            new_w._acq_timer.stop()        # 浮动实例不轮询采集
        except Exception:
            pass
        dlg = QDialog(self.window() or self)
        dlg.setWindowTitle(title)
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowMaximizeButtonHint
                           | Qt.WindowMinimizeButtonHint)
        dlg.setStyleSheet("QDialog{background:#f6f8fa;}")
        dlg.resize(1360, 860)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        # 只放 主要操作窗口 (模块库 + 画布 MDI) + 底部日志 — 不是整套控制台
        # (2026-08-05 老倪: "actmeta按钮打开的是主要操作的子窗口, 不是又打开控制台")
        lay.addWidget(new_w._main_split, 1)
        lb = new_w.log_box
        lb.setMaximumHeight(96)
        lay.addWidget(lb)

        def _on_close(*_a):
            try:
                new_w._acq_timer.stop()
            except Exception:
                pass
            try:
                new_w._close_bubble(getattr(new_w, "_bubble", None))
            except Exception:
                pass
            new_w.deleteLater()

        dlg.finished.connect(_on_close)
        setup_fn(new_w)
        dlg.show()
        return dlg

    def open_act_meta_float(self):
        """🧠 ACT-Meta 引导 → 独立浮动窗口新流程 (主画布保留, 用户自主决定关闭)"""
        self._open_float_workflow("🧠 ACT-Meta 引导 · 新流程窗口 (可最大化, 关闭即弃)",
                                  lambda w: w.open_act_meta())

    def open_act_meta(self):
        """🧠 ACT-Meta 引导: 从模块库逐步搭建 metaworld 全新训练模型, 全程提示"""
        # 若画布已有内容, 确认清空 (重新搭建)
        if self.nodes:
            if not self._qmsg_yes("ACT-Meta 逐步搭建",
                                  "逐步搭建将清空当前画布，继续？\n(也可在左侧模块库点「🧠 ACT-Meta 完整模型」一键加载)"):
                return
        self.clear()
        self._act_build_step = -1
        self._act_build_active = True
        self._log("════ 🧠 ACT-Meta 逐步搭建引导 · 从模块库搭成完整模型 ════")
        self._log("🎯 目标: metaworld 数据 → ResNet18 → Encoder → Decoder → ActionHead(4D) → Ensemble → 训练(无VAE) → Scope")
        self._log("📋 每步请点击左侧模块库「🧠 ACT 模型·子模块」分类下的高亮模块, 共9步")
        self._act_build_next()

    def _act_build_next(self):
        """推进到下一步: 高亮模块库按钮 + 提示"""
        self._act_build_step += 1
        if self._act_build_step >= len(self.ACT_BUILD_STEPS):
            self._act_build_finish()
            return
        name, ntype, msg = self.ACT_BUILD_STEPS[self._act_build_step]
        # 高亮模块库对应按钮 (金框脉冲, 复用教程高亮工具)
        btn = getattr(self.library, "_lib_btns", {}).get(name)
        if btn is not None:
            self._tutorial_highlight(btn)
        self._log(f"👆 {msg}")

    def _act_build_on_add(self, name):
        """用户从模块库点击了模块 → 匹配则: 自动摆放理想位置 + 增量连线 + 推进"""
        if not getattr(self, "_act_build_active", False):
            return
        if self._act_build_step < 0:
            return
        cur_name, _, _ = self.ACT_BUILD_STEPS[self._act_build_step]
        if name != cur_name:
            # 点错模块: 明确提示 (不静默)
            self._log(f"❓ 不是这一步 — 请点击左侧模块库中金色高亮的「{cur_name}」")
            return
        # ✅ 匹配: 自动摆放 + 增量连线
        self._tutorial_cleanup_highlight()
        step = self._act_build_step
        node = self.nodes[-1]  # 刚添加的节点 (add_node 追加到末尾)
        it = self._items.get(node["id"])
        # 理想位置: 按步骤横排 (x=120+i*260, y=80), 与模板一致
        ideal_x, ideal_y = 120 + step * 260, 80
        node["x"], node["y"] = ideal_x, ideal_y
        if it is not None:
            it.setPos(ideal_x, ideal_y)
            it.update()
        self._log(f"✅ 已添加: {name} · 自动摆放到 {ideal_x},{ideal_y} · 画布 {len(self.nodes)}/{len(self.ACT_BUILD_STEPS)}")
        # 增量连线: 按 ACT-Meta 模板拓扑, 只连两端都已存在的连线 (不重复)
        self._act_build_link_existing()
        self.canvas._scene.update()
        self._act_build_next()

    def _act_build_link_existing(self):
        """按模板拓扑连线: 两端节点都已存在且未连过的才连 (引导中增量调用)"""
        tmpl = None
        for item in REFERENCE_APPS:
            nm = item[0]
            if nm == "🧠 ACT-Meta 全新训练":
                tmpl = (item[1], item[2])
                break
        if not tmpl:
            return
        tpl_nodes, tpl_links = tmpl
        existing = [n["id"] for n in self.nodes]
        linked_pairs = set()
        for lk in self.links:
            # links 元素是 dict: {"f": src_id, "t": dst_id}
            if isinstance(lk, dict):
                linked_pairs.add((lk.get("f"), lk.get("t")))
            else:
                try:
                    linked_pairs.add((lk[0], lk[1]))
                except Exception:
                    pass
        # 找当前节点与模板索引的对应
        idx_of = {}
        for i, (ntype, nm, _p) in enumerate(tpl_nodes):
            for n in self.nodes:
                if n.get("name") == nm:
                    idx_of[i] = n["id"]
                    break
        for fi, ti in tpl_links:
            sf, st = idx_of.get(fi), idx_of.get(ti)
            if sf and st and sf in existing and st in existing:
                if (sf, st) not in linked_pairs:
                    self.add_link(self._items.get(sf), self._items.get(st))
                    linked_pairs.add((sf, st))

    def _act_build_finish(self):
        """8步搭完: 确认连线完整 → 进入训练引导 (直到训练完成)"""
        self._act_build_active = False
        self._act_build_step = -1
        # 保障: 补齐模板拓扑连线 (增量阶段可能因顺序漏连)
        self._act_build_link_existing()
        self.canvas._scene.update()
        tmpl = None
        for item in REFERENCE_APPS:
            nm = item[0]
            if nm == "🧠 ACT-Meta 全新训练":
                tmpl = (item[1], item[2])
                break
        if tmpl and len(self.nodes) >= 9:
            self._log("🎉 9/9 搭建完成! 已自动摆放 + 按官方 ACT 拓扑自动连线")
            self._log("👉 点「▶ 运行」启动全流程 (训练 ~40s), 或双击「🚀 全新训练」节点")
            self._log("📊 训练完成后双击「📊 Scope 示波器」→ 看 loss 下降波形 (Simulink Scope 对标)")
            self._log("💡 训练完成后我会继续提示下一步; 也可删除后重新搭建")
            # 开启训练引导: 训练启动/完成时自动提示
            self._act_train_guided = True
        else:
            self._log("⚠️ 搭建未完成, 请检查画布节点")

    def _highlight_node(self, node, ms=6000, follow=True):
        """画布节点金框高亮 (paint 读 node['hl'] 画金色粗框), ms 后自动清除

        🎯 2026-10-09 老倪: 「运行到哪个节点, 哪个节点要高亮, 而且画布要跳到这个节点」
        → follow=True (默认) 时同时把画布视口跳到该节点; ☑「跟随单步」取消勾选即关。
        """
        # 清掉其他节点的高亮, 保证只有一个金框
        for n in self.nodes:
            if n.get("hl"):
                n["hl"] = False
                it = self._items.get(n["id"])
                if it:
                    it.update()
        node["hl"] = True
        it = self._items.get(node["id"])
        if it is not None:
            it.update()
        self.canvas._scene.update()
        if follow:
            self._follow_to(node)

        def _clear():
            if node.get("hl") and self._items.get(node["id"]) is it:
                node["hl"] = False
                if it is not None:
                    it.update()

        _oneshot(self, ms, _clear)

    # ══ 🎯 单步跟随 / 定位 / 实现位置 (2026-10-09 老倪: 全面检查每个节点实现 + 单步跳转) ══
    def _show_run_cfg(self):
        """⚙️ 运行开关页入口 —— 🔴 2026-10-15 老倪: 「画布右侧栏…删除 运行开关」

        该页已从右侧栏下拉撤出 (ModelTreeDock.VIEW_KEYS 不再含 "run_cfg"), 这里不再切页,
        **如实报告**开关本体在哪、去哪儿改 (不假装还能打开一个已经不在下拉里的页)。
        开关本身零改动: 6 个 QCheckBox 对象仍挂在隐藏的 d.run_cfg 页里, 引擎照旧读 self.chk_*。
        """
        d = getattr(self, "model_tree", None)
        if d is None:
            self._log("⚠️ 右侧面板未就绪")
            return
        try:
            _n = len(getattr(d.run_cfg, "_cks", {}) or {})
            self._log("🔧 运行开关页已按老倪 2026-10-15 从右侧栏删除; %d 个开关本体仍在 (引擎零改动) —— "
                      "改档位去主界面「🎛 参数中心」🟠开关/调试组 (6 条), 或画布工具栏 ▶运行/⏭单步 直接跑" % _n)
        except Exception as ex:                                              # noqa: BLE001
            self._log(f"⚠️ 运行开关状态读取失败: {ex}")

    def _follow_to(self, node, force=False):
        """⏭ 单步跟随: 画布跳到当前节点 (画布太大, 找不到节点)。

        force=True → 无视 ☑「跟随单步」复选框 (Ctrl+L 用)。"""
        if node is None:
            self._log("⚠️ 跟随单步: 没有可定位的节点 (先单步/运行一次)")
            return False
        nid = node.get("id")
        now = time.time()
        # 同一次单步会经两条路进来 (step_sim → _run_node_single → _highlight_node),
        # 2 秒内对同一节点只跳一次, 免得终端刷两行、画布跳两次
        if (not force and getattr(self, "_follow_last", None)
                and self._follow_last[0] == nid and now - self._follow_last[1] < 2.0):
            return True
        self._follow_last = (nid, now)
        self._last_step_node = nid      # 记下来, Ctrl+L 回跳用
        chk = getattr(self, "chk_follow_step", None)
        if not force and chk is not None and not chk.isChecked():
            # 关掉跟随时, 也报一次位置 (终端可读, 不铺画布文字 — 老倪定稿口径)
            self._log("🎯 已关跟随单步 · 当前节点 %s (按 Ctrl+L 可跳过去)" % node.get("name", "?"))
            return False
        ok, info = self.canvas.focus_node(nid)
        if ok:
            self._log("📍 画布已跳到: %s  (%s)" % (node.get("name", "?"), info))
        else:
            self._log("⚠️ 画布跳转失败: %s" % info)
        return ok

    def _impl_line(self, node):
        """节点的实现位置: 语义 key · 函数名 · 文件:行 (全面检查每个节点实现用)。

        唯一依据: engineering.registry (key→fn) + sourceview.get_node_location (含 _EXTERNAL_LOC 外部源)。"""
        try:
            from lerobot.engineering import registry, sourceview
        except Exception:
            try:
                from node_logic import registry, sourceview      # 兼容壳
            except Exception:
                return "实现: (无法读取 registry)"
        name = node.get("name", "")
        key = registry.match_node(name)
        if not key:
            return "实现: ⚠️ 无匹配关键字 (双击会落保障)"
        info = registry.get(key) or {}
        fn = info.get("fn")
        fname = getattr(fn, "__name__", "?")
        path, line, modified = sourceview.get_node_location(key)
        if not path:
            path, line = registry.home_file(key), registry.home_line(key)
        if path:
            try:
                path = os.path.relpath(path, _repo_root_path())
            except Exception:
                pass
            return "实现: %s → %s()  %s:%s%s" % (key, fname, path, line,
                                              "  [已改版]" if modified else "")
        return "实现: %s → %s()" % (key, fname)

    def core_node_id(self):
        """系统核心节点的 id = 🧮 流形引擎 (params.core=True 或 type=ss_mani_eng); 没有就返回 None。"""
        for n in (getattr(self, "nodes", None) or []):
            if n.get("type") == "row_bg":
                continue
            _p = n.get("params") or {}
            if _p.get("core") or _p.get("manifold_engine") or n.get("type") == "ss_mani_eng" \
                    or n.get("id") == "ss_mani_eng":
                return n.get("id")
        return None

    def center_on_core_node(self, quiet: bool = False) -> bool:
        """🧮 把视口居中到**系统核心** (流形引擎) —— 打开工程/快捷键 Ctrl+Shift+C 用。

        找不到就**如实报缺** (不假装居中过): 本工程没有核心节点时给出明确提示。
        """
        try:
            nid = self.core_node_id()
            if not nid:
                if not quiet:
                    self._log("⚠️ 核心居中: 本工程找不到核心节点 (params.core=True 或 type=ss_mani_eng) — 未居中")
                return False
            ok, info = self.canvas.focus_node(nid, min_scale=0.75, max_scale=1.6)
            if not quiet:
                self._log(("🧮 已居中系统核心: " if ok else "⚠️ 核心居中失败: ") + str(info))
            return bool(ok)
        except Exception as e:                                                 # noqa: BLE001
            self._log(f"⚠️ 核心居中异常: {type(e).__name__}: {e}")
            return False

    def locate_current_node(self):
        """📍 定位节点 (Ctrl+L): 跳到当前单步/运行到的节点 (不论跟随开关)。"""
        nid = getattr(self, "_last_step_node", None)
        node = None
        for n in self.nodes:
            if n.get("status") == "step_active" or n.get("hl"):
                node = n
                break
        if node is None and nid:
            node = self._by_id(nid)
        if node is None:
            cur = getattr(self, "_ss_step_idx", None)
            order = getattr(self, "_ss_step_order", None) or getattr(self, "_step_order", None)
            if order and cur is not None and 0 <= cur < len(order):
                node = self._by_id(order[cur]) if isinstance(order[cur], str) else order[cur]
        if node is None:
            self._log("⚠️ 还没有单步过 — 先点 ⏭ 单步 (或右键「运行节点」) 再定位")
            return
        ok, info = self.canvas.focus_node(node.get("id"))
        self._log(("📍 " if ok else "⚠️ ") + "定位: %s  (%s)" % (node.get("name", "?"), info))

    def fit_all_nodes(self):
        """🏠 全览 (Ctrl+0): 缩放到能看见全部节点。"""
        ok, info = self.canvas.fit_all()
        self._log(("🏠 " if ok else "⚠️ ") + info)

    def audit_node_impls(self):
        """🧾 全面检查每个节点的实现: 调 tools/ss_node_impl_audit.py (只读) → 终端汇总 + 全表落盘。

        输出: 每个功能节点的 语义key → 函数() 真实源文件:行号 + 单步序 (哪些会被 ⏭单步 执行)。
        唯一依据: engineering.registry / sourceview (含 _EXTERNAL_LOC 外部源), 与双击看源码同源。"""
        import subprocess
        tool = os.path.join(_repo_root_path(), "tools", "ss_node_impl_audit.py")
        if not os.path.exists(tool):
            self._log("⚠️ 找不到 %s" % tool)
            return
        self._log("🧾 节点实现审计中… (89 节点逐条解析 registry + 源文件位置)")
        try:
            r = subprocess.run([sys.executable, tool, "--write"],
                               capture_output=True, text=True, timeout=300,
                               cwd=_repo_root_path())
        except Exception as e:                                                # noqa: BLE001
            self._log("⚠️ 审计失败: %s: %s" % (type(e).__name__, e))
            return
        out = (r.stdout or "").strip() or (r.stderr or "").strip()
        head = out.splitlines()
        for ln in head[:12]:
            self._log(ln)
        if len(head) > 12:
            self._log("   … 其余 %d 行见 reports/node_impl_audit.txt" % (len(head) - 12))
        self._log("🧾 审计完成 (exit=%s) · 全表: reports/node_impl_audit.txt · JSON: reports/node_impl_audit.json"
                  % r.returncode)

    def _act_append_after_train(self):
        """🧠 ACT-Meta 引导: 训练完成 → 自动追加「✅ 模型验证」+「📦 集成打包」
        节点并连线 (训练→验证→集成), 金框高亮集成节点 + 气泡引导双击推回 ECS。
        画布已有同名节点则跳过添加只补连线, 可重复训练不产生重复节点。
        """
        names = [n["name"] for n in self.nodes]
        n_verify = None
        n_pack = None
        if "✅ 模型验证" not in names:
            x = 120 + len(self.nodes) * 260
            n_verify = self.add_node("condition", "✅ 模型验证", x, 80,
                                     {"strict": True, "desc": "双击运行验证 (validate_flow)"})
        else:
            n_verify = next(n for n in self.nodes if n["name"] == "✅ 模型验证")
        if "📦 集成打包" not in names:
            x = 120 + len(self.nodes) * 260
            n_pack = self.add_node("action", "📦 集成打包", x, 80,
                                   {"target": "ECS", "desc": "双击上传 ECS (cicd_deploy push)"})
        else:
            n_pack = next(n for n in self.nodes if n["name"] == "📦 集成打包")
        # 连线: 训练 → 验证 → 集成 (add_link 自带防重复)
        train_nodes = [n for n in self.nodes if "训练" in n["name"]]
        if train_nodes:
            src = train_nodes[-1]
            have = {(lk["f"], lk["t"]) for lk in self.links}
            if (src["id"], n_verify["id"]) not in have:
                self.add_link(self._items[src["id"]], self._items[n_verify["id"]])
            if (n_verify["id"], n_pack["id"]) not in have:
                self.add_link(self._items[n_verify["id"]], self._items[n_pack["id"]])
        self._log("➕ 已自动追加「✅ 模型验证」「📦 集成打包」节点并连线 (训练→验证→集成)")
        self._log("👆 金色高亮 = 「📦 集成打包」— 双击它把新模型推回 ECS; 也可先双击「✅ 模型验证」检查合规")
        # 金框高亮 + 气泡指引
        self._highlight_node(n_pack)
        try:
            view = self.canvas
            it = self._items.get(n_pack["id"])
            if it is not None:
                gp = view.mapToGlobal(view.mapFromScene(it.sceneBoundingRect().center()))
                self._show_bubble(gp, "👆 双击金色高亮「📦 集成打包」→ 新模型推回 ECS", ms=6000)
        except Exception:
            pass

    def on_validate(self, strict=True, **kw):
        """① 验证: 后台执行 validate_flow.py (不卡 UI)

        strict: 节点逻辑可修改区 (True=全8项检查 / False=只查格式与连线)
        """
        self._log("════ ① 模型验证 (Model Advisor 对标) ════")

        def _work():
            import tempfile
            flow = self._flow_dict()
            tmp = os.path.join(tempfile.gettempdir(), "zmax_canvas_flow.json")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(flow, f, ensure_ascii=False, indent=2)
            root = self._repo_root()
            cmd = [_resolve_python(), os.path.join(root, "tools", "ci", "validate_flow.py"), tmp]
            if strict:
                cmd.append("--strict")
            rc = self._run_cmd(cmd)
            os.remove(tmp)
            return (rc == 0), ("模型合规, 可进入训练" if rc == 0 else "验证失败 · 修复后重试")

        self._start_worker(_work, "正在验证模型标准合规性", stage="validate")

    def _ensure_training_data(self, data_source=None):
        """(后台线程内) 确定训练数据源:
        1) 优先拉取 ECS 中转的 Orin 真实采集数据 (relay /latest)
        2) 无真实数据 → 回退 metaworld 占位数据集 (明确提示)
        data_source: 节点逻辑可修改区强制 (orin=只拉真实 / metaworld=只占位 / None=画布switch决策)
        返回 (dataset_root, source_label, real_data:bool)
        """
        import requests as _rq
        root = self._repo_root()
        real_dir = os.path.join(root, "data", "closed_loop")
        # 🐛 2026-08-19: left_right 训练配置用 data/metaworld_peg_long (39D 12集3600帧)
        placeholder = os.path.join(root, "data", "metaworld_peg_long") \
            if os.path.isdir(os.path.join(root, "data", "metaworld_peg_long")) \
            else os.path.join(root, "data", "datasets", "metaworld_peg")

        # 0. 节点逻辑可修改区强制数据源 (node_logic.py ✏️) — 优先于画布 switch
        if data_source == "ss_sim":
            # 🧮 状态空间仿真数据集 (2026-08-20 老倪: 状态空间接入训练流程)
            ss_dir = os.path.join(root, "data", "datasets", "ss_insert_lerobot")
            if not os.path.isfile(os.path.join(ss_dir, "meta", "info.json")):
                self.log_signal.emit("🧮 状态空间数据集不存在 → 自动生成 (仿真 8 轮 + 转换 LeRobot)…")
                try:
                    sys.path.insert(0, os.path.join(root, "tools", "gui"))
                    from state_space_sim import export_dataset
                    p, n, (ok, ep) = export_dataset(n_episodes=8, seed_base=100, log=lambda m: self.log_signal.emit(f"   {m}"))
                    self.log_signal.emit(f"📥 仿真数据: {n}帧 · 成功 {ok}/{ep} → {p}")
                    import subprocess as _sp
                    _py = _resolve_python()   # 🐛 打包环境禁 venv 硬编码路径
                    if not os.path.exists(_py):
                        _py = "python3"
                    r = _sp.run([_py, os.path.join(root, "tools", "build_ss_dataset.py")],
                                capture_output=True, text=True, timeout=300)
                    if r.returncode != 0:
                        self.log_signal.emit(f"❌ 数据集转换失败: {(r.stderr or '')[-200:]}")
                        return None, None, False
                except Exception as ex:
                    self.log_signal.emit(f"❌ 状态空间数据集生成失败: {ex}")
                    return None, None, False
            if os.path.isfile(os.path.join(ss_dir, "meta", "info.json")):
                self.log_signal.emit("🧮 数据源 [状态空间仿真] → 仿真专家演示数据集 (39D/4D, 训练学仿真前馈)")
                return ss_dir, "状态空间仿真数据集", True
            self.log_signal.emit("⚠️ 强制 ss_sim 但数据集不可用 → 回退自动选择")
        elif data_source == "metaworld":
            if os.path.isdir(placeholder):
                self.log_signal.emit("📦 节点逻辑强制 [metaworld] → 使用占位集 (不拉 relay)")
                return placeholder, "metaworld 占位集 (节点逻辑)", False
            self.log_signal.emit("⚠️ 强制 metaworld 但 data/datasets/metaworld_peg 不存在 → 回退自动选择")
        elif data_source == "orin":
            self.log_signal.emit("📥 节点逻辑强制 [Orin] → 只拉 relay 真实数据")
            src = "orin"
        else:
            # 画布数据源选择: Switch 节点优先, 其次数据源激活节点 (CICD 主控台)
            sw = self._switch_state()
            if sw is not None:
                src = sw
            else:
                src = self._active_source()
            if src == "metaworld":
                if os.path.isdir(placeholder):
                    self.log_signal.emit("📦 数据源 [metaworld] → 使用 metaworld 占位集 (不拉 relay)")
                    return placeholder, "metaworld 占位集", False
                self.log_signal.emit("⚠️ 选了 metaworld, 但 data/datasets/metaworld_peg 不存在 → 回退自动选择")
            elif src == "orin":
                self.log_signal.emit("📥 数据源 [Orin] → 强制拉取 relay 真实数据")
            else:
                # 🐛 2026-08-09 老倪: 无 switch 时默认本地 metaworld (Orin 原始包未转 parquet 数据集,
                #   拉 relay 存档 closed_loop 会 FileNotFoundError — 不再默认拉)
                if os.path.isdir(placeholder):
                    self.log_signal.emit("📦 数据源默认 [metaworld] → 本地占位集训练 (Orin 未转数据集前不用 relay)")
                    return placeholder, "metaworld 占位集 (默认)", False

        # 1. 尝试拉真实数据
        try:
            r = _rq.get("https://datadrive.world/api/relay/latest", timeout=8)
            if r.status_code == 200:
                pkg = r.json()
                frames = pkg.get("frames", [])
                if frames:
                    # action 恒等修复 (采集端 bug: action==state → 关节速度差分)
                    try:
                        sys.path.insert(0, os.path.join(root, "tools"))
                        from fix_orin_action import fix_frames
                        n_fixed, fixed = fix_frames(frames)
                        if fixed:
                            self.log_signal.emit(f"🛠 检测到 action==state → 已修复为关节速度差分 ({n_fixed}帧)")
                    except Exception as ex:
                        self.log_signal.emit(f"⚠️ action修复跳过: {ex}")
                    os.makedirs(real_dir, exist_ok=True)
                    ts = time.strftime("%Y%m%d_%H%M%S")
                    raw = os.path.join(real_dir, f"pkg_{ts}.json")
                    with open(raw, "w", encoding="utf-8") as f:
                        json.dump(pkg, f, ensure_ascii=False, indent=2)
                    import numpy as np
                    n = len(frames)
                    n_state = len(frames[0].get("observation.state") or frames[0].get("joint") or [7])
                    n_act = len(frames[0].get("action") or [6])
                    states = np.zeros((n, n_state), dtype=np.float32)
                    actions = np.zeros((n, n_act), dtype=np.float32)
                    for i, fr in enumerate(frames):
                        states[i] = (fr.get("observation.state") or fr.get("joint") or [0]*n_state)[:n_state]
                        actions[i] = (fr.get("action") or [0]*n_act)[:n_act]
                    npz = os.path.join(real_dir, f"orin_{ts}.npz")
                    np.savez_compressed(npz, states=states, actions=actions,
                                        task_name="zmax_orin", fps=30)
                    self.log_signal.emit(f"📡 拉取 Orin 真实数据: {n}帧 → {os.path.basename(npz)}")
                    return real_dir, f"Orin 真实数据 ({n}帧)", True
                else:
                    self.log_signal.emit("⚠️ relay 有响应但无帧数据")
            else:
                self.log_signal.emit(f"⚠️ relay 无新数据 (HTTP {r.status_code})")
        except Exception as ex:
            self.log_signal.emit(f"⚠️ 拉取真实数据失败: {ex}")

        # 2. 回退占位数据
        if os.path.isdir(placeholder):
            self.log_signal.emit("⚠️ 无真实数据 → 使用 metaworld 占位集训练 (验证管道用)")
            return placeholder, "metaworld 占位集", False
        self.log_signal.emit("❌ 无任何训练数据 (real 和 placeholder 都不存在)")
        return None, None, False

    def on_train(self, steps=None, batch_size=None, lr=None, data_source=None, policy="act", **kw):
        """🎛 模型训练入口 — 🐛 2026-08-08 老倪: 开头检查画布每模型训练开关 (关则跳过)
        ② 训练: 后台执行 (数据源智能选择 + lerobot_train)
        steps/batch_size/lr 来自节点逻辑可修改区 (node_logic.py) — None=配置模板默认。
        data_source: auto(画布switch决定) | orin(强制真实) | metaworld(占位集)
        policy: "act" | "smolvla_lew" (⚔️ 对比模板两训练节点各设一种, 默认 act)
        """
        # ☑ 画布训练开关检查: 总开关 + 该模型开关 (关 → 跳过)
        try:
            if not self._train_gate_state(policy=policy):
                self.log_signal.emit(f"⏭ 跳过 {policy} — 画布训练开关: 关 (双击开关节点可打开)")
                return True, f"{policy} 训练已跳过 (开关关)"
        except Exception:
            pass
        self._log("════ ② 训练 (lerobot_train) ════")

        def _work():
            root = self._repo_root()
            # ☑ 训练开关检查 (2026-08-05 老倪: checkbox 打勾=训练 / 不打=不训练 —
            #   开关节点放最前边, 关掉后整个训练环节跳过)
            if not self._train_gate_state():
                self.log_signal.emit("⏭ 训练开关未打勾 — 跳过训练 (双击 ☑ 训练开关节点可切换)")
                return True, "训练已跳过 (开关关闭)"
            # 🎯 2026-08-20 老倪: YOLO检测 — 感知前端独立训练 (ultralytics yolov8s, 数据/配置不走 lerobot)
            if policy == "yolo":
                return self._train_yolo_detector(steps=steps)
            # 🧮 2026-08-20 老倪: 状态空间模型 — 数据源强制仿真数据集
            if policy == "state_space":
                data_source = "ss_sim"
            data_root, source, real = self._ensure_training_data(data_source=data_source)
            if not data_root:
                return False, "无训练数据"
            self.log_signal.emit(f"📊 训练数据源: {source}" + (" · 真实产线数据" if real else ""))

            # 🔬 多策略: act=ACT / smolvla=SmolVLA 纯动作(无LEW) / smolvla_lew=SmolVLA+LeWorldModel
            #   / vla_touch=VLA-Touch 触觉增强控制器 (🖐 2026-08-05 老倪: 参考 VLA-Touch 项目,
            #   base VLA 冻结只训 Interpolant 控制器 — 4060 精简版)
            #   / left_right=双脑 (🧠 2026-08-10 老倪: left_right 工程标准训练, config_left_right.yaml)
            # 各用独立配置模板; ts_dir 前缀区分; 曲线落盘 reports/train_curve_<policy>.json
            if policy == "state_space":
                # 🧮 2026-08-20 老倪: 状态空间模型 — 仿真专家数据蒸馏 left_right 前馈 (39D/4D)
                cfg_path = os.path.join(root, "configs", "policies", "config_left_right.yaml")
                ts_dir = "state_space_" + time.strftime("%Y%m%d_%H%M%S")
                pname = "状态空间·仿真蒸馏"
                data_source = "ss_sim"   # 强制仿真数据集 (不存在自动生成)
            elif policy == "left_right":
                # 📁 2026-08-10 老倪: 配置规范位置 configs/policies/ (不再堆工程根, 根目录已有64个历史遗留)
                cfg_path = os.path.join(root, "configs", "policies", "config_left_right.yaml")
                ts_dir = "left_right_" + time.strftime("%Y%m%d_%H%M%S")
                pname = "LeftRight"
            elif policy == "smolvla_lew":
                cfg_path = os.path.join(root, "configs", "policies", "smolvla_lew", "config_smolvla_lew_metaworld.yaml")
                ts_dir = "smolvla_lew_" + time.strftime("%Y%m%d_%H%M%S")
                pname = "SmolVLA+LEW"
            elif policy == "smolvla":
                cfg_path = os.path.join(root, "configs", "policies", "smolvla", "config_smolvla_metaworld.yaml")
                ts_dir = "smolvla_" + time.strftime("%Y%m%d_%H%M%S")
                pname = "SmolVLA"
            elif policy == "vla_touch":
                # 🖐 VLA-Touch: 独立精简训练脚本 (Interpolant 触觉控制器, 不依赖 lerobot_train)
                cfg_path = None
                ts_dir = "vla_touch_" + time.strftime("%Y%m%d_%H%M%S")
                pname = "VLA-Touch"
            elif policy == "awe_zflow":
                # 🧿 AWE-zFlow: 独立精简训练脚本 (场景原生 + zFlow 三层潜空间世界模型)
                cfg_path = None
                ts_dir = "awe_zflow_" + time.strftime("%Y%m%d_%H%M%S")
                pname = "AWE-zFlow"
            else:
                cfg_path = os.path.join(root, "configs", "policies", "act", "config_act_metaworld.yaml")
                ts_dir = "act_" + time.strftime("%Y%m%d_%H%M%S")
                pname = "ACT"
            import re
            tmp_cfg = cfg_path
            if cfg_path is not None:
                try:
                    with open(cfg_path, encoding="utf-8") as f:
                        cfg_txt = f.read()
                    # 输出目录加时间戳, 避免重复训练时 FileExistsError
                    cfg_txt = re.sub(r"(output_dir:\s*).*", f"output_dir: outputs/train/{ts_dir}", cfg_txt, count=1)
                    cfg_txt = re.sub(r"(job_name:\s*).*", f"job_name: {ts_dir}", cfg_txt, count=1)
                    # 🐳 2026-08-08 容器训练: root 必须容器内路径 /app/data/... (挂载 -v root:/app)
                    cfg_txt = re.sub(r"(root:\s*).*", f"root: /app/{os.path.relpath(data_root, root)}", cfg_txt, count=1)
                    # 🆕 节点逻辑可修改区参数透传 (^ 行锚定防 n_obs_steps 误匹配)
                    if steps:
                        cfg_txt = re.sub(r"^steps:\s*.*", f"steps: {int(steps)}", cfg_txt, count=1, flags=re.M)
                    if batch_size:
                        cfg_txt = re.sub(r"^batch_size:\s*.*", f"batch_size: {int(batch_size)}", cfg_txt, count=1, flags=re.M)
                    if lr:
                        cfg_txt = re.sub(r"^\s*lr:\s*.*", f"  lr: {lr}", cfg_txt, count=1, flags=re.M)
                    over = f" · ✏️节点逻辑: steps={steps}" + (f" batch={batch_size}" if batch_size else "") + (f" lr={lr}" if lr else "")
                    self.log_signal.emit(f"⚙️ {pname} 训练配置已指向: {data_root} · 输出: outputs/train/{ts_dir}{over}")
                    tmp_cfg = os.path.join(root, f"config_{policy}_runtime.yaml")
                    with open(tmp_cfg, "w", encoding="utf-8") as f:
                        f.write(cfg_txt)
                except Exception as ex:
                    self.log_signal.emit(f"❌ 配置生成失败: {ex}")
                    tmp_cfg = cfg_path
            # 🧮 2026-08-20 静静: state_space 本地直训 — 上面的 root 被改成容器路径 /app/...,
            #   本机不存在 → 改回相对路径 (与 CLI 闭环一致, 数据在 data/datasets/ss_insert_lerobot)
            if policy == "state_space":
                try:
                    with open(tmp_cfg, encoding="utf-8") as f:
                        _t = f.read()
                    _t = re.sub(r"(root:\s*).*", f"root: {os.path.relpath(data_root, root)}", _t, count=1)
                    with open(tmp_cfg, "w", encoding="utf-8") as f:
                        f.write(_t)
                except Exception as ex:
                    self.log_signal.emit(f"❌ state_space root 修正失败: {ex}")

            # 📊 Scope 曲线管理 (2026-08-05 调整): 只重置当前 policy 自己的旧曲线,
            #   保留其他模型已完成曲线 — 三Model Zoo时 ACT 训完波形保留, SmolVLA 训练中可见
            #   (老倪: 现在smolvla训练, 为什么之前的act波形没有了 — 原实现清空全部文件)
            try:
                _own = os.path.join(root, "reports", f"train_curve_{policy}.json")
                if os.path.exists(_own):
                    os.remove(_own)
            except Exception:
                pass

            self.log_signal.emit(f"🚀 启动 {pname} 训练 ({steps or 300}步, 4060 CUDA)…")
            # 🐳 2026-08-08 老倪: Model Engine 容器化 — 远程 GPU 已连接则提交 Docker (zmax-train 镜像)
            # 🧮 2026-08-20 静静: state_space 除外 — 仿真蒸馏本地 CPU 直训 (lerobot-venv, 无 GPU 依赖)
            me = getattr(self, "_model_engine", None)
            if (me and getattr(me, "gpu_mode", "local") == "remote" and getattr(me, "remote_engine", None)
                    and policy != "state_space"):
                r = me.remote_engine
                import subprocess as _spr
                self.log_signal.emit(f"🐳 提交 {pname} 训练 → 远程容器 (Docker · {r['host']}) · Model Engine 容器化")
                try:
                    cfg_base = os.path.basename(cfg_path or "config_act_metaworld.yaml")
                    # 📁 2026-08-22 静静: config 已归 configs/policies/<type>/ — 远程 sed/--config_path 用相对路径
                    cfg_rel = os.path.relpath(cfg_path, root) if cfg_path else cfg_base
                    _odir = cfg_base.replace(".yaml", "") + "_$(date +%Y%m%d_%H%M%S)"
                    out = _spr.check_output(
                        f"sshpass -p '{r['pwd']}' ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 -o Port={r['port']} "
                        f"{r['user']}@{r['host']} "
                        f"'cd ~/zmax/external/lerobot-smolvla-lew && git pull -q 2>/dev/null; "
                        f"sed -i \"s|^  root: .*|  root: data/datasets/metaworld_peg|\" {cfg_rel} 2>/dev/null; "
                        f"sed -i \"s|^output_dir: .*|output_dir: outputs/train/{_odir}|\" {cfg_rel} 2>/dev/null; "
                        f"if ! docker images -q zmax-train:latest >/dev/null 2>&1; then "
                        f"nohup docker build -t zmax-train:latest . > /tmp/docker_build.log 2>&1 & echo BUILDING; "
                        f"else docker rm -f zmax_train 2>/dev/null; docker run -d --runtime nvidia --gpus all "
                        f"-v ~/zmax/external/lerobot-smolvla-lew:/app -w /app --name zmax_train "
                        f"zmax-train:latest python experiments/train/remote_train_entry.py --config_path {cfg_rel} "
                        f"> /tmp/remote_train.log 2>&1; echo RUNNING; fi'",
                        shell=True, timeout=40).decode().strip()
                    if "BUILDING" in out:
                        self.log_signal.emit(f"🐳 远程镜像构建中 (首次容器化) · 日志 /tmp/docker_build.log · 完成后重跑")
                    else:
                        self.log_signal.emit(f"🐳 远程容器训练已启动 ({pname} · {cfg_base}) · 日志 docker logs zmax_train")
                        # 🐛 2026-08-09 老倪: 远程训练日志实时拉流 — 每5s docker logs 增量, 数据加载/epoch/loss 全显示
                        try:
                            import threading as _thr
                            _rlog_seen = [0]  # 已读行数

                            def _rstream():
                                import time as _rt, subprocess as _rsp
                                while True:
                                    try:
                                        _o = _rsp.check_output(
                                            f"sshpass -p '{r['pwd']}' ssh -o StrictHostKeyChecking=no -o ConnectTimeout=8 "
                                            f"-o Port={r['port']} {r['user']}@{r['host']} "
                                            f"'docker ps -q --filter name=zmax_train | head -1; echo ---; "
                                            f"docker logs zmax_train 2>&1 | tail -n +{_rlog_seen[0] + 1}'",
                                            shell=True, timeout=20).decode(errors="replace")
                                        _parts = _o.split("---", 1)
                                        _alive = bool(_parts[0].strip())
                                        _new = _parts[1].strip() if len(_parts) > 1 else ""
                                        if _new:
                                            for _ln in _new.splitlines():
                                                if _ln.strip():
                                                    self.log_signal.emit(f"   📡 {_ln.strip()[:150]}")
                                            _rlog_seen[0] += len(_new.splitlines())
                                        if not _alive:
                                            # 容器退出 → 再拉一次最终日志再停
                                            try:
                                                _fin = _rsp.check_output(
                                                    f"sshpass -p '{r['pwd']}' ssh -o StrictHostKeyChecking=no -o ConnectTimeout=8 "
                                                    f"-o Port={r['port']} {r['user']}@{r['host']} "
                                                    f"'docker logs zmax_train 2>&1 | tail -n +{_rlog_seen[0] + 1}'",
                                                    shell=True, timeout=20).decode(errors="replace")
                                                for _ln in _fin.strip().splitlines():
                                                    if _ln.strip():
                                                        self.log_signal.emit(f"   📡 {_ln.strip()[:150]}")
                                            except Exception:
                                                pass
                                            self.log_signal.emit("   └ 📡 远程训练容器已退出 — 日志流停止")
                                            return
                                    except Exception:
                                        pass
                                    _rt.sleep(5)

                            _thr.Thread(target=_rstream, daemon=True).start()
                            self.log_signal.emit("   └ 📡 远程日志流已开启 (每5秒 docker logs 增量拉取) …")
                        except Exception:
                            pass
                    return True, f"{pname} 容器化远程提交"
                except Exception as ex:
                    self.log_signal.emit(f"❌ 远程容器提交失败 {str(ex)[:50]} — 回退本地训练")
            # 📊 Scope: 训练中实时落盘 loss 曲线 (2026-08-05 老倪: "训练都开始了, 为什么scope没有波形"
            #   — 原来训练结束才落盘; 改流式: 每行 loss 增量写 reports/train_curve_<policy>.json,
            #   Scope 打开时即可见实时波形)
            out_lines = []
            cur_dict = {}
            cur_ts = time.strftime("%Y%m%d_%H%M%S")
            import json as _json  # 闭包用

            def _line_hook(ln):
                """训练中实时: 每行完整打印 (2026-08-08 老倪: 不要简化, 详细终端信息 — 在监控)
                同时解析 loss 行 → 增量更新曲线 → 写盘 (Scope 可见实时波形)"""
                try:
                    ln_s = ln.rstrip()[:240]  # 完整行 (防超长刷屏仅截 240)
                    # 🆕 进度: "Training: X%" / "step:N" → Model Engine 进度条 (worker线程→signal→主线程)
                    try:
                        _m = re.search(r"Training:\s*(\d+)%", ln)
                        if _m:
                            self.progress_signal.emit(int(_m.group(1)))
                        else:
                            _m = re.search(r"step:(\d+)", ln)
                            if _m:
                                _step = int(_m.group(1))
                                _total = int(steps) if steps else 3000
                                self.progress_signal.emit(min(int(_step * 100 / _total), 100))
                    except Exception:
                        pass
                    pts = self._parse_loss_curve([ln], prefer_action=True)
                    if pts:
                        step, loss = pts[-1]
                        cur_dict[step] = loss
                        _flush_curve()
                        self.log_signal.emit(f"📈 {pname} {step}步 · loss {loss:.4f} · {ln_s}")
                    else:
                        self.log_signal.emit(ln_s)  # 非 loss 行也完整打印 (详细终端)
                except Exception:
                    self.log_signal.emit(ln.rstrip()[:160])

            def _flush_curve():
                try:
                    os.makedirs(os.path.join(root, "reports"), exist_ok=True)
                    with open(os.path.join(root, "reports", f"train_curve_{policy}.json"), "w", encoding="utf-8") as f:
                        _json.dump({"policy": policy, "name": pname, "ts": cur_ts,
                                    "curve": sorted(cur_dict.items()), "step_s": 0,
                                    "ckpt": f"outputs/train/{ts_dir}/checkpoints"}, f, ensure_ascii=False)
                except Exception:
                    pass

            if policy == "vla_touch":
                # 🖐 VLA-Touch: 独立精简训练脚本 (train_vla_touch.py) — 🐳 2026-08-08 强制容器
                cfg_in = None
                script_in = os.path.join("/app", "tools", "train_vla_touch.py")
                data_in = os.path.join("/app", os.path.relpath(data_root, root))
                cmd = ["sudo", "docker", "run", "--rm", "--gpus", "all",
                       "-v", f"{root}:/app", "-w", "/app",
                       "--entrypoint", "python", "zmax-std:1.0",
                       "-u", script_in,
                       "--steps", str(int(steps) if steps else 50),
                       "--data-root", data_in]
                if batch_size:
                    cmd += ["--batch", str(int(batch_size))]
                if lr:
                    cmd += ["--lr", str(lr)]
                rc = self._run_cmd(cmd, cwd=root, collect=out_lines,
                                   line_hook=lambda ln: _line_hook(ln))
            elif policy == "awe_zflow":
                # 🧿 AWE-zFlow: 独立精简训练脚本 (train_awe_zflow.py) — 🐳 2026-08-08 强制容器
                script_in = os.path.join("/app", "tools", "train_awe_zflow.py")
                data_in = os.path.join("/app", os.path.relpath(data_root, root))
                cmd = ["sudo", "docker", "run", "--rm", "--gpus", "all",
                       "-v", f"{root}:/app", "-w", "/app",
                       "--entrypoint", "python", "zmax-std:1.0",
                       "-u", script_in,
                       "--steps", str(int(steps) if steps else 50),
                       "--data-root", data_in]
                if batch_size:
                    cmd += ["--batch", str(int(batch_size))]
                if lr:
                    cmd += ["--lr", str(lr)]
                rc = self._run_cmd(cmd, cwd=root, collect=out_lines,
                                   line_hook=lambda ln: _line_hook(ln))
            elif policy == "state_space":
                # 🧮 2026-08-20 静静: 状态空间蒸馏 — 本地 CPU 直训 (lerobot-venv)
                #   GUI 原流程强制 docker (zmax-std:1.0) — 本容器无 docker/GPU → 15s 假完成
                #   改: 直接调 ~/zmax/venvs/lerobot-venv 的 lerobot_train (与 CLI 闭环一致, 3000步≈1分钟)
                py = os.path.expanduser("~/zmax/venvs/lerobot-venv/bin/python")
                if not os.path.exists(py):
                    self.log_signal.emit("❌ 本地 CPU 训练环境缺失 (~/zmax/venvs/lerobot-venv) — 参考 zmax-state-space-training 技能重建")
                    rc = 1
                else:
                    self.log_signal.emit("🧮 state_space 本地 CPU 直训 (lerobot-venv · 无 docker/GPU 依赖 · 3000步≈1分钟)")
                    cmd = [py, "-u", "-m", "lerobot.scripts.lerobot_train",
                           "--config_path", tmp_cfg]
                    rc = self._run_cmd(cmd, cwd=root, collect=out_lines,
                                       line_hook=lambda ln: _line_hook(ln))
            else:
                # 🐳 2026-08-08 老倪: 训练强制容器 (zmax-std:1.0 — 与远程容器环境一致)
                # 删除旧代码: 不再用本地 .venv 直接训练
                # 容器属性信息 → 终端显示 (在哪/镜像/GPU/挂载)
                self.log_signal.emit("🐳 容器启动: 本地 (WSL2 docker) · 镜像 zmax-std:1.0 (28GB · torch 2.11.0+cu128 · transformers 5.5.4)")
                self.log_signal.emit("   ├ GPU: --gpus all (RTX 4060 · NVIDIA Container Toolkit)")
                self.log_signal.emit(f"   ├ 挂载: {root} → /app (工程/数据/输出)")
                self.log_signal.emit("   ├ PYTHONPATH: /app/src · 工作目录: /app")
                self.log_signal.emit(f"   └ 训练: {pname} · 容器内执行 (lerobot_train)")
                # WSL2 用 --gpus all (NVIDIA Container Toolkit); 远程 Linux 用 --device 透传
                cfg_in = os.path.join("/app", os.path.basename(tmp_cfg)) if tmp_cfg else None
                cmd = ["sudo", "docker", "run", "--rm",
                       "--gpus", "all",
                       "-v", f"{root}:/app", "-w", "/app",
                       "-e", "PYTHONPATH=/app/src",  # 🐛 lerobot 源码在 /app/src (镜像 COPY)
                       "--entrypoint", "python", "zmax-std:1.0",
                       "-u", "-m", "lerobot.scripts.lerobot_train",
                       "--config_path", cfg_in]
                rc = self._run_cmd(cmd, cwd=root, collect=out_lines,
                                   line_hook=lambda ln: _line_hook(ln))
            self._train_curve = self._parse_loss_curve(out_lines)
            step_s = self._parse_step_s(out_lines)
            # 最终落盘 (训练结束后覆盖实时文件: 补全 step_s + 最终曲线)
            try:
                import json as _json
                os.makedirs(os.path.join(root, "reports"), exist_ok=True)
                with open(os.path.join(root, "reports", f"train_curve_{policy}.json"), "w", encoding="utf-8") as f:
                    _json.dump({"policy": policy, "name": pname, "ts": time.strftime("%Y%m%d_%H%M%S"),
                                "curve": self._train_curve, "step_s": step_s,
                                "ckpt": f"outputs/train/{ts_dir}/checkpoints"}, f, ensure_ascii=False)
                self.log_signal.emit(f"📈 {pname} 曲线已存: reports/train_curve_{policy}.json · 速度 {step_s:.1f} step/s" if step_s else f"📈 {pname} 曲线已存: reports/train_curve_{policy}.json")
            except Exception:
                pass
            try:
                os.remove(tmp_cfg)
            except Exception:
                pass
            # 🆕 训练结束 → 进度条 100% (成功) / 复位 0 (失败)
            try:
                self.progress_signal.emit(100 if rc == 0 else 0)
            except Exception:
                pass
            return (rc == 0), (f"{pname} 训练完成 · outputs/train/{ts_dir}/checkpoints/" if rc == 0
                               else f"{pname} 训练失败 (见上方日志)")

        # 🆕 训练启动 → 进度条复位 0%
        try:
            self.progress_signal.emit(0)
        except Exception:
            pass
        self._start_worker(_work, f"正在准备 {policy} 训练 (拉取数据源 + 启动训练)", stage="train")

    def _yolo_training_env(self, root):
        """YOLO 训练解释器: ①gui-venv311(带 ultralytics, 与视频流窗口「🚀训练YOLO」同源) ②lerobot-venv。
        都没有 → (None, 原因), 显式报错不静默失败。"""
        cands = [os.path.join(root, "gui-venv311", "bin", "python"),
                 os.path.expanduser("~/zmax/venvs/lerobot-venv/bin/python")]
        tried = []
        for py in cands:
            if not os.path.exists(py):
                tried.append(f"{py} (不存在)")
                continue
            if os.system(f"{py} -c 'import ultralytics' >/dev/null 2>&1") != 0:
                tried.append(f"{py} (无 ultralytics)")
                continue
            return py, ""
        return None, "无可用解释器 → " + " · ".join(tried)

    def _train_yolo_detector(self, steps=None):
        """🎯 YOLO检测训练 (ultralytics) — 感知前端, 独立于 lerobot 策略训练

        数据二选一 (2026-09-17 老倪:「标号的数据在哪里? 怎么组织 yolo 训练」):
          · 真机标注 data/datasets/yolo_annot/dataset —— 视频流窗口「✏️标定模式」产出的正路 (现场唯一真数据)
            走 tools/yolo_annot_train.py: --base auto(=拿现有仿真权重做域适应微调, 因为仿真权重在真机 0 检出) imgsz 640
          · 仿真自动标注 data/datasets/yolo_peg —— gen_yolo_data.py 生成 (3类 hand/peg/hole)
            走 src/lerobot/policies/yolo_3d/train_yolo.py imgsz 480
        有真机标注数据时**默认用真机数据**; 想指定: 环境变量 SS_YOLO_DATA=<数据集目录>。
        ⚠️ 数据脚本/口径变了必须改这里, 别处不许另起一套。
        """
        root = self._repo_root()
        epochs = int(steps) if steps else 50
        self.log_signal.emit("════ 🎯 YOLO检测训练 ════")
        py, why = self._yolo_training_env(root)
        if py is None:
            return False, f"YOLO检测 训练失败: {why} (gui-venv311 里 pip install ultralytics 后重试)"
        real_dir = os.path.join(root, "data", "datasets", "yolo_annot", "dataset")
        sim_dir = os.path.join(root, "data", "datasets", "yolo_peg")
        want = os.environ.get("SS_YOLO_DATA", "").strip()
        if want:
            data_dir, src_tag = want, "SS_YOLO_DATA 指定"
        elif os.path.exists(os.path.join(real_dir, "data.yaml")):
            data_dir, src_tag = real_dir, "真机标注 (视频流窗口标定模式产出)"
        else:
            data_dir, src_tag = sim_dir, "仿真自动标注"
        if not os.path.exists(os.path.join(data_dir, "data.yaml")):
            return False, (f"YOLO检测 训练失败: 数据缺失 {data_dir}/data.yaml — "
                           "真机数据请先去视频流窗口点「📦 构建数据集」; "
                           "仿真数据先跑 gen_yolo_data.py --eps 200 --out data/datasets/yolo_peg")
        is_real = os.path.abspath(data_dir).startswith(os.path.abspath(os.path.join(root, "data", "datasets", "yolo_annot")))
        ts = time.strftime("%Y%m%d_%H%M%S")
        if is_real:
            script = os.path.join(root, "tools", "yolo_annot_train.py")
            out_hint = f"outputs/yolo_annot/engine_{ts}"
            cmd = [py, "-u", script, "--data", data_dir, "--root", os.path.dirname(data_dir),
                   "--epochs", str(epochs), "--imgsz", "640", "--base", "auto",
                   "--name", f"engine_{ts}"]
        else:
            script = os.path.join(root, "src", "lerobot", "policies", "yolo_3d", "train_yolo.py")
            out_hint = f"outputs/yolo_peg/run_{ts}"
            has_cuda = os.system(f"{py} -c 'import torch,sys; sys.exit(0 if torch.cuda.is_available() else 1)'"
                                 " >/dev/null 2>&1") == 0
            cmd = [py, "-u", script, "--data", data_dir, "--epochs", str(epochs),
                   "--imgsz", "480", "--device", "0" if has_cuda else "cpu", "--name", f"run_{ts}"]
        try:
            shown = os.path.relpath(py, root)
        except ValueError:
            shown = py
        self.log_signal.emit(f"📊 数据源: {src_tag} → {os.path.relpath(data_dir, root)} · "
                             f"解释器 {shown} · {epochs} epoch · 权重 {out_hint}")
        self.log_signal.emit(f"🚀 YOLO检测 训练启动 ({os.path.basename(script)})...")
        rc = self._run_cmd(cmd, cwd=root)
        if rc == 0:
            self.log_signal.emit(f"✅ YOLO检测 训练完成: {out_hint}")
            return True, f"YOLO检测 训练完成 · {out_hint}"
        return False, "YOLO检测 训练失败 (见上方日志)"

    @staticmethod
    def _parse_step_s(lines):
        """训练日志行 → 平均 step/s (tqdm 进度条 "12.68step/s" 或 "it/s" 格式)"""
        import re
        vals = []
        pat = re.compile(r"([\d.]+)\s*(?:step/s|it/s)")
        for ln in lines:
            for m in pat.finditer(ln):
                try:
                    vals.append(float(m.group(1)))
                except ValueError:
                    pass
        return sum(vals) / len(vals) if vals else 0.0

    def on_integrate(self, **kw):
        """③ 集成: 后台执行 (打包 checkpoint → 上传 ECS)"""
        self._log("════ ③ 集成 (checkpoint → ECS 中转) ════")

        def _work():
            root = self._repo_root()
            rc = self._run_cmd([_resolve_python(), os.path.join(root, "tools", "cicd_deploy.py"), "push"],
                               cwd=root)
            return (rc == 0), ("部署包已上传 ECS, 可进入部署" if rc == 0 else "集成失败 (见上方日志)")

        self._start_worker(_work, "正在打包并上传 ECS", stage="integrate")

    def on_deploy(self, **kw):
        """⑤ 部署: 后台执行 (ECS 状态检查)"""
        self._log("════ ⑤ 部署 (ECS 状态检查) ════")

        def _work():
            root = self._repo_root()
            rc = self._run_cmd([_resolve_python(), os.path.join(root, "tools", "cicd_deploy.py"), "status"],
                               cwd=root)
            return (rc == 0), ("部署状态已拉取 · 心跳正常" if rc == 0 else "部署状态检查失败")

        self._start_worker(_work, "正在查询部署状态", stage="deploy")

    def on_collect(self, timeout=8, fix_action=True, endpoint="https://datadrive.world/api/relay", **kw):
        """① 采集: 拉取 relay Orin 真实数据 → action 修复 → 落地

        timeout/fix_action/endpoint 来自节点逻辑可修改区 (node_logic.py)
        """
        self._log("════ ① 采集 (relay → 修复 action → 落地) ════")

        def _work():
            import requests as _rq
            import glob as _g
            root = self._repo_root()
            real_dir = os.path.join(root, "data", "closed_loop")
            # ── 全链路证据: 中转状态 + Orin 心跳 ──
            # nginx反代 → ECS:39053 zmax_relay.py
            try:
                r = _rq.get(f"{endpoint}/status", timeout=timeout)
                st = r.json() if r.status_code == 200 else {}
                pkgs = st.get("packages", 0)
                uptime = st.get("uptime", 0)
                self.log_signal.emit(f"📡 中转 {endpoint}/status → 在线{uptime}s · 队列包数: {pkgs}")
            except Exception as ex:
                pkgs = 0
                self.log_signal.emit(f"⚠️ 中转状态查询失败: {ex}")
            try:
                r = _rq.get(f"{endpoint}/orin/status", timeout=timeout)
                o = r.json() if r.status_code == 200 else {}
                if o.get("online"):
                    self.log_signal.emit(f"🤖 Orin 在线 · 模型{o.get('model')} · 心跳 {o.get('last_seen')} · 推理{o.get('infer_count')}次"
                                         + (f" · {o.get('last_infer_ms')}ms" if o.get("last_infer_ms") else ""))
                else:
                    self.log_signal.emit("🤖 Orin 未上报心跳 (离线)")
            except Exception as ex:
                self.log_signal.emit(f"⚠️ Orin 状态查询失败: {ex}")
            if pkgs <= 0:
                # 无新包: 给出最近落地包证据 (时间/来源/帧数), 说明队列已清空
                pkgs_files = sorted(_g.glob(os.path.join(real_dir, "*.json")), key=os.path.getmtime, reverse=True)
                if pkgs_files:
                    last = pkgs_files[0]
                    try:
                        ld = json.load(open(last, encoding="utf-8"))
                        lm = ld.get("meta", {})
                        nf = len(ld.get("frames", []))
                        self.log_signal.emit(f"📦 最近落地包: {os.path.basename(last)} · 来源{lm.get('source','?')} · {nf}帧"
                                             f" · {lm.get('n_joint','?')}D/{lm.get('n_action','?')}D" if nf else f"📦 最近落地包: {os.path.basename(last)}")
                    except Exception:
                        self.log_signal.emit(f"📦 最近落地包: {os.path.basename(last)}")
                else:
                    self.log_signal.emit("📦 本地无落地包 — 需小芳采集上传 (Orin→Mac:8769→ECS relay)")
                return True, "中转队列无新包 (已全部落地) · 证据见日志"
            r = _rq.get(f"{endpoint}/latest", timeout=timeout + 7)
            if r.status_code != 200:
                return False, "拉取失败"
            pkg = r.json()
            frames = pkg.get("frames", [])
            if not frames:
                return False, "包无 frames"
            meta = pkg.get("meta", {})
            self.log_signal.emit(f"📥 拉取 {endpoint}/latest → 来源{meta.get('source','?')} · {len(frames)}帧"
                                 f" · n_joint={meta.get('n_joint','?')} · n_action={meta.get('n_action','?')}"
                                 f" · fps={meta.get('fps','?')} · 收到于{time.strftime('%H:%M:%S', time.localtime(meta.get('received_at', time.time()))) }")
            sys.path.insert(0, os.path.join(root, "tools"))
            n_fixed, fixed = 0, False
            if fix_action:
                from fix_orin_action import fix_frames
                n_fixed, fixed = fix_frames(frames)
                if fixed:
                    self.log_signal.emit(f"🛠 action 恒等修复: {n_fixed}帧 (action==state → 关节速度差分)")
            else:
                self.log_signal.emit("⚙️ 已按节点逻辑关闭 action 修复 (fix_action=False)")
            os.makedirs(real_dir, exist_ok=True)
            ts = time.strftime("%Y%m%d_%H%M%S")
            raw = os.path.join(real_dir, f"pkg_{ts}.json")
            with open(raw, "w", encoding="utf-8") as f:
                json.dump(pkg, f, ensure_ascii=False, indent=2)
            extra = f" · action恒等已修复({n_fixed}帧)" if fixed else ""
            return True, f"已落地 {len(frames)}帧 → {os.path.basename(raw)}{extra}"

        self._start_worker(_work, "正在拉取 Orin 真实数据", stage="collect")

    def on_infer_video(self, policy=None, **kw):
        """🎮 仿真推理对比 (2026-08-05 老倪): 多模型 rollout 视频 多窗口同步播放
        数据源: reports/rollout_<policy>/ (tools/rollout_video.py 生成, 无则自动生成)
        policy=None → 全模型 (模板: 3 模型三对比 / 5 模型Model Zoo自动探测);
        policy='act' → 单模型视频节点 (🎮 仿真视频 · ACT)
        auto=True (模板参数): 训练完自动触发 — 先后台生成 rollout, 完成后弹窗"""
        try:
            from simulink_scope import InferenceVideoDialog
        except ImportError as ex:
            self._log(f"❌ 缺少 simulink_scope.InferenceVideoDialog: {ex}")
            return
        # 单模型视频节点 → 自动升级为全Model Zoo (2026-08-06 老倪: 5 个要同时一起打开做对比,
        #   只开单个没意义); 画布有五模型 → 全开 5 个, 七模型(MLP/专家) → 全开 7 个
        names = " ".join(n.get("name", "") for n in self.nodes)
        # 🧮 状态空间画布: 操作视频 = MLP 同构策略 (2026-08-18 老倪: 前馈加速器=左脑MLP;
        #   容器无 .venv/torch/权重 → rollout 生成必失败 → 直接播放现成 MLP 视频, 不再走生成)
        if any(n.get("params", {}).get("state_space") for n in self.nodes):
            self.play_mlp_rollout()
            return
        if "MLP" in names or "专家" in names:
            policies = InferenceVideoDialog.POLICIES_7
        elif "VLA-Touch" in names or "AWE" in names:
            policies = InferenceVideoDialog.POLICIES_5
        else:
            policies = InferenceVideoDialog.POLICIES
        if policy:
            # 若单模型不在全模型列表 (异常), 退回单模型; 正常都在 → 全开对比
            if not any(p == policy for p, _, _ in policies):
                policies = [(policy, self._policy_display(policy), self._policy_color(policy))]
        root = self._repo_root()
        import glob as _glob
        # 多候选目录: rollout_final_<p> > rollout_peg_<p> > rollout_<p> (2026-08-06 同步昨晚产物)
        # (2026-08-07: expert_mlp/expert_policy 现成成功视频在 rollout_mlp/rollout_expert_full —
        #  触发前检查漏了映射 → 误判无帧 → 重新生成失败 → 视频没了!)
        _dm = {"expert_mlp": ("rollout_mlp", "rollout_final_expert_mlp", "rollout_expert_mlp"),
               "expert_policy": ("rollout_expert_full", "rollout_expert", "rollout_final_expert_policy")}
        have = all(any(_glob.glob(os.path.join(root, "reports", cand, "frame_*.png"))
                       for cand in (_dm.get(p, (f"rollout_final_{p}", f"rollout_peg_{p}", f"rollout_{p}"))))
                   for p, _, _ in policies)
        if not have:
            self._log(f"🎥 推理对比: 生成 {len(policies)} 模型 rollout 视频 (peg-insert, corner2↺90°, 各 60 帧)…")
            # 🐛 2026-08-06 老倪: "视频非得第二次双击才能打开" — 原 _qmsg_info 是
            # exec_ 模态, WSLg 下弹窗不可见 → 主线程阻塞 → 用户重复点击/按键才解除,
            # 看似第二次双击才打开; 改非模态: 对话框自身 lbl_note 会显示"生成中",
            # 不再阻塞主线程, 第一次双击立即出现窗口
            try:
                self._show_bubble(self.rect().center(),
                                  f"🎮 正在生成 {len(policies)} 模型仿真 rollout 对比视频 (metaworld 环境, 非 Orin 真机; 各 60 帧, 约 1-2 分钟)…\n"
                                  "生成完成自动播放对比", 5000)
            except Exception:
                pass
        dlg = InferenceVideoDialog(self, policies=policies)
        self._show_nonmodal(dlg)  # 非模态, 2026-08-05 防卡死

    @staticmethod
    def _policy_display(policy):
        """policy → 显示名 (act→ACT / smolvla→SmolVLA / smolvla_lew→SmolVLA+LEW / vla_touch→VLA-Touch / awe_zflow→AWE / expert_mlp→MLP蒸馏 / expert_policy→官方专家)"""
        return {"act": "ACT", "smolvla": "SmolVLA", "smolvla_lew": "SmolVLA+LEW",
                "vla_touch": "VLA-Touch", "awe_zflow": "AWE",
                "expert_mlp": "MLP 蒸馏", "expert_policy": "官方专家"}.get(policy, policy)

    @staticmethod
    def _policy_color(policy):
        """policy → 主题色"""
        return {"act": "#58a6ff", "smolvla": "#d29922", "smolvla_lew": "#a371f7",
                "vla_touch": "#6a2d8f", "awe_zflow": "#8f2d4d",
                "expert_mlp": "#2d6a8f", "expert_policy": "#8f8a3d"}.get(policy, "#58a6ff")

    def on_pdf_report(self, **kw):
        """📄 PDF 技术选型报告 (2026-08-05 老倪): Model Zoo实验 → 11 章专业报告
        数据: 画布 flow (系统全貌) + reports/train_curve_*.json (训练结果)
              + reports/rollout_*/ (推理视频帧) → tools/generate_report.py"""
        self._log("📄 正在生成Model Zoo技术选型报告 (概况/分系统/接口/参数/架构/功能/性价比/优劣势)…")

        def _work():
            try:
                import subprocess
                root = self._repo_root()
                # 保存当前画布 flow → 临时 JSON (报告第2章 系统全貌)
                flow_json = os.path.join(root, "reports", "_flow_snapshot.json")
                try:
                    with open(flow_json, "w", encoding="utf-8") as f:
                        json.dump({"format": "zmax-simulink", "name": "Model Zoo",
                                   "nodes": self.nodes, "links": self.links}, f,
                                  ensure_ascii=False, indent=1)
                except Exception:
                    flow_json = None
                cmd = ["sudo", "docker", "run", "--rm",
                       "-v", f"{root}:/app", "-w", "/app", "-e", "PYTHONPATH=/app/src",
                       "--entrypoint", "python", "zmax-std:1.0",
                       "/app/tools/generate_report.py"]
                if flow_json:
                    cmd += ["--flow", flow_json]
                r = subprocess.run(cmd, capture_output=True, text=True,
                                   timeout=300, cwd=root)
                out = (r.stdout or "").strip().splitlines()
                last = out[-1] if out else "?"
                if r.returncode == 0 and os.path.exists(os.path.join(root, "reports")):
                    import glob as _g
                    # 🐛 2026-08-10 老倪: 文件名是 五模型对比技术选型报告_*.pdf (旧模式 Model Zoo 不匹配)
                    pdfs = sorted(_g.glob(os.path.join(root, "reports", "五模型对比技术选型报告_*.pdf")),
                                  key=os.path.getmtime)
                    if pdfs:
                        return True, f"📄 报告已生成: {os.path.basename(pdfs[-1])}"
                    return True, f"📄 报告已生成 (reports/ 下, 输出: {last})"
                return False, f"PDF 生成失败: {last}"
            except Exception as ex:
                return False, f"PDF 生成失败: {ex}"

        self._start_worker(_work, "正在生成 PDF 技术选型报告…", stage="report")

    def on_insert_video(self, force=False, **kw):
        """▶ 插拔演示视频 (2026-08-10 双脑+状态机): 后台跑 gen_insert_video.py
        → reports/insert_success_demo.mp4 → 自动发飞书 dataworld 群
        🐛 2026-08-10 老倪"视频早就生成好了怎么还要等" — 已存在直接打开, 不重新生成
        🐛 2026-08-12 老倪: force=True 强制重新生成 (训练完成自动触发, 用新模型覆盖旧视频)"""
        root = self._repo_root()
        mp4 = os.path.join(root, "reports", "insert_success_demo.mp4")
        # 🎯 2026-09-09 (老倪: L4 档要有被干扰的外力操作 90° 渲染): 档位=L4 → 演示入口,
        #   生成 L4 演示全链视频 (来料转台把光模块水平旋转90° → 夹爪绕z回正抓取 → 光耦合 η),
        #   覆盖 ss_episode_latest.mp4; L2/L3 档保持原插拔演示视频 (原逻辑不回退)
        _cap_l4 = str(getattr(self, "_cap_level", "") or "").upper() in ("L4", "L4D")
        if _cap_l4:
            mp4 = os.path.join(root, "reports", "ss_episode_latest.mp4")
            if os.path.exists(mp4) and os.path.getsize(mp4) > 0 and not force:
                self._log(f"🎬 L4 演示视频已存在 ({os.path.getsize(mp4)//1024}KB: 转台90°干扰+夹爪绕z回正"
                          f"+光耦合η, 直接打开)")
                self._open_video_for_user(mp4)
                self._send_video_to_feishu_async(mp4)
                return
            self._log("▶ L4 演示全链生成中 (来料转台 90° 外力干扰 → 夹爪绕z姿态适配抓取 → 回正 "
                      "→ 对接 → AOI → 光耦合精密操作 η 收敛, 约 1-2 分钟)…")

            def _work_l4():
                import subprocess as _sp
                root = self._repo_root()
                py = _resolve_python()   # 🐛 打包环境禁 venv 硬编码路径
                if not os.path.exists(py):
                    return False, "缺少 gui-venv311 (视频渲染环境)"
                r = _sp.run([py, os.path.join(root, "tools", "gen_l4_demo_video.py"),
                             "--also-latest"], capture_output=True, text=True, timeout=1200,
                            cwd=os.path.join(root, "tools"), env={**os.environ, "MUJOCO_GL": (os.environ.get("MUJOCO_GL") or ("cgl" if sys.platform == "darwin" else "wgl" if sys.platform == "win32" else "egl"))})
                out = (r.stdout or "").strip().splitlines()
                last = out[-1] if out else "?"
                mp4 = os.path.join(root, "reports", "ss_episode_latest.mp4")
                if r.returncode == 0 and os.path.exists(mp4):
                    self._send_video_to_feishu_async(mp4)
                    if not force:
                        try:
                            self._open_video_for_user(mp4)
                        except Exception as _ex:
                            self._log(f"🎬 L4 演示视频已生成 (自动打开失败: {str(_ex)[:50]})")
                    else:
                        self._log("🎬 L4 演示视频已生成 (后台) — 双击 ▶ 生成插拔视频 节点秒开")
                    return True, f"🎬 L4 演示视频已生成: reports/ss_episode_latest.mp4"
                return False, f"L4 演示视频生成失败: {last}"

            self._start_worker(_work_l4, "正在生成 L4 演示全链视频…", stage="insert_video")
            return
        # 🐛 2026-08-26: exe 版打包的视频名是 mlp_insert_success_final.mp4 (不是 insert_success_demo)
        # 优先找 exe 内置视频 (frozen _MEIPASS/reports/), 再找源码 reports/
        if getattr(sys, "frozen", False):
            for _cand in ["mlp_insert_success_final.mp4", "mlp_best_final.mp4", "mlp_insert_rot180.mp4"]:
                _p = os.path.join(root, "reports", _cand)
                if os.path.exists(_p) and os.path.getsize(_p) > 0:
                    mp4 = _p
                    break
        if os.path.exists(mp4) and os.path.getsize(mp4) > 0 and not force:
            # 🐛 2026-08-12 老倪: 防重复弹出 — 双击重复触发/多次点击会弹好几个播放器
            import time as _t
            now = _t.time()
            if getattr(self, "_last_video_pop", 0) and now - self._last_video_pop < 15:
                self._log("🎬 视频已弹出 (15秒内防重复)")
                return
            self._last_video_pop = now
            self._log(f"🎬 视频已存在 ({os.path.getsize(mp4)//1024}KB, 直接打开, 不重新生成)")
            self._open_video_for_user(mp4)
            self._send_video_to_feishu_async(mp4)
            return
        self._log("▶ 正在生成双脑插拔演示视频 (seed1 完整插拔流程, 约1-2分钟)…")

        def _work():
            import subprocess as _sp
            root = self._repo_root()
            py = os.path.join(root, ".venv", "bin", "python")
            # 🐛 2026-08-26: exe 版 (frozen) 无 .venv/GPU → 无法本地生成视频
            if getattr(sys, "frozen", False):
                return False, "exe 版无法本地生成视频 (需 .venv + GPU 渲染环境) — 请在 4060/ECS 生成 reports/*MLP*.mp4 后放回"
            if not os.path.exists(py):
                return False, "缺少 .venv/bin/python (视频生成需本地 GPU 渲染环境)"
            r = _sp.run([py, os.path.join(root, "tools", "gen_insert_video.py")],
                        capture_output=True, text=True, timeout=600, cwd=root)
            out = (r.stdout or "").strip().splitlines()
            last = out[-1] if out else "?"
            mp4 = os.path.join(root, "reports", "insert_success_demo.mp4")
            if r.returncode == 0 and os.path.exists(mp4):
                self._send_video_to_feishu_async(mp4)
                # 🐛 2026-08-12 老倪: force 模式 (训练完自动生成) 不自动弹播放器 —
                # 用户在训练监控中, 弹窗打扰; 点节点时秒开即可
                if not force:
                    try:
                        self._open_video_for_user(mp4)
                    except Exception as _ex:
                        self._log(f"🎬 视频已生成: reports/insert_success_demo.mp4 (自动打开失败: {str(_ex)[:50]})")
                else:
                    self._log("🎬 视频已生成 (后台) — 双击 ▶ 生成插拔视频 节点即可秒开")
                return True, f"🎬 视频已生成: reports/insert_success_demo.mp4"
            return False, f"视频生成失败: {last}"

        self._start_worker(_work, "正在生成插拔演示视频…", stage="insert_video")

    def _auto_train_report_pdf(self):
        """📄 训练完成自动发报告 PDF (2026-08-14 老倪: 在飞书等报告)
        等视频生成完(约5s) → 生成插拔方案 PDF → 发飞书"""
        if getattr(self, "_auto_pdf_busy", False):
            return
        self._auto_pdf_busy = True
        try:
            self.on_insert_report()
        finally:
            self._auto_pdf_busy = False

    def _open_video_for_user(self, mp4):
        """🎬 打开视频给老倪看: 复制到 Windows 可见 C 盘 → cmd start (cwd=/mnt/c/Windows)
        🐛 2026-08-12 老倪: explorer.exe 从 WSL 启动受 UNC cwd 影响静默失败 → 与项目其他
        文件打开一致走 cmd start + cwd 修正 (记忆: 文档/链接/文件全走 cmd start)"""
        import shutil as _sh, subprocess as _sp
        _pub = "/mnt/c/Users/Public/ZMAX_videos"
        os.makedirs(_pub, exist_ok=True)
        _dst = os.path.join(_pub, os.path.basename(mp4))
        _sh.copy2(mp4, _dst)
        _win = _dst.replace("/mnt/c/", "C:\\").replace("/", "\\")
        _sp.Popen(["cmd.exe", "/c", "start", "", _win], cwd="/mnt/c/Windows",
                  stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
        self._log(f"🎬 已打开: {_win} ({os.path.getsize(mp4)//1024}KB)")

    def on_insert_report(self, **kw):
        """📄 插拔方案PDF (2026-08-10 双脑+状态机): 视频帧 + 方案JSON → 6章报告 → 发飞书"""
        self._log("📄 正在生成双脑插拔方案PDF报告 (6章: 概况/架构/状态机/调优/对比/下一步)…")

        def _work():
            import subprocess as _sp
            root = self._repo_root()
            mp4 = os.path.join(root, "reports", "insert_success_demo.mp4")
            frame = os.path.join(root, "reports", "_insert_demo_frame.png")
            if os.path.exists(mp4):
                _sp.run(["ffmpeg", "-y", "-ss", "1.0", "-i", mp4, "-frames:v", "1", frame],
                        capture_output=True, text=True, timeout=60)
            # 🐛 2026-08-10: zmax-std 容器无 CJK 字体 → matplotlib 图中文方块;
            #   改用宿主 .venv (reportlab+matplotlib+Noto CJK 齐全, 与 rollout 视频同路径)
            py = os.path.join(root, ".venv", "bin", "python")
            if not os.path.exists(py):
                return False, "缺少 .venv/bin/python (报告生成需要本地环境)"
            r = _sp.run([py, os.path.join(root, "tools", "gen_insert_report.py"),
                         "--frame", frame],
                        capture_output=True, text=True, timeout=300, cwd=root)
            out = (r.stdout or "").strip().splitlines()
            last = out[-1] if out else "?"
            import glob as _g
            pdfs = sorted(_g.glob(os.path.join(root, "reports", "插拔方案报告_*.pdf")),
                          key=os.path.getmtime)
            if r.returncode == 0 and pdfs:
                self._send_pdf_to_feishu_async(pdfs[-1])
                return True, f"📄 报告已生成: {os.path.basename(pdfs[-1])}"
            return False, f"PDF 生成失败: {last}"

        self._start_worker(_work, "正在生成插拔方案PDF报告…", stage="insert_report")

    def on_infer(self, **kw):
        """⑥ 推理: 检查 Orin 推理状态 (infer_count / 延迟 / 心跳)"""
        self._log("════ ⑥ 推理 (Orin 状态检查) ════")
        def _work():
            import requests as _rq
            try:
                r = _rq.get("https://datadrive.world/api/relay/orin/status", timeout=6)
                if r.status_code != 200:
                    return False, "Orin 状态拉取失败"
                o = r.json()
                online = o.get("online", False)
                infer = o.get("infer_count", 0)
                ms = o.get("last_infer_ms")
                model = o.get("model", "?")
                msg = f"Orin {'●在线' if online else '○离线'} · 模型{model} · 推理{infer}次"
                if ms:
                    msg += f" · 最近{ms}ms"
                return online, msg
            except Exception as ex:
                return False, f"Orin 状态拉取失败: {ex}"

        self._start_worker(_work, "正在检查 Orin 推理状态", stage="infer")

    # ── 全流程自动流转 (CICD 面板 ▶ 按钮): 依次执行 6 环节 ──
    def _run_full_flow(self):
        """采集→训练→验证→集成→部署→推理 依次自动流转"""
        w = getattr(self, "_worker", None)
        if w is not None:
            # 🐛 2026-08-06: worker 终止竞态 → wait(300) 等正常收尾放行
            if w.isRunning() and not w.wait(300):
                self._log(self._busy_hint())
            return
        self._flow_queue = [self.on_collect, self.on_train, self.on_validate,
                            self.on_integrate, self.on_deploy, self.on_infer]
        self._flow_queue.pop(0)()

    def _busy_hint(self):
        """🔎 2026-08-06 老倪: 防重入详细提示 — 当前任务 + 已耗时 + 训练实时进度 + 剩余队列具体任务
        训练进度: 读 reports/train_curve_<policy>.json (训练中每 10 步落盘, curve 最后一条=最新 step/loss)"""
        bi = getattr(self, "_busy_info", None)
        if not bi:
            return "⏳ 上一个任务还在跑 (worker 运行中), 请稍候…"
        parts = [f"⏳ 正在运行「{bi['name']}」已 {int(time.time() - bi['start'])}s"]
        # 训练实时进度 (若当前任务带 policy)
        pol = bi.get("policy")
        if pol:
            try:
                import json as _j
                cf = os.path.join(self._repo_root(), "reports", f"train_curve_{pol}.json")
                if os.path.exists(cf):
                    d = _j.load(open(cf, encoding="utf-8"))
                    cur = d.get("curve") or []
                    if cur:
                        step, loss = cur[-1]
                        parts.append(f"训练 {step}/{bi.get('total_steps', '?')} 步 · loss {loss:.4f}")
            except Exception:
                pass
        # 剩余队列具体任务
        rem = list(getattr(self, "_flow_names", None) or [])[1:]
        if rem:
            parts.append("剩余: " + " → ".join(rem[:4]) + ("…" if len(rem) > 4 else ""))
        parts.append("(日志区可看到 📈 进度)")
        return " · ".join(parts)

    def _send_report_to_feishu_async(self, summary):
        """📤 PDF 报告自动发飞书 dataworld 群 (2026-08-06 老倪)
        后台线程: 找最新 PDF → 上传 → 发文件消息 → 发文本摘要; 失败仅日志, 不影响主流程"""
        import threading
        threading.Thread(target=self._send_report_to_feishu_work, args=(summary,),
                         daemon=True).start()

    def _send_report_to_feishu_work(self, summary):
        """(后台线程) 飞书上传 PDF + 发消息到 dataworld 群"""
        try:
            import json as _j, glob as _g, urllib.request as _ur, os as _os
            root = self._repo_root()
            # 🐛 2026-08-10 老倪: 文件名是 五模型对比技术选型报告_*.pdf (旧模式 Model Zoo 不匹配 → 未找到)
            pdfs = sorted(_g.glob(_os.path.join(root, "reports", "五模型对比技术选型报告_*.pdf")),
                          key=_os.path.getmtime)
            if not pdfs:
                self._safe_log("⚠️ 飞书发送: 未找到 PDF 报告文件")
                return
            pdf = pdfs[-1]
            # 凭据: ~/.hermes/.env (FEISHU_APP_ID/SECRET)
            env = {}
            env_path = _os.path.expanduser("~/.hermes/.env")
            if _os.path.exists(env_path):
                for line in open(env_path, encoding="utf-8"):
                    line = line.strip()
                    if "=" in line and not line.startswith("#"):
                        k, v = line.split("=", 1)
                        env[k] = v
            app_id = env.get("FEISHU_APP_ID", "")
            app_secret = env.get("FEISHU_APP_SECRET", "")
            chat_id = env.get("FEISHU_REPORT_CHAT_ID", "oc_c0b4048546145c5c581ddd1a9e8f565d")
            if not app_id or not app_secret:
                self._safe_log("⚠️ 飞书发送: .env 无 FEISHU_APP_ID/SECRET")
                return

            def _post(url, data, headers=None):
                req = _ur.Request(url, data=_j.dumps(data).encode(),
                                  headers={"Content-Type": "application/json", **(headers or {})})
                return _j.loads(_ur.urlopen(req, timeout=15).read())

            r = _post("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
                      {"app_id": app_id, "app_secret": app_secret})
            tok = r.get("tenant_access_token")
            if not tok:
                self._safe_log("⚠️ 飞书发送: token 获取失败")
                return
            H = {"Authorization": "Bearer " + tok}
            # 上传 PDF
            boundary = "----zmaxreport"
            with open(pdf, "rb") as f:
                content = f.read()
            body = (("--" + boundary + "\r\n"
                     "Content-Disposition: form-data; name=\"file_type\"\r\n\r\npdf\r\n" +
                     "--" + boundary + "\r\n"
                     "Content-Disposition: form-data; name=\"file_name\"\r\n\r\n" +
                     _os.path.basename(pdf) + "\r\n" +
                     "--" + boundary + "\r\n"
                     "Content-Disposition: form-data; name=\"file\"; filename=\"" +
                     _os.path.basename(pdf) + "\"\r\n"
                     "Content-Type: application/pdf\r\n\r\n").encode() + content + (
                     "\r\n--" + boundary + "--\r\n").encode())
            req = _ur.Request("https://open.feishu.cn/open-apis/im/v1/files", data=body,
                              headers={**H, "Content-Type": "multipart/form-data; boundary=" + boundary})
            r2 = _j.loads(_ur.urlopen(req, timeout=30).read())
            file_key = r2.get("data", {}).get("file_key")
            if not file_key:
                self._safe_log(f"⚠️ 飞书发送: 上传失败 {r2.get('msg', '')}")
                return
            # 发文件消息
            r3 = _post("https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                       {"receive_id": chat_id, "msg_type": "file",
                        "content": _j.dumps({"file_key": file_key})}, H)
            # 发文本摘要 (报告标题 + 生成信息)
            title = _os.path.basename(pdf).replace("_", " ").replace(".pdf", "")
            txt = f"📄 Z-MAX 五模型技术选型报告已生成\n{title}\n{summary}"
            _post("https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                  {"receive_id": chat_id, "msg_type": "text",
                   "content": _j.dumps({"text": txt})}, H)
            self._safe_log(f"✅ 报告已发送到飞书 dataworld 群 · {_os.path.basename(pdf)}")
        except Exception as ex:
            self._safe_log(f"⚠️ 飞书发送失败: {ex}")

    # ── 📤 通用飞书文件发送 (2026-08-10: 双脑插拔 视频/PDF 复用) ──
    def _feishu_send_text_async(self, text):
        """📤 飞书文本消息 (2026-08-12 老倪: 推理/训练报告): 后台线程发 text 消息到 dataworld 群"""
        import threading

        def _work():
            try:
                import json as _j, urllib.request as _ur, os as _os
                env = {}
                env_path = _os.path.expanduser("~/.hermes/.env")
                if _os.path.exists(env_path):
                    for line in open(env_path, encoding="utf-8"):
                        line = line.strip()
                        if "=" in line and not line.startswith("#"):
                            k, v = line.split("=", 1)
                            env[k] = v
                app_id = env.get("FEISHU_APP_ID", "")
                app_secret = env.get("FEISHU_APP_SECRET", "")
                chat_id = env.get("FEISHU_REPORT_CHAT_ID", "oc_c0b4048546145c5c581ddd1a9e8f565d")
                if not app_id or not app_secret:
                    self._safe_log("⚠️ 飞书报告: .env 无 FEISHU_APP_ID/SECRET")
                    return

                def _post(url, data, headers=None):
                    req = _ur.Request(url, data=_j.dumps(data).encode(),
                                      headers={"Content-Type": "application/json", **(headers or {})})
                    return _j.loads(_ur.urlopen(req, timeout=15).read())

                r = _post("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
                          {"app_id": app_id, "app_secret": app_secret})
                tok = r.get("tenant_access_token")
                if not tok:
                    self._safe_log("⚠️ 飞书报告: token 获取失败")
                    return
                H = {"Authorization": "Bearer " + tok}
                _post("https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                      {"receive_id": chat_id, "msg_type": "text",
                       "content": _j.dumps({"text": text})}, H)
                self._safe_log("📤 飞书报告已发送")
            except Exception as ex:
                self._safe_log(f"⚠️ 飞书报告失败: {ex}")

        threading.Thread(target=_work, daemon=True).start()

    def _feishu_send_file_work(self, path, ftype, txt):
        """后台线程: 飞书上传文件 (mp4/pdf) + 发文件消息 + 发文本摘要; 失败仅日志, 不影响主流程"""
        try:
            import json as _j, urllib.request as _ur, os as _os
            env = {}
            env_path = _os.path.expanduser("~/.hermes/.env")
            if _os.path.exists(env_path):
                for line in open(env_path, encoding="utf-8"):
                    line = line.strip()
                    if "=" in line and not line.startswith("#"):
                        k, v = line.split("=", 1)
                        env[k] = v
            app_id = env.get("FEISHU_APP_ID", "")
            app_secret = env.get("FEISHU_APP_SECRET", "")
            chat_id = env.get("FEISHU_REPORT_CHAT_ID", "oc_c0b4048546145c5c581ddd1a9e8f565d")
            if not app_id or not app_secret:
                self._safe_log("⚠️ 飞书发送: .env 无 FEISHU_APP_ID/SECRET")
                return

            def _post(url, data, headers=None):
                req = _ur.Request(url, data=_j.dumps(data).encode(),
                                  headers={"Content-Type": "application/json", **(headers or {})})
                return _j.loads(_ur.urlopen(req, timeout=15).read())

            r = _post("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
                      {"app_id": app_id, "app_secret": app_secret})
            tok = r.get("tenant_access_token")
            if not tok:
                self._safe_log("⚠️ 飞书发送: token 获取失败")
                return
            H = {"Authorization": "Bearer " + tok}
            boundary = "----zmaxfile"
            with open(path, "rb") as f:
                content = f.read()
            body = (("--" + boundary + "\r\n"
                     "Content-Disposition: form-data; name=\"file_type\"\r\n\r\n" + ftype + "\r\n" +
                     "--" + boundary + "\r\n"
                     "Content-Disposition: form-data; name=\"file_name\"\r\n\r\n" +
                     _os.path.basename(path) + "\r\n" +
                     "--" + boundary + "\r\n"
                     "Content-Disposition: form-data; name=\"file\"; filename=\"" +
                     _os.path.basename(path) + "\"\r\n"
                     "Content-Type: application/octet-stream\r\n\r\n").encode() + content + (
                     "\r\n--" + boundary + "--\r\n").encode())
            req = _ur.Request("https://open.feishu.cn/open-apis/im/v1/files", data=body,
                              headers={**H, "Content-Type": "multipart/form-data; boundary=" + boundary})
            r2 = _j.loads(_ur.urlopen(req, timeout=60).read())
            file_key = r2.get("data", {}).get("file_key")
            if not file_key:
                self._safe_log(f"⚠️ 飞书发送: 上传失败 {r2.get('msg', '')}")
                return
            _post("https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                  {"receive_id": chat_id, "msg_type": "file",
                   "content": _j.dumps({"file_key": file_key})}, H)
            _post("https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                  {"receive_id": chat_id, "msg_type": "text",
                   "content": _j.dumps({"text": txt})}, H)
            self._safe_log(f"✅ 已发送到飞书 dataworld 群 · {_os.path.basename(path)}")
        except Exception as ex:
            self._safe_log(f"⚠️ 飞书发送失败: {ex}")

    def _send_video_to_feishu_async(self, path):
        import threading
        threading.Thread(target=self._feishu_send_file_work,
                         args=(path, "mp4",
                               "🎬 Z-MAX 双脑+状态机插拔演示视频已生成\n" + os.path.basename(path)),
                         daemon=True).start()

    def _send_pdf_to_feishu_async(self, path):
        import threading
        threading.Thread(target=self._feishu_send_file_work,
                         args=(path, "pdf",
                               "📄 Z-MAX 双脑+状态机插拔方案报告已生成\n" + os.path.basename(path)),
                         daemon=True).start()

    # ── 🏁 自动最终交付: rollout 视频 + 拼接对比 + PDF + 发飞书 (2026-08-06 老倪) ──
    def _auto_finalize(self):
        """训练全流程完成后自动触发 (ZMAX_AUTO_RUN=1): 后台线程跑 rollout+PDF+飞书"""
        self._log("🏁 七模型训练完成! 自动生成 🎮 仿真 rollout 评估视频 (metaworld 环境) + PDF 报告 → 发飞书 dataworld 群…")
        import threading
        threading.Thread(target=self._auto_finalize_work, daemon=True).start()

    def _auto_finalize_work(self):
        """(后台线程) ① rollout 5 模型 → ② 每模型 mp4 → ③ 3+2 对比拼接 → ④ PDF → ⑤ 发飞书"""
        try:
            import subprocess as _sp
            root = self._repo_root()
            # 🐳 2026-08-08 老倪: 评估/rollout 强制容器 (zmax-std)
            venv = "docker"  # placeholder — 用容器命令
            pols = [("act", "ACT"), ("smolvla", "SmolVLA"), ("smolvla_lew", "SmolVLA+LEW"),
                    ("vla_touch", "VLA-Touch"), ("awe_zflow", "AWE")]
            # 🎛 2026-08-09 老倪: 按训练开关过滤 rollout 模型 (只出训过的, 不白跑全量)
            try:
                zoo_sw = getattr(self, "_zoo_sw", {})
                on_pols = [p for p, _ in pols if zoo_sw.get(p) is not None and zoo_sw[p].isChecked()]
                if on_pols:
                    pols = [p for p in pols if p[0] in on_pols]
                    self._safe_log(f"🎛 自动交付: 仅训过的模型 {[p for p, _ in pols]}")
            except Exception:
                pass
            # ① rollout 5 模型 (60 帧, 同视频规格)
            for pol, _nm in pols:
                try:
                    r = _sp.run(["sudo", "docker", "run", "--rm", "--gpus", "all",
                                 "-v", f"{root}:/app", "-w", "/app", "-e", "PYTHONPATH=/app/src",
                                 "--entrypoint", "python", "zmax-std:1.0",
                                 "/app/tools/rollout_video.py",
                                 "--policy", pol, "--steps", "60",
                                 "--task", "peg-insert-side-v3", "--camera", "corner2",
                                 "--rotate-ccw", "--out", os.path.join("/app", "reports", f"rollout_final_{pol}")],
                                capture_output=True, text=True, timeout=600, cwd=root)
                    self._safe_log(f"🎥 {pol} rollout {'✅' if r.returncode == 0 else '❌'}"
                              + (f" · {(r.stdout or '').strip().splitlines()[-1][:60]}" if r.returncode == 0 and r.stdout else ""))
                except Exception as ex:
                    self._safe_log(f"🎥 {pol} rollout ❌ {ex}")
            # ② 每模型帧 → mp4
            mp4s = []
            for pol, _nm in pols:
                d = os.path.join(root, "reports", f"rollout_final_{pol}")
                out_mp4 = os.path.join(root, "reports", f"rollout_final_{pol}.mp4")
                if not os.path.isdir(d):
                    continue
                try:
                    _sp.run(["ffmpeg", "-y", "-framerate", "20", "-i",
                             os.path.join(d, "frame_%04d.png"), "-c:v", "libx264",
                             "-pix_fmt", "yuv420p", "-loglevel", "error", out_mp4],
                            capture_output=True, timeout=120)
                    if os.path.exists(out_mp4):
                        mp4s.append((pol, out_mp4))
                        self._safe_log(f"🎞 {pol} mp4 已生成")
                except Exception:
                    pass
            # ③ 拼接对比 (xstack: 5模型=3+2 / 1模型=单视频直接用)
            cmp_mp4 = os.path.join(root, "reports", f"Model Zoo_rollout_{time.strftime('%Y%m%d_%H%M%S')}.mp4")
            try:
                if len(mp4s) == 5:
                    fc = ("[0:v]scale=320:240[a0];[1:v]scale=320:240[a1];"
                          "[2:v]scale=320:240[a2];[3:v]scale=320:240[a3];"
                          "[4:v]scale=320:240[a4];"
                          "[a0][a1][a2]xstack=inputs=3:layout=0_0|w0_0|w0+w1_0[v0];"
                          "[a3][a4]xstack=inputs=2:layout=0_0|w0_0[v1];"
                          "[v0][v1]xstack=inputs=2:layout=0_0|0_h0[v]")
                    _sp.run(["ffmpeg", "-y"] +
                            sum([["-i", m] for _, m in mp4s], []) +
                            ["-filter_complex", fc, "-map", "[v]", "-c:v", "libx264",
                             "-pix_fmt", "yuv420p", "-loglevel", "error", cmp_mp4],
                            capture_output=True, timeout=180)
                    if os.path.exists(cmp_mp4):
                        self._safe_log(f"🎬 Model Zoo视频: {os.path.basename(cmp_mp4)}")
                elif len(mp4s) == 1:
                    # 🎬 2026-08-09 老倪: 单模型 (只训一个开关) → 直接用该 mp4 当对比视频
                    import shutil
                    shutil.copy(mp4s[0][1], cmp_mp4)
                    self._safe_log(f"🎬 Model Zoo视频: {os.path.basename(cmp_mp4)} (单模型)")
                else:
                    cmp_mp4 = None
            except Exception:
                cmp_mp4 = None
            # ④ PDF 报告
            try:
                _sp.run([venv, os.path.join(root, "tools", "generate_report.py")],
                        capture_output=True, text=True, timeout=300, cwd=root)
                self._safe_log("📄 PDF 报告已生成")
            except Exception as ex:
                self._safe_log(f"📄 PDF 生成失败: {ex}")
            # ⑤ 发飞书: 对比视频 + PDF (先视频后报告, 用户群里看)
            if cmp_mp4 and os.path.exists(cmp_mp4):
                self._send_file_to_feishu(cmp_mp4, "🎬 Z-MAX 五模型 rollout 对比视频",
                                          file_type="mp4")
            for pol, _nm in pols:
                m = os.path.join(root, "reports", f"rollout_final_{pol}.mp4")
                if os.path.exists(m):
                    self._send_file_to_feishu(m, f"🎥 {_nm} rollout 视频", file_type="mp4")
            # PDF (复用既有发送逻辑)
            self._send_report_to_feishu_work("Model Zoo技术选型报告")
            self._safe_log("✅ 自动交付完成: 视频 + PDF 已发飞书 dataworld 群")
        except Exception as ex:
            self._safe_log(f"⚠️ 自动交付失败: {ex}")

    def _send_file_to_feishu(self, path, text_msg, file_type="mp4"):
        """📤 通用飞书发文件 (mp4/pdf 等): 上传 → 发 file 消息 + 文本说明 (后台线程)"""
        import threading
        threading.Thread(target=self._send_file_to_feishu_work, args=(path, text_msg, file_type),
                         daemon=True).start()

    def _send_file_to_feishu_work(self, path, text_msg, file_type="mp4"):
        """(后台线程) 上传任意文件到飞书并发送到 dataworld 群"""
        try:
            import json as _j, urllib.request as _ur, os as _os
            if not _os.path.exists(path):
                self._safe_log(f"⚠️ 飞书发送: 文件不存在 {path}")
                return
            env = {}
            env_path = _os.path.expanduser("~/.hermes/.env")
            if _os.path.exists(env_path):
                for line in open(env_path, encoding="utf-8"):
                    line = line.strip()
                    if "=" in line and not line.startswith("#"):
                        k, v = line.split("=", 1)
                        env[k] = v
            app_id = env.get("FEISHU_APP_ID", "")
            app_secret = env.get("FEISHU_APP_SECRET", "")
            chat_id = env.get("FEISHU_REPORT_CHAT_ID", "oc_c0b4048546145c5c581ddd1a9e8f565d")
            if not app_id or not app_secret:
                self._safe_log("⚠️ 飞书发送: .env 无凭据")
                return

            def _post(url, data, headers=None):
                req = _ur.Request(url, data=_j.dumps(data).encode(),
                                  headers={"Content-Type": "application/json", **(headers or {})})
                return _j.loads(_ur.urlopen(req, timeout=15).read())

            r = _post("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
                      {"app_id": app_id, "app_secret": app_secret})
            tok = r.get("tenant_access_token")
            if not tok:
                self._safe_log("⚠️ 飞书发送: token 失败")
                return
            H = {"Authorization": "Bearer " + tok}
            boundary = "----zmaxfile"
            with open(path, "rb") as f:
                content = f.read()
            body = (("--" + boundary + "\r\n"
                     "Content-Disposition: form-data; name=\"file_type\"\r\n\r\n" + file_type + "\r\n" +
                     "--" + boundary + "\r\n"
                     "Content-Disposition: form-data; name=\"file_name\"\r\n\r\n" +
                     _os.path.basename(path) + "\r\n" +
                     "--" + boundary + "\r\n"
                     "Content-Disposition: form-data; name=\"file\"; filename=\"" +
                     _os.path.basename(path) + "\"\r\n"
                     "Content-Type: application/octet-stream\r\n\r\n").encode() + content + (
                     "\r\n--" + boundary + "--\r\n").encode())
            req = _ur.Request("https://open.feishu.cn/open-apis/im/v1/files", data=body,
                              headers={**H, "Content-Type": "multipart/form-data; boundary=" + boundary})
            r2 = _j.loads(_ur.urlopen(req, timeout=30).read())
            file_key = r2.get("data", {}).get("file_key")
            if not file_key:
                self._safe_log(f"⚠️ 飞书发送: 上传失败 {r2.get('msg', '')}")
                return
            _post("https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                  {"receive_id": chat_id, "msg_type": "file",
                   "content": _j.dumps({"file_key": file_key})}, H)
            _post("https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                  {"receive_id": chat_id, "msg_type": "text",
                   "content": _j.dumps({"text": text_msg + " · " + _os.path.basename(path)})}, H)
            self._safe_log(f"✅ 已发送到飞书 dataworld 群: {_os.path.basename(path)}")
        except Exception as ex:
            self._safe_log(f"⚠️ 飞书发送失败: {ex}")

    def _flow_next(self):
        """(worker 完成后) 执行下一个环节; 队列空 → 全流程结束, 恢复按钮"""
        if getattr(self, "_flow_queue", None):
            fn = self._flow_queue.pop(0)
            if getattr(self, "_flow_names", None):
                self._flow_names.pop(0)  # 🔎 同步队列名
            fn()
        else:
            # 2026-08-06 老倪: 流程结束 → 停流程时钟 (t 定格)
            fc = getattr(self, "_flow_clock", None)
            if fc is not None:
                fc.stop()
            # 2026-08-05 老倪: 全流程完成/终止后恢复运行按钮
            if getattr(self, "_worker", None) is None or not self._worker.isRunning():
                if not self._ar_playing():  # AR 双臂播放中: 运行按钮由 _ar_play_ui 唯一写
                    self.btn_run.setText("▶ 运行")
                    self.btn_run.setEnabled(True)
                self.btn_stop.setEnabled(False)
            # 🏁 全流程完成 → 自动最终交付 (2026-08-06 老倪: 要能插拔的视频 + PDF,
            #   且视频也发 dataworld 群; 仅 ZMAX_AUTO_RUN=1 自动模式触发, 手动运行不打扰)
            if os.environ.get("ZMAX_AUTO_RUN") == "1" and \
                    not getattr(self, "_auto_finalize_done", False):
                self._auto_finalize_done = True
                self._auto_finalize()

    def _flow_clock_tick(self):
        """⏱ 流程时钟: 真实流程运行时 t 每秒 +1 (2026-08-06 老倪: 运行 t 不变)"""
        self._sim_t += 1.0
        try:
            self._refresh_status()  # 底部状态栏 lbl_rt 显示 t (右上角时钟已删)
        except Exception:
            pass

    # ════════════════════════════════════════════════════════════
    # CICD 主控台: 节点双击 → 数据源切换 / 运行环节 (2026-08-02)
    # 老倪: "控制台是主控点, 在node上要有所有链路主要node, 要能运行;
    #        既要有metaworld数据, 又要有Orin, 又要有ACT模型, 可随意切换如何训练"
    # ════════════════════════════════════════════════════════════
    # 节点名 → 环节执行器 (双击运行)
    NODE_RUN_ACTIONS = [
        ("采集", "on_collect"),
        ("训练", "on_train"),
        ("基准", "on_train"),   # 📏 官方专家基准 (2026-08-07): 非训练, 执行一次基准演示
        ("验证", "on_validate"),
        ("集成", "on_integrate"),
        ("部署", "on_deploy"),
        ("推理", "on_infer"),
        ("对比评估", "on_compare_scope"),
        ("Scope", "on_scope"),
        ("PDF", "on_pdf_report"),   # 📄 技术选型报告 (2026-08-05 老倪)
        ("YOLO", "on_yolo_sense"),  # 🎯 YOLO 感知 (2026-08-19 老倪: 实际模型加载验证)
    ]

    def on_yolo_sense(self, **kw):
        """🎯 YOLO 感知 — 实际模型加载验证 (2026-08-19 老倪: 状态空间补全 YOLO 感知)
        双击「🎯 YOLO 目标检测」节点: 实际加载 yolov8s.pt → 检测 2D 框 → 3D 反投影
        → 43D 状态空间观测 (B1 识别 + B2 位姿 + 状态对齐, 参考 Z700 感知执行层)"""
        self._log("🎯 正在加载实际 YOLO 模型 (yolov8s.pt) 并跑检测…")

        def _work():
            try:
                from yolo_perception import YoloPerception, default_weights_path
                import numpy as np
                from PIL import Image
                root = self._repo_root()
                # 🐛 2026-09-30: 原写 os.path.join(root, "yolov8s.pt") ⇒ 靠仓库根那份 22.5MB 重复实物;
                #   改成与 YoloPerception 默认同一个解析器 (唯一真身在数据盘)。
                p = YoloPerception(weights=default_weights_path())
                img_path = os.path.join(root, "reports", "_yolo_demo.jpg")
                if not os.path.exists(img_path):
                    img_path = os.path.join(root, "reports", "_yolo_demo.png")
                if os.path.exists(img_path):
                    img = np.asarray(Image.open(img_path).convert("RGB"))
                else:
                    img = np.zeros((480, 480, 3), dtype=np.uint8)
                det = p.detect(img)
                det3d = p.to_3d(det)
                obs43 = p.align_obs(None, det3d)
                lines = [f"🎯 YOLO 实际加载: yolov8s.pt ({len(p.names)} 类) · "
                         f"检测 {len(det)} 个目标"]
                for cls, dd in sorted(det.items(), key=lambda x: -x[1]['conf'])[:8]:
                    s = f"  {cls}: conf={dd['conf']:.2f}"
                    if cls in det3d:
                        s += f"  3D={np.round(det3d[cls], 3).tolist()}"
                    lines.append(s)
                lines.append(f"  43D 状态空间观测: dim={obs43.shape[0]} "
                             f"(39D 视觉结构含 YOLO 3D 坐标 + 触觉 4D)")
                lines.append("  📌 peg 专用权重训练后即可检测光模块/插孔场景 "
                             "(当前 yolov8s 为通用 COCO 权重)")
                return True, "\n".join(lines)
            except Exception as ex:
                return False, f"YOLO 感知失败: {ex}"

        self._start_worker(_work, "正在加载实际 YOLO 模型…", stage="yolo")

    def on_compare_scope(self, **kw):
        """🔬 对比评估 Scope: 双击 → 自动跑已训练模型统一评估 → 弹出对比图表
        (兼容双/三/四模型: 至少一个模型有训练产物即可, compare_models.py 会跳过缺失的)"""
        root = self._repo_root()
        rc_act = os.path.join(root, "reports", "train_curve_act.json")
        rc_sml = os.path.join(root, "reports", "train_curve_smolvla.json")
        rc_lew = os.path.join(root, "reports", "train_curve_smolvla_lew.json")
        rc_vt = os.path.join(root, "reports", "train_curve_vla_touch.json")
        rc_aw = os.path.join(root, "reports", "train_curve_awe_zflow.json")
        rc_mlp = os.path.join(root, "reports", "train_curve_expert_mlp.json")
        rc_exp = os.path.join(root, "reports", "train_curve_expert_policy.json")
        have = [p for p, f in (("ACT", rc_act), ("SmolVLA", rc_sml),
                               ("SmolVLA+LEW", rc_lew), ("VLA-Touch", rc_vt),
                               ("AWE-zFlow", rc_aw), ("MLP 蒸馏", rc_mlp),
                               ("官方专家", rc_exp)) if os.path.exists(f)]
        if not have:
            self._log("⚠️ 对比评估: 还缺训练产物 — 先点「▶ 运行」(或分别双击训练节点) 训练模型")
            self._qmsg_info("🔬 对比评估",
                            "还缺训练产物!\n\n请先点「▶ 运行」依次训练模型\n"
                            "或分别双击「🚀 ACT 训练」「🚀 SmolVLA 训练」「🚀 SmolVLA+LEW 训练」「🚀 VLA-Touch 训练」「🚀 AWE 训练」「🎓 专家蒸馏训练」节点。")
            return
        self._log(f"⚔️ 对比评估: 统一 metaworld 测试集 (120帧) 评估 {len(have)} 个已训练模型 ({' / '.join(have)}) — 精确度/鲁棒性/延迟, 完成自动弹图表…")

        def _work():
            rc = self._run_cmd(["sudo", "docker", "run", "--rm", "--gpus", "all",
                                "-v", f"{root}:/app", "-w", "/app", "-e", "PYTHONPATH=/app/src",
                                "--entrypoint", "python", "zmax-std:1.0",
                                "/app/tools/compare_models.py",
                                "--frames", "120"], cwd=root)
            return (rc == 0), ("对比评估完成 · 弹窗展示图表" if rc == 0 else "对比评估失败 (见上方日志)")

        self._start_worker(_work, "正在评估已训练模型 (统一 metaworld)", stage="compare")

    def play_mlp_rollout(self):
        """🎥 操作视频 — 独立大窗口播放 (2026-08-18 老倪: 画布内嵌小窗又小又卡 → 双击弹大窗口)
        复用 MLPRolloutDialog: 后台抽帧(缓存秒开) + 100ms 轮播 + 上/下一个 + 转正 + 暂停"""
        import glob as _glob
        root = self._repo_root()
        # 已在播放 → 提到前台, 不重复开窗 (🐛 2026-08-18: dialog 关闭后 C++ 对象已删,
        # _mlp_dlg 引用悬垂 → isVisible() RuntimeError → qFatal; sip.isdeleted 检查)
        dlg = getattr(self, "_mlp_dlg", None)
        if dlg is not None:
            from PyQt5 import sip
            if not sip.isdeleted(dlg) and dlg.isVisible():
                dlg.raise_()
                dlg.activateWindow()
                return
            self._mlp_dlg = None
        cands = _glob.glob(os.path.join(root, "reports", "*MLP*.mp4")) + \
                _glob.glob(os.path.join(root, "reports", "*mlp*.mp4")) + \
                _glob.glob(os.path.join(root, "reports", "*insert_success_demo*.mp4"))
        cands = [c for c in cands if os.path.getsize(c) > 1000]
        # 🐛 2026-08-18 老倪: 操作视频 = 机械臂操作动作视频 (MLP rollout), 不含仿真波形动画
        # state_space_sim.mp4 (那是「📊 仿真波形」的内容, 用户明确纠正)
        # 排除 rot180/rot 变体 (内容旋转过 = 文字反着, 老倪铁律)
        cands = [c for c in cands
                 if "rot180" not in os.path.basename(c).lower()
                 and "rot" not in os.path.basename(c).lower().replace("_rot_", "")]
        if not cands:
            self._log("⚠️ 无 MLP 操作视频 (reports/*MLP*.mp4) — 需在 4060/ECS 生成后放回")
            return
        _PRIORITY = ["insert_success_demo.mp4",
                     "mlp_insert_success_final.mp4", "mlp_insert_success.mp4",
                     "mlp_best_final.mp4", "mlp_best.mp4"]
        # 🐛 2026-08-18: 排除 rot180/rot 变体 + 伪装副本「发送_MLP插拔成功.mp4」
        #   (字节数与 mlp_insert_success_rot180.mp4 完全相同 = rot180 副本, HUD 文字倒)
        cands = [c for c in cands
                 if os.path.basename(c) != "发送_MLP插拔成功.mp4"
                 and "rot180" not in os.path.basename(c).lower()
                 and "rot" not in os.path.basename(c).lower().replace("_rot_", "")]
        order = sorted(cands, key=lambda c: (_PRIORITY.index(os.path.basename(c))
                                             if os.path.basename(c) in _PRIORITY else 99,
                                             -os.path.getmtime(c)))
        try:
            dlg = MLPRolloutDialog(order, root, parent=self)
            self._mlp_dlg = dlg
            self._show_nonmodal(dlg)
            # 🎯 show 之后才定位 — move 在 show 前会被 Qt 居中父窗口覆盖
            self._popup_on_main_screen(dlg)
            self._log(f"🎥 操作视频: 大窗口播放 ({len(order)} 个视频 · 双击节点重开/前置)")
        except Exception as e:
            self._log(f"⚠️ 操作视频打开失败: {e}")

    def _mlp_dlg_or_none(self):
        """当前操作视频弹窗 (未开/已关/已删 → None)"""
        dlg = getattr(self, "_mlp_dlg", None)
        if dlg is None:
            return None
        from PyQt5 import sip
        if sip.isdeleted(dlg) or not dlg.isVisible():
            return None
        return dlg

    def _mlp_rot180(self):
        dlg = self._mlp_dlg_or_none()
        if dlg is not None:
            dlg._rot90()

    def _mlp_next(self):
        dlg = self._mlp_dlg_or_none()
        if dlg is not None:
            dlg._next()

    def _mlp_prev(self):
        dlg = self._mlp_dlg_or_none()
        if dlg is not None:
            dlg._prev()

    def _mlp_toggle(self):
        dlg = self._mlp_dlg_or_none()
        if dlg is not None:
            dlg._toggle()

    def _stop_mlp_timer(self):
        """🛡 关窗/画布切换 → 停轮播 timer (防 activateTimers 崩溃)"""
        dlg = getattr(self, "_mlp_dlg", None)
        if dlg is not None:
            try:
                dlg._timer.stop()
            except Exception:
                pass

    def _popup_on_main_screen(self, dlg):
        """🎯 弹窗定位到主窗口左上区域 + 级联偏移 (🐛 2026-08-18: 多个弹窗不叠不乱;
        VcXsrv 多屏=虚拟大屏, 屏幕居中落屏缝 → 按主窗口几何定位)"""
        try:
            from PyQt5.QtWidgets import QApplication as _QA
            _mw = None
            _mx = 0
            for _w in _QA.topLevelWidgets():
                _t = _w.windowTitle() or ""
                if not _w.isVisible() or "[画布]" in _t:
                    continue
                _g = _w.frameGeometry()
                _a = _g.width() * _g.height()
                if _a > _mx:
                    _mx = _a
                    _mw = _w
            if _mw is None:
                _mw = self.window()
            _g = _mw.frameGeometry()
            # 级联偏移: 每个新弹窗 +28px 错开, 8 个一轮回卷 (不叠不盖中央)
            self._popup_cascade = getattr(self, "_popup_cascade", 0)
            off = self._popup_cascade * 28
            self._popup_cascade = (self._popup_cascade + 1) % 8
            dlg.move(_g.left() + 60 + off, _g.top() + 40 + off)
        except Exception:
            pass

    def show_physical_hardware(self):
        """🌍 物理世界 — 硬件属性面板 (质量/惯量/自由度/电机/广义质量) (2026-08-18 老倪)"""
        try:
            from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QTableWidget, QTableWidgetItem,
                                         QHeaderView, QTabWidget, QLabel)
            # importlib 动态加载 (与 state_space_sim 同款 — 不依赖 sys.path)
            import importlib.util
            path = os.path.join(self._repo_root(),
                                "src/lerobot/policies/left_right/state_space/execution.py")
            _spec = importlib.util.spec_from_file_location("state_space.execution_hw", path)
            _mod = importlib.util.module_from_spec(_spec)
            _spec.loader.exec_module(_mod)
            PW = _mod.PhysicalWorld
            _pw = PW()   # 🐛 total_mass 是 property — 需实例访问

            def _mk_table(rows, headers):
                t = QTableWidget(len(rows), len(headers))
                t.setHorizontalHeaderLabels(headers)
                t.verticalHeader().setVisible(False)
                t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
                t.setEditTriggers(QTableWidget.NoEditTriggers)
                # 🐛 2026-08-18 老倪: 字体白色 + wqy (kg·m²/σ/≪ 等特殊字符有字形, 不显示 ?)
                t.setStyleSheet(
                    "QTableWidget { color:#ffffff; background:#0d1117; gridline-color:#30363d; "
                    "font-family:'WenQuanYi Micro Hei','Microsoft YaHei',sans-serif; font-size:11pt; } "
                    "QTableWidget::item { padding:2px 6px; } "
                    "QHeaderView::section { color:#ffffff; background:#161b22; "
                    "border:1px solid #30363d; font-weight:bold; }")
                for i, row in enumerate(rows):
                    for j, v in enumerate(row):
                        t.setItem(i, j, QTableWidgetItem(str(v)))
                return t

            dlg = QDialog(self)
            dlg.setWindowTitle("🌍 物理世界 · 硬件与动力学参数 (Z700)")
            dlg.resize(680, 560)
            lay = QVBoxLayout(dlg)
            tabs = QTabWidget(dlg)
            # 🐛 2026-08-18 老倪: Tab 标签黑色字 → 全白 (暗底白字)
            tabs.setStyleSheet(
                "QTabWidget::pane { border:1px solid #30363d; } "
                "QTabBar::tab { color:#ffffff; background:#161b22; padding:6px 12px; "
                "border:1px solid #30363d; margin-right:2px; } "
                "QTabBar::tab:selected { background:#0d1117; color:#ffffff; "
                "border-bottom:2px solid #58a6ff; } "
                "QTabBar::tab:hover { background:#21262d; }")
            # Tab1 硬件属性
            tabs.addTab(_mk_table(list(PW.HARDWARE_SPEC.items()), ["属性", "当前配置"]),
                        f"硬件属性 ({len(PW.HARDWARE_SPEC)})")
            # Tab2 每轴电机参数
            tabs.addTab(_mk_table(PW.AXIS_MOTORS,
                                  ["轴", "额定扭矩 N·m", "峰值 N·m", "额定转速 rpm",
                                   "减速比", "转子惯量 kg·m²", "功率 W"]),
                        f"电机参数 ({len(PW.AXIS_MOTORS)} 轴)")
            # Tab3 臂段质量
            tabs.addTab(_mk_table([s + (f"{s[1]/_pw.total_mass*100:.1f}%",) for s in PW.ARM_SEGMENTS],
                                  ["臂段", "质量 kg", "质心 m", "长度 m", "占比"]),
                        f"臂段质量 (总 {_pw.total_mass} kg)")
            # Tab4 广义质量矩阵 M(q) 7×7 (kg·m²)
            M = _pw.generalized_mass()
            head = ["轴"] + [f"J{i+1}" for i in range(6)] + ["夹爪"]
            rows = [[f"J{i+1}" if i < 6 else "夹爪"] + [f"{M[i, j]:.3f}" for j in range(7)]
                    for i in range(7)]
            tabs.addTab(_mk_table(rows, head),
                        "广义质量 M(q) 7×7")
            lay.addWidget(tabs)
            tip = QLabel("广义质量 = 典型位形 (竖直零位) 等效惯量: 对角线=转子惯量×减速比²+臂段负载, "
                         "相邻轴耦合 5% (简化)")
            tip.setStyleSheet("color:#8b949e; font-size:11pt; padding:4px;")
            lay.addWidget(tip)
            # 📤 导出到 datadrive 网页 (2026-08-18 老倪)
            # 2026-11-12 老倪「全删云端出口 / 连按钮一起删」: 按钮与 _export_physical_params 的 scp 上传一起删除
            #   (它唯一作用 = 生成 HTML 再传到云端 ECS 站点, 云端已下线)。参数仍在面板里逐项可看可复制。
            from PyQt5.QtWidgets import QPushButton
            b_export = QPushButton("📋 复制参数摘要 (本地)")
            b_export.setStyleSheet("QPushButton { background:#21262d; color:#c9d1d9; border:1px solid #30363d; "
                                   "border-radius:4px; padding:6px 14px; }")
            _sum_txt = (f"物理世界参数 (本地快照)\n硬件 {len(PW.HARDWARE_SPEC)} 项 / 电机 {len(PW.AXIS_MOTORS)} 轴 / "
                        f"臂段 {len(PW.ARM_SEGMENTS)} 段 / 总质量 {_pw.total_mass} kg")
            b_export.clicked.connect(lambda: (QApplication.clipboard().setText(_sum_txt),
                                              self._log("📋 参数摘要已复制到剪贴板 (云端出口已删除, 不再上传)")))
            lay.addWidget(b_export, alignment=Qt.AlignRight)
            self._show_nonmodal(dlg)
            self._popup_on_main_screen(dlg)   # 🎯 show 之后定位 (move 在 show 前被覆盖)
            self._log(f"🌍 物理世界参数: 硬件 {len(PW.HARDWARE_SPEC)} 项 + 电机 {len(PW.AXIS_MOTORS)} 轴 + "
                      f"臂段 {len(PW.ARM_SEGMENTS)} 段 (总 {_pw.total_mass} kg) + 广义质量 7×7")
        except Exception as e:
            self._log(f"⚠️ 物理世界参数面板失败: {e}")

    def _export_physical_params(self, PW):
        """📤 物理世界参数导出 → datadrive.world 网页 (2026-08-18 老倪)
        生成暗色 HTML (硬件/电机/臂段/广义质量) → scp 上传 ECS → chmod 644 → 链接"""
        try:
            import html as _html
            _pw = PW()
            M = _pw.generalized_mass()

            def _tbl(headers, rows):
                h = "".join(f"<th>{_html.escape(str(x))}</th>" for x in headers)
                body = ""
                for r in rows:
                    body += "<tr>" + "".join(f"<td>{_html.escape(str(x))}</td>" for x in r) + "</tr>"
                return f"<table><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table>"

            hw_rows = list(PW.HARDWARE_SPEC.items())
            motor_rows = PW.AXIS_MOTORS
            seg_rows = [s + (f"{s[1]/_pw.total_mass*100:.1f}%",) for s in PW.ARM_SEGMENTS]
            head7 = ["轴"] + [f"J{i+1}" for i in range(6)] + ["夹爪"]
            m_rows = [[f"J{i+1}" if i < 6 else "夹爪"] + [f"{M[i, j]:.3f}" for j in range(7)]
                      for i in range(7)]

            page = f"""<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8">
<title>🌍 物理世界 · 硬件与动力学参数 (Z700)</title>
<style>
 body {{ background:#0d1117; color:#e6edf3; font-family:"Microsoft YaHei",sans-serif; margin:24px; }}
 h1 {{ color:#58a6ff; font-size:17pt; }} h2 {{ color:#58a6ff; font-size:12pt; margin-top:28px; }}
 table {{ border-collapse:collapse; margin:8px 0; width:100%; max-width:900px; }}
 th {{ background:#161b22; color:#ffffff; border:1px solid #30363d; padding:6px 10px; text-align:left; }}
 td {{ border:1px solid #30363d; padding:5px 10px; }}
 tr:nth-child(even) td {{ background:#161b22; }}
 .meta {{ color:#8b949e; font-size:11pt; }}
</style></head><body>
<h1>🌍 物理世界 · 硬件与动力学参数 (Z700)</h1>
<p class="meta">总质量 {_pw.total_mass} kg · 7 自由度 (6×旋转关节 + 夹爪) · 生成时间 {time.strftime('%Y-%m-%d %H:%M')}</p>
<h2>硬件属性</h2>{_tbl(["属性", "当前配置"], hw_rows)}
<h2>每轴电机参数</h2>{_tbl(["轴", "额定扭矩 N·m", "峰值 N·m", "额定转速 rpm", "减速比", "转子惯量 kg·m²", "功率 W"], motor_rows)}
<h2>臂段质量 (总 {_pw.total_mass} kg)</h2>{_tbl(["臂段", "质量 kg", "质心 m", "长度 m", "占比"], seg_rows)}
<h2>广义质量矩阵 M(q) 7×7 (kg·m²)</h2>{_tbl(head7, m_rows)}
<p class="meta">广义质量 = 典型位形 (竖直零位) 等效惯量 · 相邻轴耦合 5% (简化)</p>
</body></html>"""
            out = "/tmp/physical_world_params.html"
            with open(out, "w", encoding="utf-8") as f:
                f.write(page)
            # 2026-11-12 老倪「全删云端出口」: scp 上传 ECS + chmod + 打印云端链接 整段删除。
            #   只留本机产物, 如实报本地路径 (云端站点已下线, 再上传就是白等超时)。
            self._safe_log(f"📄 物理世界参数 HTML 已生成本地: {out} ({_os_mod.path.getsize(out) // 1024}KB, 云端出口已删除)")
        except Exception as e:
            self._log(f"⚠️ 导出参数失败: {e}")

    def show_state_space_scope(self):
        """📊 状态空间仿真 Scope — 显示最近一次仿真的波形 (距离/前馈/残差/接触概率 + 阶段切换)
        2026-08-18 老倪: 「操作视频」节点内容改为 Scope (曲线), 真视频 = metaworld rollout
        🎯 2026-09-04: 无仿真数据时自动先跑引擎 (3s) 再开窗 — 双击必出波形 (含验收摘要)"""
        tr = getattr(self, "_ss_tr", None)
        if not tr or len(tr.get("t", [])) < 2:
            self._log("📊 暂无仿真数据 — 自动先跑一次引擎 (≈3s)…")
            try:
                tr = self._ss_ensure_trace(force=True)
            except Exception as e:
                self._log(f"⚠️ 引擎自动运行失败: {e}")
                return
        if not tr or len(tr.get("t", [])) < 2:
            self._log("⚠️ 暂无仿真数据 — 先点「▶ 运行」跑一次状态空间仿真 (完成后自动出波形)")
            return
        try:
            dlg = StateSpaceScopeDialog(tr, parent=self)
            import sip as _sip
            self._ss_scope_wins = [w for w in getattr(self, "_ss_scope_wins", [])
                                   if w is not None and not _sip.isdeleted(w)]   # 🔭 播放光标推送登记
            self._ss_scope_wins.append(dlg)
            self._show_nonmodal(dlg)
            # 🎯 show 之后才定位 — move 在 show 前会被 Qt 居中父窗口覆盖
            self._popup_on_main_screen(dlg)
            self._log("📊 仿真波形: 距离/前馈/残差/接触概率 曲线 (阶段切换已标注, 播放中随引擎逐帧增长)")
        except Exception as e:
            self._log(f"⚠️ Scope 打开失败: {e}")

    def _ensure_ff_bridge(self):
        """🔭 probe 桥 (2026-09-04): QTimer 300ms 从引擎 sim.accel.probe 推给已开的
        直方图/归因窗口 (seq 去重) — ▶运行 中窗口实时刷新; 播放(引擎先跑完)推末帧"""
        if getattr(self, "_ff_bridge_timer", None) is not None:
            return
        t = _tq(self)
        t.timeout.connect(self._ff_bridge_tick)
        t.start(300)
        self._ff_bridge_timer = t

    def _ff_bridge_tick(self):
        sim = getattr(self, "_ss_last_sim", None)
        acc = getattr(sim, "accel", None)
        probe = getattr(acc, "probe", None)
        if not probe or not probe.get("act_raw"):
            return
        seq = probe.get("_seq", 0)
        if getattr(self, "_ff_bridge_last_seq", -1) == seq:
            return
        self._ff_bridge_last_seq = seq
        w = self._viz_win("hist")
        w2 = self._viz_win("attrib")
        if w is not None:
            w.push(probe)
        if w2 is not None:
            w2.push(probe)

    def _viz_win(self, kind):
        """🔭 返回有效可视化窗口或 None — 关窗后 C++ 对象已删 (wrapper 悬垂),
        单例引用须先 sip.isdeleted 检查, 否则 push/show 报 deleted (2026-09-05 老倪)"""
        attr = "_ff_hist_win" if kind == "hist" else "_ff_attr_win"
        w = getattr(self, attr, None)
        if w is not None:
            try:
                import sip as _sip
                if _sip.isdeleted(w):
                    w = None
                    setattr(self, attr, None)
            except Exception:
                pass
        return w

    def _ff_reset_wins(self):
        """新一轮仿真开始: 直方图/归因窗口清缓冲+去重序号 (旧轮帧不再累积)"""
        for _k in ("hist", "attrib"):
            _w = self._viz_win(_k)
            if _w is not None:
                try:
                    _w.reset()
                except Exception:
                    pass

    def open_phase_space(self):
        """🌀 相空间相图 (Θ,p) — 双击画布节点打开 (老倪 2026-11-20「要在 simulink 画布上加 相」)

        与右侧参数面板「🌀 相空间 (Θ,p)」页签是**同一个视图类** (tools/gui/phase_space.py):
        横轴 Θ 轴向位置偏差 mm · 纵轴 p 轴向动量 kg·m/s · 流线=相轨迹族 · 琥珀虚线=当前 H 等能线 ·
        绿点+尾迹=实测帧。数据源 zmax_data/ss_live/hamiltonian.json (🌍 万有引力节点每帧落, 缺就显「未出数」)。
        真顶层 QMainWindow (无 parent) ⇒ 最大化/还原/最小化可用 (同 🌐 数据空间窗口那条教训)。
        """
        try:
            w = getattr(self, "_phase_win", None)
            if w is not None:
                try:
                    import sip as _sip
                    if _sip.isdeleted(w):
                        w = None
                        self._phase_win = None
                except Exception:
                    pass
            if w is None:
                from PyQt5.QtCore import Qt
                from PyQt5.QtWidgets import QMainWindow
                from phase_space import PhaseSpaceView
                w = QMainWindow(None)
                w.setWindowFlags(Qt.Window | Qt.WindowMinimizeButtonHint
                                 | Qt.WindowMaximizeButtonHint | Qt.WindowCloseButtonHint)
                w.setWindowTitle("🌀 相空间相图 (Θ,p)")
                w.setCentralWidget(PhaseSpaceView(w))
                try:                       # 摆在控制台那块屏的右下角 (不抢画布)
                    scr = self.window().screen()
                    g = scr.availableGeometry()
                    w.resize(760, 560)
                    w.move(g.x() + g.width() - 800, g.y() + g.height() - 600)
                except Exception:
                    w.resize(760, 560)
                try:
                    from PyQt5.QtWidgets import QApplication
                    _app = QApplication.instance()
                    if _app is not None:
                        _app.aboutToQuit.connect(w.close)
                except Exception:
                    pass
                self._phase_win = w
                self._log("🌀 相空间相图窗口已创建 (Θ 轴向偏差 / p 轴向动量 · 数据源 hamiltonian.json)")
            w.show()
            w.raise_()
            w.activateWindow()
            self._log("🌀 相空间相图: 已打开 (与右侧参数面板同一视图, 只读旁路)")
            return w
        except Exception as e:                                              # noqa: BLE001
            self._log("⚠️ 相空间相图窗口打开失败: %s" % str(e)[:120])
            return None

    def _open_viz_node(self, kind):
        """🔭 可视化层观察器 (2026-09-04 老倪): 双击节点 → 打开对应显示窗口
        hist/attrib: 窗口单例 + 有引擎末帧探针则填入 (真实数据, 无则不造假只提示)"""
        try:
            if kind in ("bypass", "z700_signals"):     # 🆕 2026-09-16 老倪: 旁路可视化 / Z700 真机信号
                self._open_bypass_viz(kind)
                return
            if kind == "scope":
                self.show_state_space_scope()
                return
            if kind == "video":
                self.on_infer_video()
                return
            if kind == "3d":
                self.open_ss_3d()
                return
            if kind == "phase":                     # 🌀 2026-11-20 老倪: 相空间相图 (Θ,p) 窗口
                self.open_phase_space()
                return
            if kind == "intact_robot_live":        # 🤖 2026-09-12 老倪: INTACT 机器人实况窗
                self._open_intact_robot_live()
                return
            if kind in ("hist", "attrib"):
                from ff_hist_view import FFHistView
                from ff_attrib_view import FFAttribView
                win = self._viz_win(kind)   # 🐛 关窗后 C++ 已删 → None 重建
                if win is None:
                    win = (FFHistView(self) if kind == "hist" else FFAttribView(self))
                    setattr(self, "_ff_hist_win" if kind == "hist" else "_ff_attr_win", win)
                    self._ensure_ff_bridge()   # 🔭 probe 桥: 运行中窗口实时刷新
                # 🎯 2026-09-05 老倪「怎么只有接近」: 打开即灌入最近一次完整仿真全程
                #   (330 帧/8 阶段全在横轴上), 窗口去重保证播放/桥不重复累积
                if kind == "hist" and not win.stages:
                    try:
                        _tr0 = getattr(self, "_ss_tr", None)
                        _ps0 = (_tr0 or {}).get("probe_seq") or []
                        if len(_ps0) > 5:
                            for _p in _ps0:
                                win.push(_p)
                            win._dirty = True
                            self._log(f"🧠 直方图已载入最近一次仿真全程 {len(_ps0)} 帧 (完整 8 阶段波形)")
                    except Exception as _e:
                        self._log(f"⚠️ 直方图灌全程失败: {_e}")
                # 末帧探针 (引擎刚跑完或上次运行留下的真实数据; 播放中请用 ⏭单步 逐帧采集)
                sim = getattr(self, "_ss_last_sim", None)
                probe = getattr(getattr(sim, "accel", None), "probe", None)
                if probe and probe.get("act_raw"):
                    win.push(probe)
                # 🐛 2026-09-05: 直接 show() 在 WSLg/多屏下弹屏外=看似没反应 →
                #   统一 _show_nonmodal (module 窗口管理) + 主屏定位
                self._show_nonmodal(win)
                try:
                    self._popup_on_main_screen(win)
                except Exception:
                    pass
                self._log(f"🔭 {'🧠 前馈激活直方图' if kind == 'hist' else '🎯 归因·分工'} 已打开"
                          f"{' (含末帧探针)' if probe and probe.get('act_raw') else ' — 运行 ▶/⏭ 后自动累积数据'}")
                return
            self._log(f"🔭 未知可视化类型: {kind}")
        except Exception as e:
            self._log(f"⚠️ 可视化窗口打开失败: {e}")

    def on_scope(self, **kw):
        """📊 Scope 示波器: 显示最近训练 loss 曲线 (Simulink Scope 对标)"""
        try:
            from simulink_scope import FlowScopeDialog
        except ImportError as ex:
            self._log(f"❌ 缺少 simulink_scope.py: {ex}")
            return
        dlg = FlowScopeDialog(self)
        self._show_nonmodal(dlg)  # 非模态, 2026-08-05 防卡死

    def on_run_env(self, node=None, **kw):
        """📦 数据层运行环境 — 按当前模式运行真实模型 (2026-08-19 老倪)
        模式来自 🔀 训练/推理 开关 (双击切换): 
          🚀 训练模式 → 训练真实模型 (metaworld 数据, policy 取数据源节点配置)
          📷 推理模式 → 加载已训练真实模型 rollout"""
        mode = self._current_mode() or "train"
        policy = "left_right"
        if node:
            policy = node.get("params", {}).get("policy", policy)
        # 🎯 2026-09-18 老倪: 真机数据 L2 训练模式 → 双击数据源/运行环境 = 启动边干边学闭环
        if mode == "real_l2":
            self._log("📦 数据层 · 🎯 真机数据 L2 训练 → 边干边学闭环 "
                      "(真机帧采集+自动标注 → 建集 → 训练 → 同口径对照 → 有提升才上在役)")
            return self.on_real_l2_train(node)
        if mode == "train":
            self._log(f"📦 数据层 · 🚀 训练模式 → 训练真实模型 (policy={policy}, metaworld 数据)")
            return self.on_train(policy=policy)
        self._log("📦 数据层 · 📷 推理模式 → 加载真实模型 rollout")
        # 🐛 2026-08-30 老倪\"运行节点…也没有运行\": 原调 on_infer 只是查 Orin 状态,
        # 日志写\"加载真实模型 rollout\"实际没跑 — 与切换模式时的引导文案
        # (\"双击数据源 → 加载真实模型 rollout\") 对齐, 改走真 rollout
        return self.on_infer_rollout(node or {})

    def on_real_l2_train(self, node=None):
        """🎯 真机数据 L2 训练 (2026-09-18 老倪): 打开边干边学面板 + 按需启动常驻闭环

        模式开关 = 🎯 真机数据 L2 训练 时, 点「▶ 运行」/ 双击 📦 数据源 → 走这里:
          环1 真机帧采集 (新鲜度门+去重+姿态多样性门) + 自动标注 (几何真值/伪标注, 只进 train)
          环2 触发训练 (从在役权重续训, systemd 独立单元) → 训练后新鲜真机帧**同口径对照**
              → 有提升才上在役 (指针原子切换 + sha256 留痕)
          环3 人工标注 (控制台「输入图像」窗口) 提供 val 裁决集
        面板/日志只显示产物真值; 前置缺失 (无新鲜帧/标定未就绪) 如实报, 不编造。
        """
        try:
            import l2_autolearn_panel as lap
        except Exception as e:                                                 # noqa: BLE001
            self._log(f"❌ 缺少 tools/gui/l2_autolearn_panel.py: {type(e).__name__}: {e}")
            return
        win = getattr(self, "_l2_panel", None)
        if win is None:
            win = lap.L2AutoLearnPanel(self)
            self._l2_panel = win
        win.show()
        win.raise_()
        win.refresh()
        # 🚀 常驻未起则自动起 (老倪: "点击运行后即可根据真实数据进行训练")
        try:
            import json as _j
            stt = _j.load(open("/home/ubuntu/zmax/zmax_data/l2_autolearn/state.json", encoding="utf-8"))
        except Exception:                                                      # noqa: BLE001
            stt = {}
        alive = False
        try:
            pid = int(open("/home/ubuntu/zmax/zmax_data/l2_autolearn/daemon.pid", encoding="utf-8").read().strip())
            os.kill(pid, 0)
            alive = True
        except Exception:                                                      # noqa: BLE001
            alive = False
        if not alive:
            self._log("🎯 真机数据 L2 训练: 常驻闭环未运行 → 现在启动 "
                      "(采集真机帧 + 满触发条件自动跑一轮训练; 独立 systemd 单元, 控制台重启不中断)")
            win.start_daemon()
        else:
            self._log("🎯 真机数据 L2 训练: 常驻闭环已在运行 → 面板显示当前进度 "
                      f"(已采样 {stt.get('n_collected', 0)} 张)")
        # 🔭 同时把旁路可视化窗口带出来 (看真机帧/阶段/接触, 采集时人能对着现场核)
        try:
            self._open_bypass_viz("bypass")
        except Exception:                                                      # noqa: BLE001
            pass

    def _open_intact_robot_live(self):
        """🖥 画布上的 INTACT 机器人实况窗 (当前机器人 = data/memory/intact_robot_state.json)。
        真帧来源: 常驻 worker 的实时帧 / 本面板刚跑的 rollout / 官方评测视频。"""
        try:
            from intact_robot_panel import LiveViewWindow, read_state
            rb = read_state().get("robot") or "tworoom"
            win = LiveViewWindow(rb, self)
            win.setAttribute(Qt.WA_DeleteOnClose, True)
            win.show()
            self._intact_live_win = win
            self._log(f"🖥 打开 INTACT 机器人实况窗: {rb} (原项目权重 · 原生环境)")
        except Exception as e:
            self._log(f"❌ 实况窗打开失败: {type(e).__name__}: {e}")

    def _open_bypass_viz(self, kind):
        """🔭 旁路可视化窗口 (bypass=阶段/残差/接触曲线; z700_signals=全部真机信号) — 非模态, 500ms 自刷新"""
        try:
            import ss_bypass_view
            attr = "_bypass_view_win" if kind == "bypass" else "_z700_signals_win"
            win = getattr(self, attr, None)
            if win is None:
                win = (ss_bypass_view.SSBypassView(self) if kind == "bypass"
                       else ss_bypass_view.Z700SignalsView(self))
                setattr(self, attr, win)
            win.show()
            win.raise_()
            win.refresh()
            self._log("📈 旁路实时可视化已打开 (当前阶段/残差/接触概率曲线, 500ms 刷新)"
                      if kind == "bypass" else
                      "🖥 Z700 真机信号面板已打开 (物理世界输出 → TCP/关节/力/状态全信号)")
        except Exception as e:
            self._log(f"❌ 旁路可视化窗口打开失败: {type(e).__name__}: {e}")

    def on_bypass_sensor_node(self, node):
        """📡 旁路真机传感器节点 (数据源层): 读真机感知流 → 切画布数据源 → 汇报真机帧与缺口"""
        try:
            import importlib.util as _iu
            import os as _os
            root = _os.environ.get("ZMAX_REPO_ROOT") or _os.path.dirname(_os.path.dirname(
                _os.path.dirname(_os.path.abspath(__file__))))
            path = _os.path.join(root, "src", "lerobot", "datasets", "bypass_sensor_source.py")
            spec = _iu.spec_from_file_location("bypass_sensor_source", path)
            m = _iu.module_from_spec(spec)
            spec.loader.exec_module(m)
            p = m.read_latest()
            if not p.get("ok"):
                self._log(f"📡 旁路真机传感器: ❌ {p.get('reason')}")
                return
            self._bypass_obs = p
            self._bypass_src_active = True
            self._data_source = "bypass_real"
            gaps = [k for k, v in (p.get("gaps") or {}).items() if v]
            self._log(f"📡 旁路真机传感器: {'✅ 新鲜' if p.get('fresh') else '⚠️ 过期'} {p.get('age_s')}s"
                      f" · 数据源已切换: metaworld → **真机旁路** (Orin 远程只读, 零下行)")
            self._log(f"   └ TCP=[{', '.join(f'{x:+.4f}' for x in (p.get('tcp') or []))}]"
                      f" frame={p.get('tcp_frame')} · 产线={p.get('stage_prod') or '空闲'}"
                      f" · 缺通道: {', '.join(gaps) if gaps else '无'}")
            if p.get("z7") is None:
                self._log("   └ ⚠️ 场景几何 z7 未示教 → 几何类证据不可得 (拒算, 不编造); "
                          "示教后自动转真口径")
            # 已开的窗口立即灌一轮真机数据
            for attr in ("_bypass_view_win", "_z700_signals_win"):
                w = getattr(self, attr, None)
                if w is not None:
                    try:
                        w.refresh()
                    except Exception:
                        pass
        except Exception as e:
            self._log(f"❌ 旁路真机传感器读取失败: {type(e).__name__}: {e}")

    def _open_intact_robot_panel(self):
        """🤖 INTACT 标准机器人切换面板 (数据源层)。非模态, 来自 tools/gui/intact_robot_panel.py。"""
        try:
            from intact_robot_panel import IntactRobotPanel
            dlg = IntactRobotPanel(self)
            dlg.setAttribute(Qt.WA_DeleteOnClose, True)
            dlg.show()
            self._intact_robot_dlg = dlg          # 持有引用, 防被 GC
            self._log("🤖 打开 INTACT 标准机器人切换面板 (原项目权重 · 原生环境 · 零搜索)")
        except Exception as e:
            self._log(f"❌ 机器人切换面板打开失败: {type(e).__name__}: {e}")

    def _open_l2_skills(self):
        """2026-09-19 老倪: L2 原子技能清单 (选技能 -> 填参数 -> 开始 -> 立即动作)"""
        try:
            from l2_skill_dialog import L2SkillDialog
            L2SkillDialog(self).exec_()
        except Exception as e:
            from PyQt5.QtWidgets import QMessageBox
            QMessageBox.warning(self, "L2 技能", "加载失败: %s" % e)

    def _open_su2_panel(self, node=None):
        """🧩 SU(2) 统一状态空间观测面板 — 所有可视化层工具的统一入口 (2026-09-20 老倪)

        面板读真实数据: module._SS_STATE 当前帧实测量 + reports/su2_state_report.json 引擎轨迹;
        含 Bloch 球(可拖动旋转)/S³/层贡献反演/层间不可交换与 FS 距离矩阵/节点映射/阶段轨迹,
        以及"打开可视化工具"下拉 (波形/3D/直方图/归因/视频/输入图像)。
        """
        try:
            from su2_dialog import SU2Panel
        except Exception as _e:                                             # noqa: BLE001
            self._log(f"⚠️ SU(2) 观测面板加载失败: {type(_e).__name__}: {_e}")
            return
        try:
            self._su2_panel = SU2Panel(module=self, node=node or {})
            self._su2_panel.show()
            self._su2_panel.raise_()
            self._log("🧩 SU(2) 统一状态空间观测面板已打开: Bloch球(拖动旋转) · 层贡献反演 · "
                      "层间不可交换/FS距离 · 节点映射 · 阶段轨迹 · 可视化工具入口")
        except Exception as _e:                                             # noqa: BLE001
            self._log(f"⚠️ SU(2) 观测面板打开失败: {type(_e).__name__}: {_e}")

    def _open_cy_slice(self, node=None):
        """🧮 六维卡拉比-丘切面页 (8810 只读服务) —— 双击十维节点即达

        页面: x⁵+y⁵=1 的真实解集 (CY₃ 复二维切面) + 亏格 g=6 的孔洞 + 隐藏 6 维现场值。
        用 PyQt5 QtWebEngine 在**应用内**开窗 (实测外挂浏览器不可靠: 本机 chromium 是 snap 版,
        从 studio 的 cgroup 里拉起来会被 snapd 拒 —— "...is not a snap cgroup for tag
        snap.chromium.chromium", 而且 xdg-open 只会塞进已有窗口的标签页, 用户眼前没有变化)。
        服务不通先明说并给启动命令, 不让人对着空白页猜。
        """
        url = os.environ.get("ZMAX_CY_URL") or "http://127.0.0.1:8810/"
        nm = (node or {}).get("name", "")
        self._log("🧿 双击「%s」→ 六维卡拉比-丘切面 %s (孔洞 = 亏格 g=6)" % (nm, url))
        print("🧿 双击「%s」→ 六维卡拉比-丘切面 %s" % (nm, url), flush=True)
        try:
            import urllib.request as _u
            _u.urlopen(url + "health", timeout=2).read()
        except Exception as _e:                                            # noqa: BLE001
            # 2026-11-26: 原来只给 Linux 的 systemd 命令。Windows 上是"用打包解释器起一个进程",
            #   两条都给, 落到哪台机器就照哪条做, 别让人对着空白页猜。
            if sys.platform.startswith("win"):
                _hint = ("启动: cd /d %s && Z-MAX_Console.exe server\\\\cy_slice_server.py"
                         % _repo_root_path())
            else:
                _hint = "启动: sudo systemctl start zmax-cy-slice"
            self._log("⚠ 8810 切面服务不可达 (%s) — %s" % (_e, _hint))
        # 复用已开的窗 (再双击 = 提到前面并刷新, 不叠一堆窗口)
        try:
            _w = getattr(self, "_cy_win", None)
            if _w is not None and _w.isVisible():
                _w.raise_()
                _w.activateWindow()
                try:
                    _w.view.reload()
                except Exception:                                          # noqa: BLE001
                    pass
                print("🧿 复用已打开的切面窗 (重新载入)", flush=True)
                return
        except Exception:                                                  # noqa: BLE001
            pass
        try:
            from PyQt5.QtCore import Qt as _Qt
            from PyQt5.QtWebEngineWidgets import QWebEngineView as _QWV
            from PyQt5.QtWidgets import QDialog as _QD
            from PyQt5.QtWidgets import QVBoxLayout as _QVB

            _dlg = _QD(self)
            # 同上: 去掉 Qt.Dialog 位才有最大化能力
            _dlg.setWindowFlags(_Qt.Window | _Qt.WindowTitleHint | _Qt.WindowSystemMenuHint
                                | _Qt.WindowMinMaxButtonsHint | _Qt.WindowCloseButtonHint)
            _dlg.setWindowTitle("🧿 六维卡拉比-丘切面 — 孔洞 = 亏格 g=6")
            _dlg.setWindowModality(_Qt.NonModal)
            _dlg.resize(1180, 780)
            _lay = _QVB(_dlg)
            _lay.setContentsMargins(0, 0, 0, 0)
            from PyQt5.QtCore import QUrl as _QUrl
            _view = _QWV(_dlg)
            _view.load(_QUrl(url))
            _lay.addWidget(_view)
            _dlg.view = _view                       # 便于复用/刷新
            self._cy_win = _dlg
            _dlg.show()
            print("✅ 切面窗已开 (QtWebEngine 内嵌): %s" % url, flush=True)
            self._log("✅ 切面窗已开 (内嵌 QtWebEngine) — 拖拽旋转 / 滚轮缩放 / W 线框 / R 复位")
            return
        except Exception as _e:                                            # noqa: BLE001
            self._log("⚠ QtWebEngine 开窗失败 (%s) — 改外挂浏览器" % _e)
            print("⚠ QtWebEngine 开窗失败: %s" % _e, flush=True)
        try:
            import subprocess as _sp
            # 2026-11-26: 原来是写死的 xdg-open (Linux)。Windows 没有这个命令 ⇒ 打包版
            #   QtWebEngine 一失败就彻底打不开, 只留一行"打开浏览器失败"。
            if sys.platform.startswith("win"):
                os.startfile(url)                                  # noqa: S606 — 主浏览器打开本地页
            elif sys.platform == "darwin":
                _sp.Popen(["open", url], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
            else:
                _sp.Popen(["xdg-open", url], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,
                          start_new_session=True)
        except Exception as _e2:                                           # noqa: BLE001
            self._log("❌ 打开浏览器失败: %s (可手输 %s)" % (_e2, url))

    def on_node_activated(self, node):
        """双击节点: 数据源 → 切换; Switch → 切换路由; 子系统 → 展开; 视频 → 推理对比; 环节节点 → 运行; 其他 → 参数框"""
        params = node.get("params", {})
        # 🧮 2026-11-24 老倪: 双击「十维流形引擎 / 十维黎曼梯度流」→ 直接开六维卡拉比-丘切面页 (8810)
        #   不按 id 匹配 (GUI 内存节点不带 id), 按名字认; URL 可用 ZMAX_CY_URL 覆盖
        _cy_name = str(node.get("name", "")) or str(node.get("id", ""))
        if ("十维流形引擎" in _cy_name or "十维黎曼梯度流" in _cy_name
                or _cy_name in ("ss_mani10", "ss_mani_flow")):
            self._open_cy_slice(node)
            return
        # 2026-09-19 老倪: 📚 工程记忆·技能与经验库 双击 -> L2 原子技能清单
        if "技能与经验库" in str(node.get("name", "")):
            self._open_l2_skills()
            return
        # 0.0) 🧩 验证层 Feature/Test 节点 (2026-09-04 老倪: 双击 → 清单/结果对话框 + 导出 Excel)
        #   ⚠️ 必须放最前 — ssfeat/sstest 带 source 字段, 会被下方"数据源切换"分支抢先拦截
        if params.get("verif_layer"):
            self._open_verif_dialog(node)
            return
        # 🧩 2026-09-20 老倪: SU(2) 统一状态空间节点 (VEH.5.041) → 群观测面板
        #   (Bloch球/S³/层贡献/反演剥离/距离矩阵/节点映射 + 可视化工具统一入口)
        #   ⚠️ 必须放 source 分支前 —— 该节点带 source 字段, 否则双击被"数据源切换"抢先
        if params.get("su2_unified_state"):
            self._open_su2_panel(node)
            return
        # 🔭 可视化层观察器 (2026-09-04 老倪: 直方图/归因/仿真波形/3D/操作视频 双击 → 开显示窗口;
        #   必须放 source 分支前 — 这些节点带 source 字段会被"数据源切换"抢先)
        if params.get("viz_kind"):
            self._log(f"🔭 双击可视化节点「{node.get('name', '')}」→ 打开 {params['viz_kind']} 窗口")
            self._open_viz_node(params.get("viz_kind"))
            return
        # 🧿 2026-09-28 老倪: L5 标注→训练闭环节点 → 双击 = 查看闭环状态(阶段/pid/产物) + 刷画布
        #   (必须放"数据源切换/能力档位"分支之前: 与 verif/viz/bypass 家族同一个教训)
        if params.get("l5_loop"):
            self.on_l5_loop_node(node)
            return
        # 📡 2026-09-16 老倪: 旁路真机传感器 (数据源层) → 读真机感知流 + 切换画布数据源到真机旁路;
        #   带 bypass_sensor 标记, 必须放"数据源切换"分支之前 (同 verif/viz 家族教训)
        if params.get("bypass_sensor"):
            self.on_bypass_sensor_node(node)
            return
        # 🤖 2026-09-12 老倪: INTACT 标准机器人 / 机器人切换节点 → 打开「机器人切换」面板
        #   (数据源层: 选原项目原生机器人 → 写 data/memory/intact_robot_state.json → 下游节点按它取数据)
        if node.get("type") in ("intact_robot", "robot_switch") \
                or "INTACT机器人" in node.get("name", "") or "机器人切换" in node.get("name", ""):
            self._open_intact_robot_panel()
            return
        # 🌍 物理世界节点 → 硬件属性面板 (质量/惯量/自由度等) (2026-08-18 老倪)
        if params.get("state_space") and "物理世界" in node.get("name", ""):
            self.show_physical_hardware()
            return
        # 📊 状态空间仿真 Scope 节点 (2026-08-18 老倪: 波形曲线)
        if params.get("state_space_scope"):
            self.show_state_space_scope()
            return
        # 🎥 状态空间操作视频节点 → metaworld 训练后 rollout 视频对比窗口 (2026-08-18)
        if params.get("state_space_rollout"):
            self.on_infer_video()
            return
        # 0) 视频显示节点 (🎮 仿真推理对比 / 🎮 仿真视频 · <模型>, 2026-08-05 老倪):
        #    双击 → 同步播放; 单模型视频节点 (params.video_policy) → 只放该模型
        if params.get("video"):
            self.on_infer_video(policy=params.get("video_policy"))
            return
        # 0) 子系统节点 (Simulink Subsystem): 双击展开内部流程
        if params.get("subsystem"):
            self._open_subsystem(node)
            return
        # 0.9) 📦 数据层运行环境 (2026-08-19 老倪: 双击数据源 = 按当前模式运行真实模型)
        if params.get("run_env"):
            self.on_run_env(node)
            return
        # 1) 数据源节点: 切换激活 — 🐛 2026-08-12 老倪: 排除 insert_video/insert_report
        #   (▶视频/📄PDF 节点有 source 源码映射, 原被本分支抢先 → 双击变数据源切换)
        #   + 排除 🚀训练 节点 (source 是源码映射, 双击语义=训练配置, 2026-08-12 同坑)
        if params.get("source") and not params.get("insert_video") and not params.get("insert_report") \
                and not (params.get("policy") and "训练" in node.get("name", "")):
            self._toggle_source(node)
            return
        # 1.5) Switch 节点 (仿 Simulink Switch 块): 切换数据源路由
        # 🐛 2026-08-12 老倪: 训练/推理模式开关 (params.mode) 优先于数据源路由 (params.switch)
        if params.get("mode") in MODE_ORDER:
            self._toggle_mode(node)
            return
        if params.get("switch") or node.get("type") == "switch":
            self._toggle_switch(node)
            return
        # 1.6) ☑ 训练开关节点 (2026-08-05 老倪: checkbox 打勾=训练 / 不打=不训练)
        if node.get("type") == "train_gate":
            self._toggle_train_gate(node)
            return
        # 1.6b) 🎯 YOLO 感知开关 (2026-08-30: 与 train_gate 对齐 — 双击切换 checkbox,
        #   原落默认分支打开参数框, 与画布勾选图形语义不符)
        if node.get("type") == "yolo_gate":
            self._toggle_yolo_gate(node)
            return
        # 1.6c) 🧭 能力档位三档开关 (2026-09-09 老倪: 数据源层, 双击循环切换档位)
        if params.get("cap_switch"):
            self._toggle_cap(node)
            return
        # 1.7) 🧩 结构条件节点 (2026-08-09 老倪: ControlNet 思想 — 双击从原子技能库选条件编码注入)
        if node.get("type") == "coord_overlay":
            self._pick_atomic_condition(node)
            return
        # 1.8) 🧩 原子技能节点 (2026-08-09 老倪: W²-VLA Token — 双击导出该技能 action JSON)
        if node.get("type") == "skill":
            self._export_skill_action(node)
            return
        # 1.9) 🏭 场景节点 (2026-08-09 老倪: 双击 → 打开 ECS 链接 + 建场景节点链)
        if node.get("type") == "scene":
            self._open_scene(node)
            return
        # 1.10) ▶ 插拔演示视频 (2026-08-10 双脑+状态机: 双击 → 后台生成插拔 mp4 → 自动发飞书)
        if params.get("insert_video"):
            self.on_insert_video()
            return
        # 1.75) 📷 推理 (rollout) 模块 (2026-08-12 老倪: 训练旁推理模块)
        if params.get("infer_rollout"):
            # 🐛 2026-08-12 老倪: 训练模式下推理节点禁用 (模式开关互斥); 三态含真机L2训练
            if self._current_mode() in MODE_TRAIN_FAMILY:
                self._log(f"🔀 当前为 {MODE_LABEL.get(self._current_mode())} 模式 — "
                          "双击 🔀 开关切到「📷 推理」后再推理")
                return
            self.on_infer_rollout(node)
            return
        # 1.76) 📊 模型评估 (状态空间) (2026-08-12 老倪: 评估 Z700 模型稳定性)
        if params.get("eval_state_space"):
            self.on_eval_state_space(node)
            return
        # 1.77) 🧮 数学分析模块 (谱归一化/GRU门控/力幅值限幅) → 统一走 Z 分析 (2026-08-12 老倪)
        if params.get("spectral_norm") or params.get("gru_gate") or params.get("force_limit"):
            self.on_z_analysis()
            return
        # 1.11) 📄 PDF 报告 (2026-08-10 双脑+状态机: 插拔方案报告; 2026-08-14 合并:
        # 方案报告 + 稳定性评估报告 一个节点 → 飞书)
        if params.get("insert_report"):
            self.on_insert_report()
            # 🐛 2026-08-14 老倪: 合并节点 — 同节点还含 稳定性评估 PDF
            if params.get("eval_report_pdf"):
                self.on_eval_report_pdf(node)
            return
        # 1.78) 📄 稳定性评估 PDF (独立节点时用; 已合并则走 1.11)
        if params.get("eval_report_pdf"):
            self.on_eval_report_pdf(node)
            return
        # 1.79) ⚙️ 前馈 PD 控制器 (2026-08-14 老倪: 顶层模型 — 增益调度PID+前馈, Z700=底层)
        if params.get("ff_pd_control"):
            self.on_ff_pd_config(node)
            return
        # 1.80) 🔬 Z700 内部模块 — 🐛 2026-08-15 老倪: 双击查看各自详情
        #   (状态机→各状态表 / 动作→各动作表 / 双脑→前馈链路 / 感知链→观测链)
        if params.get("z700_internal"):
            self._show_internal_detail(node)
            return
        # 1.81) 🧮 状态空间模型 (2026-08-17 老倪: 状态空间画布 — 双击看各层详情)
        #   (verif_layer 节点已在 0.0 分支拦截, 不会走到这)
        if params.get("state_space"):
            self._show_state_space_detail(node)
            return
        # 1.12) 🌐 方案介绍节点 (2026-08-12 老倪: 画布节点双击 → 打开方案介绍分页)
        if params.get("solution_web"):
            self.open_solution_web()
            return
        # 2) 环节节点: 按名称匹配执行器
        for kw, meth in self.NODE_RUN_ACTIONS:
            if kw in node.get("name", ""):
                fn = getattr(self, meth, None)
                if fn:
                    # 2026-08-05 老倪: "增加训练步数调整功能, 双击打开配置" —
                    # 训练节点双击 → 训练配置对话框 (不直接运行)
                    if kw == "训练":
                        # 🐛 2026-08-12 老倪: 推理模式下训练节点禁用
                        if self._current_mode() == "infer":
                            self._log("🔀 当前为推理模式 — 双击 🔀 训练/推理 开关切回训练后再训练")
                            return
                        self.on_train_config(node)
                    else:
                        self._run_node_stage(node, fn, kw)
                return
        # 3) 其他节点: 打开参数框 (非模态, 2026-08-05 防卡死)
        dlg = BlockParamsDialog(node, None)
        self._show_nonmodal(dlg, on_accept=lambda: self._refresh_node(node))

    def on_export_tasks(self, node):
        """📥 导出 Excel (2026-08-20 老倪): 🛠技能编排器→全部任务 / 🎯YOLO→检测目标清单
        后台线程 (导出+scp 可能 60s, 卡主线程按钮无反应 — feature_list 同坑) → _safe_log 路径+URL"""
        p = node.get("params", {})
        if p.get("skill_composer"):
            kind, mod_path = "任务", os.path.join(self._repo_root(), "src", "lerobot",
                                                  "policies", "left_right", "state_space", "planner.py")
        elif p.get("detection_targets"):
            kind, mod_path = "检测目标", os.path.join(self._repo_root(), "src", "lerobot",
                                                     "policies", "yolo_3d", "detection_targets.py")
        else:
            return
        self._safe_log(f"📥 正在导出 {kind} Excel 并上传…")
        import threading

        def _work():
            try:
                import importlib.util as _ilu
                spec = _ilu.spec_from_file_location("export_mod", mod_path)
                m = _ilu.module_from_spec(spec)
                spec.loader.exec_module(m)
                if kind == "任务":
                    path, n = m.SkillComposer().export_all_tasks()
                else:
                    path, n = m.export_excel()
                local = f"✅ 已导出 {n} 个{kind} → {path}"
                # 2026-11-12 老倪「全删云端出口」: scp 到 wwwroot + 打印 datadrive.world 链接 整段删除。
                self._safe_log(f"{local} (云端出口已删除, 本地文件可直接打开)")
            except Exception as _e:
                self._safe_log(f"⚠️ 导出失败: {_e}")

        threading.Thread(target=_work, daemon=True).start()

    def on_train_config(self, node):
        """⚙️ 训练配置 (2026-08-05 老倪: 双击/右键训练节点 → 调整 steps/batch/lr)
        2026-08-05 修复#2: 模态 exec_ 在 WSLg 下弹窗不可见 → 界面'卡死'(按什么都不好使);
        改非模态 show + 自动居中置前, 主窗口永不被禁用"""
        dlg = TrainConfigDialog(node, self)
        try:
            dlg.move(self.mapToGlobal(self.rect().center()) - dlg.rect().center())
        except Exception:
            pass
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowStaysOnTopHint)
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowMaximizeButtonHint |
                           Qt.WindowMinimizeButtonHint)
        dlg.raise_()
        dlg.activateWindow()

        def _on_done(result):
            if result == QDialog.Accepted:
                p = node.get("params", {})
                self._log(f"⚙️ [{node['name']}] 训练配置已更新: steps={p.get('steps')} · "
                          f"batch={p.get('batch_size')} · lr={p.get('lr')} (下次训练生效)")
                it = self._items.get(node["id"])
                if it:
                    it.update()
            dlg.deleteLater()

        dlg.finished.connect(_on_done)
        dlg.show()  # 非模态: 主窗口可继续操作, 对话框置顶显示

    # ── 📚 左侧模块库栏 折叠/展开 (2026-08-06 老倪: 太占地方可缩到左边) ──
    def _collapse_library(self):
        """隐藏模块库左侧栏 → 画布占满; 左缘留 20px ▶ 展开条 (library 自收窄)"""
        self.library.set_collapsed(True)
        self._log("📚 模块库已收起 (点左缘 ▶ 展开)")

    def _expand_library(self):
        """恢复模块库左侧栏"""
        self.library.set_collapsed(False)
        self._log("📚 模块库已展开")

    # ── 📚 右侧栏 (主参数 M / 数据总线 / 参数中心) 收放 ───────────────────────────
    # 🖥 2026-12-05 老倪: 「跟左侧栏一样, 增加一个右侧栏的按钮, 点击后全部隐藏」
    #   收起 = setVisible(False) ⇒ QSplitter 自动把宽度全部让给画布 (真 0px, 不留条);
    #   展开 = 按收起前的宽度还原 (窗口不够宽就按比例收), 再不行给 640。
    def toggle_model_tree(self):
        """收/放右侧栏; 返回 True=展开后可见, False=已隐藏"""
        mt = getattr(self, "model_tree", None)
        if mt is None:
            self._log("⚠️ 右侧栏还没建立 (画布页未就绪)")
            return False
        sp = getattr(self, "_main_splitter", None)
        if not getattr(self, "_mt_hidden", False):
            # 宽度口径以 splitter 的 sizes 为准 (dock 自身 width 在收起过程中会变 0)
            _sz = []
            try:
                _sz = list(sp.sizes()) if sp is not None else []
            except Exception:                                                # noqa: BLE001
                _sz = []
            self._mt_w = int(_sz[1]) if len(_sz) >= 2 and _sz[1] > 0 else max(240, int(mt.width()))
            mt.setVisible(False)
            self._mt_hidden = True
            self._log("📚 右侧栏已完全隐藏 (视图菜单 / Ctrl+Shift+B 展开)")
            return False
        mt.setVisible(True)
        self._mt_hidden = False
        # 🐛 show 的同一拍 setSizes 会被 QSplitter 用「隐藏时的 0 宽」覆盖 ⇒ 延后两拍再落宽度
        self._apply_mt_sizes()
        try:
            QTimer.singleShot(60, self._apply_mt_sizes)
            QTimer.singleShot(200, self._apply_mt_sizes)
        except Exception:                                                    # noqa: BLE001
            pass
        self._log("📚 右侧栏已展开 (宽 %dpx)" % int(getattr(self, "_mt_w", 0) or 0))
        return True

    def _apply_mt_sizes(self):
        """按收起前宽度还原右侧栏 (窗口不够宽就按比例收; 上限留 320 给画布)"""
        try:
            sp = getattr(self, "_main_splitter", None)
            mt = getattr(self, "model_tree", None)
            if sp is None or mt is None or sp.count() < 2 or not mt.isVisible():
                return
            _tot = max(700, sp.width())
            _right = int(getattr(self, "_mt_w", 0) or 0) or min(max(640, int(_tot * 0.4)), _tot - 320)
            _right = min(max(240, _right), _tot - 320)
            sp.setSizes([_tot - _right, _right])
        except Exception:                                                    # noqa: BLE001
            pass

    def _collapse_model_tree(self):
        """右栏头部「▶ 收起」按钮的槽 (收起态再触发=展开, 幂等)"""
        self.toggle_model_tree()

    def _show_nonmodal(self, dlg, on_accept=None):
        """🖥 通用非模态对话框 (2026-08-05 根治: exec_ 模态在 WSLg 下弹窗不可见 →
        主窗口被禁用'卡死'; 统一 show() + 置顶 + finished 回调, 主窗口永不被禁)"""
        try:
            dlg.move(self.mapToGlobal(self.rect().center()) - dlg.rect().center())
        except Exception:
            pass
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowStaysOnTopHint)
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowMaximizeButtonHint |
                           Qt.WindowMinimizeButtonHint)
        dlg.raise_()
        dlg.activateWindow()

        def _done(result):
            if result == QDialog.Accepted and on_accept is not None:
                try:
                    on_accept()
                except Exception:
                    pass
            # 🐛 2026-08-06 老倪: 视频对比只能打开一次 — _done 闭包捕获 dlg 形成
            # 循环引用 (dlg.finished → _done → dlg), deleteLater 后 Python wrapper
            # 不释放 → 旧 dialog 幽灵残留 (timer 继续跑), 二次打开出现两个窗口
            try:
                dlg.finished.disconnect(_done)  # 断开循环引用, 允许真正释放
            except Exception:
                pass
            dlg.deleteLater()

        dlg.finished.connect(_done)
        dlg.show()

    def _open_verif_dialog(self, node, tab=None):
        """🧩 验证层 Feature/Test 节点 (2026-09-04 老倪: 清单/结果对话框 + 导出 Excel)
        tab: None=默认首Tab, 'rfp'=直接切到需求规格书 RFP"""
        try:
            from verification_dialog import VerificationDialog
            nm = node.get("name", "")
            mode = "test" if ("Test" in nm or "用例" in nm) else "feature"
            dlg = VerificationDialog(mode=mode, parent=self, log=self._log)
            if tab == "rfp":
                dlg.tabs.setCurrentIndex(2)
            self._show_nonmodal(dlg)
        except Exception as _e:
            self._log(f"⚠️ 验证层对话框打开失败: {_e}")

    def _auto_test_demo(self, on_done=None):
        """🔭 一键自动测试 · GUI 可视化演示段 (2026-09-04 老倪: 自动操作窗口, 真执行一遍, 显示波形)
        主线程 QTimer 链: ①引擎真实跑(3s) ②📊仿真波形开窗显示+截图 ③🧠直方图(喂150帧)④🎯归因 PCA
        ⑤🧭3D ⑥🎥操作视频 — 每窗停留 1.2s 用户可见, 截图存 reports/viz_evidence → on_done()"""
        def _log(s):
            try:
                self._log(s)
            except Exception:
                pass
        steps = []
        _log("🔭 可视化演示: ① 引擎真实仿真…")
        try:
            tr = self._ss_ensure_trace(force=True)
            _log(f"🔭 引擎完成: {len(tr.get('t', []))} 步轨迹 (真实数值)")

            def st_scope():
                _log("🔭 ② 📊 仿真波形 打开 (插深剩余/横向错位 0.5mm 验收波形)…")
                try:
                    self.show_state_space_scope()
                    _app = __import__("PyQt5.QtWidgets", fromlist=["QApplication"]).QApplication.instance()
                    if _app is not None:
                        _app.processEvents()
                    import time as _t
                    _t.sleep(1.2)
                    for _w in self.findChildren(StateSpaceScopeDialog):
                        _w.grab().save(os.path.join(self._repo_root(), "reports",
                                                    "viz_evidence", "viz_scope.png"))
                        break
                except Exception as _e:
                    _log(f"⚠️ Scope 演示: {_e}")

            def st_hist():
                _log("🔭 ③ 🧠 前馈激活直方图 (150 帧真实 obs 回放, MLP 真实前向)…")
                try:
                    self._open_viz_node("hist")
                    sim = getattr(self, "_ss_last_sim", None)
                    acc = getattr(sim, "accel", None)
                    if acc is not None:
                        import numpy as _np, pandas as _pd, glob as _g
                        pf = sorted(_g.glob(os.path.join(self._repo_root(), "data",
                                                         "ss_insert_lerobot", "data",
                                                         "chunk-*", "file-*.parquet")))
                        w = getattr(self, "_ff_hist_win", None)
                        w2 = getattr(self, "_ff_attr_win", None)
                        if pf and w is not None:
                            S = _np.stack(_pd.read_parquet(pf[0])["observation.state"].values).astype(_np.float32)
                            d3 = _np.linalg.norm(S[:, 36:39] - S[:, :3], axis=1)
                            idx = _np.argsort(d3)[:: max(1, len(d3) // 150)][:150]
                            for i in idx:
                                acc.forward(S[i])
                                w.push(acc.probe)
                                if w2 is not None:
                                    w2.push(acc.probe)
                        if w is not None:
                            w._throttled()
                    _app = __import__("PyQt5.QtWidgets", fromlist=["QApplication"]).QApplication.instance()
                    if _app is not None:
                        _app.processEvents()
                    import time as _t
                    _t.sleep(1.2)
                    w = getattr(self, "_ff_hist_win", None)
                    if w is not None:
                        w.grab().save(os.path.join(self._repo_root(), "reports",
                                                   "viz_evidence", "viz_hist.png"))
                except Exception as _e:
                    _log(f"⚠️ 直方图演示: {_e}")

            def st_attrib():
                _log("🔭 ④ 🎯 归因分工 (PCA 512 单元散点 + 归因堆叠)…")
                try:
                    self._open_viz_node("attrib")
                    w = getattr(self, "_ff_attr_win", None)
                    if w is not None and len(w.x3_buf) >= 10:
                        w._project("pca")
                        w.grab().save(os.path.join(self._repo_root(), "reports",
                                                   "viz_evidence", "viz_attrib.png"))
                    _app = __import__("PyQt5.QtWidgets", fromlist=["QApplication"]).QApplication.instance()
                    if _app is not None:
                        _app.processEvents()
                    import time as _t
                    _t.sleep(1.2)
                except Exception as _e:
                    _log(f"⚠️ 归因演示: {_e}")

            def st_3d():
                _log("🔭 ⑤ 🧭 3D 分层视图…")
                try:
                    self.open_ss_3d()
                    _app = __import__("PyQt5.QtWidgets", fromlist=["QApplication"]).QApplication.instance()
                    if _app is not None:
                        _app.processEvents()
                    import time as _t
                    _t.sleep(1.5)
                    for _w in _app.topLevelWidgets() if _app else []:
                        if _w.__class__.__name__ == "DreamView3D":
                            _w.grab().save(os.path.join(self._repo_root(), "reports",
                                                        "viz_evidence", "viz_3d.png"))
                            break
                except Exception as _e:
                    _log(f"⚠️ 3D 演示: {_e}")

            def st_video():
                _log("🔭 ⑥ 🎥 操作视频 (MLP rollout 播放)…")
                try:
                    self.play_mlp_rollout()
                    _app = __import__("PyQt5.QtWidgets", fromlist=["QApplication"]).QApplication.instance()
                    if _app is not None:
                        _app.processEvents()
                    import time as _t
                    _t.sleep(1.2)
                    for _w in _app.topLevelWidgets() if _app else []:
                        if _w.__class__.__name__ == "MLPRolloutDialog":
                            _w.grab().save(os.path.join(self._repo_root(), "reports",
                                                        "viz_evidence", "viz_video.png"))
                            break
                except Exception as _e:
                    _log(f"⚠️ 视频演示: {_e}")

            _oneshot(self, 60, st_scope)
            _oneshot(self, 90, st_hist)
            _oneshot(self, 120, st_attrib)
            _oneshot(self, 150, st_3d)
            _oneshot(self, 180, st_video)
            _oneshot(self, 220, lambda: (_log("🔭 可视化演示完成: 波形/直方图/归因/3D/视频 均已真实打开并截图"),
                                          on_done() if on_done else None))
        except Exception as _e:
            _log(f"⚠️ 可视化演示启动失败: {_e}")
            if on_done:
                on_done()

    def _run_auto_test(self, node):
        """⚡ Test 节点一键自动测试 (2026-09-04 老倪): 自动搭测试环境 → 自动执行
        全部用例 → 自动出报告 PDF/Excel → scp 上传 datadrive.world
        subprocess 跑 gen_verif_auto_report.py (reportlab 在子进程, 防 worker 线程卡 GUI)
        先跑 GUI 可视化演示段 (真开窗显示波形), 演示完再后台出报告"""
        import threading
        import subprocess as _sp

        def _work():
            try:
                rp = os.path.join(self._repo_root(), "tools", "gen_verif_auto_report.py")
                py = os.path.join(self._repo_root(), "gui-venv311", "bin", "python")
                r = _sp.run([py, rp], capture_output=True, text=True, timeout=240)
                out = (r.stdout or "") + (r.stderr or "")
                pdf = next((l.split("=", 1)[1].strip() for l in out.splitlines()
                            if l.startswith("REPORT_PDF=")), None)
                xlsx = next((l.split("=", 1)[1].strip() for l in out.splitlines()
                             if l.startswith("EXCEL=")), None)
                if r.returncode != 0 or not pdf:
                    self._safe_log(f"⚠️ 自动测试失败: {out[-300:]}")
                    return
                self._safe_log(f"✅ 自动测试完成: {out.splitlines()[0] if out else ''}")
                # 2026-11-12 老倪「全删云端出口」: 报告 PDF/Excel 的 scp 上传与云端链接打印整段删除, 只报本地路径
                for f, tag in ((pdf, "报告 PDF"), (xlsx, "Excel")):
                    if f:
                        self._safe_log(f"📄 {tag} 本地: {f} (云端出口已删除)")
            except Exception as _e:
                self._safe_log(f"⚠️ 一键自动测试异常: {_e}")

        # 🔭 2026-09-04 老倪: 先真实操作窗口演示 (引擎跑+5 类可视化窗口逐个打开显示+截图),
        #   演示完 (~12s) 再后台跑全量用例与报告 — 一键测试全程看得见波形
        self._log("⚡ 一键自动测试: ①可视化演示 (真实开窗显示波形) → ②环境自检/用例 → ③报告 PDF/Excel → scp 上传")
        try:
            self._auto_test_demo(on_done=lambda: threading.Thread(target=_work, daemon=True).start())
        except Exception:
            threading.Thread(target=_work, daemon=True).start()

    def on_show_node_logic(self, node):
        """右键 → 查看/编辑节点逻辑 (node_logic.py ✏️ 可修改区, 保存即生效)"""
        # 🧮 标定层 (2026-09-02 老倪): 双击/右键 → 标定面板 (引力/斥力 + 平衡点), 不是源码编辑器
        # 🧮 潜空间 (2026-09-03 老倪): 同属标定层三域 — 双击同样开标定面板 (含潜空间几何组)
        if "标定层" in node.get("name", "") or "潜空间" in node.get("name", ""):
            try:
                from calibration_dialog import CalibrationDialog
                import importlib.util as _ilu
                _cp = os.path.join(self._repo_root(), "src", "lerobot", "calibration", "calibration_layer.py")
                _spec = _ilu.spec_from_file_location("lerobot.calibration.calibration_layer", _cp)
                _m = _ilu.module_from_spec(_spec)
                _spec.loader.exec_module(_m)
                layer = _m.CalibrationLayer()
                # 当前运行状态 (画布播放中): 从 _ss_tr 取当前步
                stage, speed, residual, contact_p = "接近", 0.0, 0.0, 0.0
                _tr = getattr(self, "_ss_tr", None)
                if _tr is not None and _tr.get("x") is not None and len(_tr["x"]) > 0:
                    _idx = int(min(getattr(self, "_ss_round", 0), len(_tr["t"]) - 1))
                    stage = str(_tr["stage"][_idx]).replace("阶段 ", "")
                    # 🐛 2026-09-03: tr["u_sat"] 是标量范数 (float), 勿当向量 [:3] 索引
                    _us = _tr["u_sat"][_idx] if "u_sat" in _tr else _tr.get("u_sat_vec", [0])[_idx]
                    speed = float(np.linalg.norm(np.asarray(_us, dtype=float)))
                    residual = float(_tr["residual"][_idx])
                    contact_p = float(_tr["contact_p"][_idx])
                dlg = CalibrationDialog(layer, stage=stage, gap=0.0, parent=self, calib_path=_cp)
                self._show_nonmodal(dlg)
                return
            except Exception as _e:
                self._log(f"⚠️ 标定面板打开失败: {_e}")
        dlg = NodeLogicDialog(node.get("name", ""), node.get("type", ""), self)
        self._show_nonmodal(dlg)

    def on_open_calib_table(self, node):
        """🧮 标定表格 (2026-09-02 老倪): 右键标定层节点 → 可编辑表格, 交互编辑引力/斥力参数"""
        try:
            from calibration_dialog import CalibrationTableDialog
            import importlib.util as _ilu
            _cp = os.path.join(self._repo_root(), "src", "lerobot", "calibration", "calibration_layer.py")
            _spec = _ilu.spec_from_file_location("lerobot.calibration.calibration_layer", _cp)
            _m = _ilu.module_from_spec(_spec)
            _spec.loader.exec_module(_m)
            dlg = CalibrationTableDialog(_m.CalibrationLayer(), _cp, parent=self)
            self._show_nonmodal(dlg)
        except Exception as _e:
            self._log(f"⚠️ 标定表格打开失败: {_e}")

    def on_node_params(self, node):
        """右键 → 节点参数框"""
        dlg = BlockParamsDialog(node, None)
        self._show_nonmodal(dlg, on_accept=lambda: self._refresh_node(node))

    def _refresh_node(self, node):
        it = self._items.get(node["id"])
        if it:
            it.update()

    def _current_mode(self):
        """🔀 画布模式开关当前状态 → 'train' | 'infer' | 'real_l2' | None (2026-08-12; 三态 2026-09-18)"""
        for n in self.nodes:
            p = n.get("params", {})
            if p.get("mode") in MODE_ORDER:
                return p["mode"]
        return None

    # ═════════ 🎛 2026-10-27 老倪: 机器人执行器上的 AR / 真机 两个开关 ═════════
    def _exec_sw_live_path(self):
        """exec_switches.json 的落点 (执行侧/面板读同一份)。"""
        d = os.environ.get("ZMAX_DATA_DIR") or os.path.join(
            os.path.expanduser("~"), "zmax", "zmax_data")
        return os.path.join(d, "ss_live", "exec_switches.json")

    def _publish_exec_switches(self, node):
        """把 AR/真机 两个开关的当前值写一份 live json。失败只记日志, 绝不抛 (不拦开关本身)。"""
        try:
            import json as _j
            import time as _t
            p = node.get("params") or {}
            f = self._exec_sw_live_path()
            os.makedirs(os.path.dirname(f), exist_ok=True)
            tmp = f + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                _j.dump({"t": _t.time(),
                         "t_str": _t.strftime("%Y-%m-%d %H:%M:%S"),
                         "node": node.get("id"),
                         "ar_scene": bool(p.get("ar_scene")),
                         "real_auth": bool(p.get("real_auth")),
                         "src": "canvas 🤖 机器人执行器 开关"}, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, f)
            self._log("🎛 开关状态已发布 → %s" % f)
        except Exception as _e:
            self._log("⚠ 开关 live 文件写入失败(不影响开关本身): %s" % _e)

    def on_toggle_ar(self, node):
        """🎛 🤖 机器人执行器 · 左开关 = AR 场景

        老倪 2026-10-27: 「开了就是进 AR 场景控制左右臂, AR 关了就是直接控制机器人」
        状态存 params.ar_scene (画布 JSON = 唯一依据) + 发布 ss_live/exec_switches.json。
        """
        p = node.setdefault("params", {})
        on = not bool(p.get("ar_scene"))
        p["ar_scene"] = on
        it = self._items.get(node.get("id"))
        if it:
            it.update()
        self._save_param_to_flow(node, "ar_scene")
        self._publish_exec_switches(node)
        self._log(("🎛 AR 开关 → 开   进 AR 场景: 左右臂走 ar3d 仿真, **真机不动** (仍需真机开关=开才发)"
                   if on else
                   "🎛 AR 开关 → 关   直接控制机器人 (真机通路; 真机开关=关时照旧不发出)"))
        # 🥽 接上 AR 场景: 开 → 把 8797/ar3d 拉起来 (页面自己轮询 /api/ar/mode 进 AR 模式)
        #    判据脚本会连点它, 用 ZMAX_NO_OPEN=1 抑制弹窗; 离屏/无 DISPLAY 也不弹。
        if on and not os.environ.get("ZMAX_NO_OPEN"):
            try:
                import webbrowser
                _u = "http://127.0.0.1:8797/ar3d"
                if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
                    webbrowser.open(_u, new=2)
                    self._log("🥽 已拉起 AR 场景: %s (页面轮询 /api/ar/mode ⇒ 右臂切仿真臂 + 顶部横幅)" % _u)
                else:
                    self._log("🥽 AR 场景入口(无图形会话, 未自动打开): %s" % _u)
            except Exception as _e:                                      # noqa: BLE001
                self._log("⚠ 打开 AR 场景失败(%s: %s); 手动打开 http://127.0.0.1:8797/ar3d" % (type(_e).__name__, _e))

    def on_toggle_real(self, node):
        """🎛 🤖 机器人执行器 · 右开关 = 真机授权 (默认关)

        老倪 2026-10-27: 「开就是授权发出真正指令, 关了就是不发出; 默认是关的状态」
        真消费点 = ctl_auth 单一唯一依据 (与 8793 工位总览同一个写口), 所以执行器/脚本天然认这一份;
        画布 params.real_auth 只是显示与取证, 不另开第二条授权通路。
        """
        p = node.setdefault("params", {})
        on = not bool(p.get("real_auth"))
        p["real_auth"] = on
        it = self._items.get(node.get("id"))
        if it:
            it.update()
        self._save_param_to_flow(node, "real_auth")
        _ca, _win = "—", 0
        try:
            import ctl_auth as _CA          # tools/ 已在 sys.path (8793/执行器同源)
            if on:
                _r = _CA.grant(ip="canvas", note="画布·机器人执行器 真机开关 开")
                _inf = _CA.info() or {}
                _win = float(_inf.get("left_s") or 0.0)
                _ca = "已授权" if _inf.get("armed") else "已授权(未确认)"
            else:
                _CA.revoke(ip="canvas", note="画布·机器人执行器 真机开关 关")
                _ca = "已撤销"
        except Exception as _e:
            _ca = "ctl_auth 不可用(%s)" % _e
        self._publish_exec_switches(node)
        if on:
            self._log("🎛 真机开关 → 开   授权窗口已开 (%s · 剩余 %.0fs) —— 指令会真的下发, 点关可立刻撤销"
                      % (_ca, _win))
        else:
            self._log("🎛 真机开关 → 关   %s —— 任何指令都不发出 (fail-closed)" % _ca)

    def on_toggle_bridge(self, node):
        """🌉 画布 plan 节点上的桥接开关 (鼠标点节点底部那条) —— 仿真 v_ff → 末端位姿

        老倪 2026-10-18: 「开关, 做在画布 plan 节点上边, 我可以用鼠标控制」
          · 开: 只取 v_ff 的**方向**慢速驱动 plan 节点位姿, 真正输出速度 ≤ cap (硬上限 10mm/s)
          · 关: 只显示按仿真原速积分的位姿, 不驱动
        状态存 params.bridge_vff (画布 JSON = 唯一依据); 控制台 3D 面板的勾选框读同一份。
        """
        p = node.setdefault("params", {})
        on = not bool(p.get("bridge_vff"))
        p["bridge_vff"] = on
        _cap = min(float(p.get("bridge_vff_cap_mms", 10.0) or 10.0), 10.0)
        _dead = float(p.get("bridge_vff_deadband_mms", 3.0) or 3.0)
        it = self._items.get(node.get("id"))
        if it:
            it.update()
        self._save_param_to_flow(node, "bridge_vff")
        self._log(("🌉 桥接开关 → 开   只跟 v_ff 方向 · 输出 ≤%.0fmm/s (硬上限 10) · 死区 %.0fmm/s · 旋转未建模"
                   % (_cap, _dead)) if on else
                  "🌉 桥接开关 → 关   只显示积分位姿, 不驱动")

    def on_toggle_station(self, node):
        """🛰 plan 节点**右侧**的 station 开关 —— station → plan 的唯一入口闸

        老倪 2026-10-25: 「再增加一个一样的开关, 放在节点右侧, 显示 station 连接 / station 断开」
          · 连接 (绿): station 可以把轨迹/点位发进 plan 节点
          · 断开 (红): station 的规划请求一律拒 (fail-closed, 不给静默放行)
        状态存 params.station_link (画布 JSON = 唯一依据); 真消费点在 station 服务侧
        tools/cam_live_stream.py::_station_plan —— 它读同一份画布, 断开即 403 并写明原因。
        """
        p = node.setdefault("params", {})
        on = not bool(p.get("station_link", True))
        p["station_link"] = on
        it = self._items.get(node.get("id"))
        if it:
            it.update()
        self._save_param_to_flow(node, "station_link")
        self._log("🛰 station 通道 → %s   %s" % (
            "连接 (station 可下发轨迹)",
            "断开 (station 规划请求会被拒, fail-closed; 再点一下可接通)" if not on else "再点一下可断开"))

    def on_toggle_src(self, node):
        """🔀 数据源切换 (真机 → 插拔场景 → 摆盘场景 → 真机) — 做在 📦 数据源节点上

        2026-09-16 老倪: 先做成 仿真 ⇄ 真机 两态, 就做在节点上不加连线;
        2026-10-11 老倪: 「原来是 真机/仿真; 现在改成 真机/插拔场景/摆盘场景」⇒ 三态循环。
        真机: 读 Orin 远程只读的真机帧 (TCP 位姿/关节/力/夹爪/图像) → _bypass_obs, _data_source="bypass_real"
        插拔场景: 原来的「仿真」那条算路 (metaworld 演示/前馈数据) + 场景唯一依据切 SS-EPI-CORNER
        摆盘场景: 同一套算路 + 场景唯一依据切 SS-TRAY-PLACE
        """
        p = node.setdefault("params", {})
        cur = _src_norm(p.get("src_state"))
        # 🔀 2026-10-28 老倪: 「从循环改成点开直接选（下拉或四个小按钮）」——
        #   循环切会点过头 (真机→插拔→摆盘→AR 四态, 想切 AR 得点三四次), 改成弹菜单一次选到位。
        nxt = None
        try:
            from PyQt5.QtWidgets import QMenu
            from PyQt5.QtGui import QCursor
            _m = QMenu()
            _acts = []
            for _s in SRC_CYCLE:
                _a = _m.addAction(("✓  " if _s == cur else "     ") + str(SRC_DESC.get(_s, _s)))
                _a.setCheckable(True)
                _a.setChecked(_s == cur)
                _acts.append((_a, _s))
            _m.setTitle("🔀 数据源")
            _r = _m.exec_(QCursor.pos())
            for _a, _s in _acts:
                if _r is _a:
                    nxt = _s
                    break
        except Exception as _e:                                        # noqa: BLE001
            self._log("⚠️ 数据源菜单无法打开 (%s) — 退回落单步切换" % _e)
            nxt = SRC_CYCLE[(SRC_CYCLE.index(cur) + 1) % len(SRC_CYCLE)]
        if not nxt or nxt == cur:
            self._log("🔀 数据源保持「%s」不变" % cur)
            return
        p["src_state"] = nxt
        self._data_source = "bypass_real" if _src_is_real(nxt) else "metaworld"
        _ok, _msg = _apply_src_scene(nxt)
        it = self._items.get(node.get("id"))
        if it:
            it.update()
        self._save_param_to_flow(node, "src_state")
        self._log("🔀 数据源切换 → %s   [_data_source=%s]" % (SRC_DESC[nxt], self._data_source))
        self._log("   %s" % _msg + ("" if _ok else "   ⚠️ 场景唯一依据没切成功, 照实报"))
        # 💾 2026-10-11 老倪: 「你要自动保存这种状态到 proj项目文件中, 下次我可以继续调试」⇒ 状态一变就自动存档
        try:
            import importlib.util as _ilu9
            _sp9 = _ilu9.spec_from_file_location("proj_state", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "proj_state.py"))
            _ps9 = _ilu9.module_from_spec(_sp9)
            _sp9.loader.exec_module(_ps9)
            _r9 = _ps9.save(reason="数据源切换")
            _st9 = _r9.get("state") or {}
            self._log("💾 调试状态已自动存档 → 工程文件 %s (任务 %s · 数据源 %s · 场景 %s)%s"
                      % (os.path.basename(_r9.get("path") or ""), _st9.get("active_task"), _st9.get("src_state"),
                         os.path.basename(_st9.get("scene_dir") or ""),
                         "" if _r9.get("ok") else "  ⚠️ %s" % _r9.get("why")))
        except Exception as _e9:                                                # noqa: BLE001
            self._log("⚠️ 调试状态自动存档失败: %s: %s" % (type(_e9).__name__, _e9))

        # 💾 2026-10-11 老倪: 「你要自动保存这种状态到 proj项目文件中, 下次我可以继续调试」⇒ 状态一变就自动存档
        try:
            import importlib.util as _ilu9
            _sp9 = _ilu9.spec_from_file_location("proj_state", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "proj_state.py"))
            _ps9 = _ilu9.module_from_spec(_sp9)
            _sp9.loader.exec_module(_ps9)
            _r9 = _ps9.save(reason="数据源切换")
            _st9 = _r9.get("state") or {}
            self._log("💾 调试状态已自动存档 → 工程文件 %s (任务 %s · 数据源 %s · 场景 %s)%s"
                      % (os.path.basename(_r9.get("path") or ""), _st9.get("active_task"), _st9.get("src_state"),
                         os.path.basename(_st9.get("scene_dir") or ""),
                         "" if _r9.get("ok") else "  ⚠️ %s" % _r9.get("why")))
        except Exception as _e9:                                                # noqa: BLE001
            self._log("⚠️ 调试状态自动存档失败: %s: %s" % (type(_e9).__name__, _e9))

        # 🎥 2026-09-17 老倪: 输入图像窗口若开着 → 窗口跟着切源
        #   (否则画布已经切到仿真, 窗口还端着一路现场视频; 手动在下拉里切也行, 但容易忘)
        try:
            import yolo_input_viewer as _yiv
            _w = getattr(_yiv.YoloInputViewer, "_cur", None)
            if _w is not None and _w.isVisible():
                # 💻 窗口手动选了「本机摄像头」→ 不动它 (手动源优先, 图像跟画布只对 真机/场景 两路)
                if getattr(_w, "source", "") == "usbcam":
                    self._log("🎥 输入图像窗口当前是「💻 本机摄像头」源 → 不跟随画布数据源切换")
                else:
                    _want = 0 if _src_is_real(p.get("src_state")) else 1
                    if _w.cb.currentIndex() != _want:
                        _w.cb.setCurrentIndex(_want)   # 触发 _switch: 停旧源 → 起新源 → 数据根跟着切
                        self._log("🎥 输入图像窗口跟随切源 → %s"
                                  % ("🧪 仿真 metaworld" if _want else "🎥 真机 RealSense"))
        except Exception:                                                  # noqa: BLE001
            pass
        if _src_is_real(p["src_state"]):
            try:
                import importlib.util as _iu
                path = os.path.join(os.environ.get("ZMAX_REPO_ROOT") or os.path.dirname(os.path.dirname(
                    os.path.dirname(os.path.abspath(__file__)))),
                    "src", "lerobot", "datasets", "bypass_sensor_source.py")
                spec = _iu.spec_from_file_location("bypass_sensor_source", path)
                m = _iu.module_from_spec(spec)
                spec.loader.exec_module(m)
                d = m.read_latest()
                if d.get("ok"):
                    self._bypass_obs = d
                    gaps = [k for k, v in (d.get("gaps") or {}).items() if v]
                    self._log(f"   ├ 机器人位姿: TCP=[{', '.join(f'{x:+.4f}' for x in (d.get('tcp') or []))}] "
                              f"frame={d.get('tcp_frame')} · 姿态四元数={['%.3f' % v for v in (d.get('tcp_quat') or [])]}"
                              f" · 关节 {len(d.get('jpos') or [])} 轴")
                    img = d.get("image") or {}
                    _pubs = d.get("pubs") or {}
                    _camn = _pubs.get("/foundationpose/tray_reference/debug_image")
                    if img:
                        self._log(f"   ├ 图像: {img.get('w')}x{img.get('h')} {img.get('encoding')} "
                                  f"std={img.get('std')} age={img.get('age')}s"
                                  + (f" → {os.path.basename(str(img.get('png')))}" if img.get("png") else ""))
                    elif _camn:
                        self._log(f"   ├ 图像: 话题在线 (发布者 {_camn}: vision_tag) 但产线视觉当前空闲 → 无帧 "
                                  f"(RealSense 彩色话题发布者 {_pubs.get('/realsense/color/image_raw')}: 驱动未装)")
                    else:
                        self._log(f"   ├ 图像: 无发布者 (现场视觉节点未起) · RealSense 发布者 "
                                  f"{_pubs.get('/realsense/color/image_raw')}")
                    self._log(f"   └ 新鲜度 {d.get('age_s')}s · 缺口: {', '.join(gaps) if gaps else '无'}")
                    if d.get("z7") is None:
                        self._log("      ⚠️ 场景几何未示教 → 几何类证据不可得 (拒算不编造)")
                else:
                    self._log(f"   └ ❌ {d.get('reason')}")
            except Exception as e:
                self._log(f"   └ ❌ 真机数据读取失败: {type(e).__name__}: {e}")
        else:
            self._log("   └ 已切回 metaworld 演示数据源 (39D 状态 / 4D 动作)")
        for attr in ("_bypass_view_win", "_z700_signals_win"):
            w = getattr(self, attr, None)
            if w is not None:
                try:
                    w.refresh()
                except Exception:
                    pass

    def _save_param_to_flow(self, node, key):
        """💾 单个 param 写回当前画布 JSON (按节点名匹配; 保持 indent=2 与原文一致)"""
        try:
            path = getattr(self, "_flow_path", None)
            if not path or not os.path.exists(path):
                return
            import json as _j
            flow = _j.load(open(path, encoding="utf-8"))
            for n in flow.get("nodes", []):
                if n.get("name") == node.get("name"):
                    n.setdefault("params", {})[key] = node["params"][key]
                    break
            _j.dump(flow, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
            self._log(f"💾 已保存 {key}={node['params'][key]} → {os.path.basename(path)}")
        except Exception:
            pass

    def _toggle_mode(self, node):
        """🔀 运行模式开关 (2026-08-12 老倪: 训练旁推理模块; 2026-09-18 三态)
        双击循环切换: 📷 推理 → 🚀 训练(仿真 metaworld) → 🎯 真机数据 L2 训练 → 📷 推理
        · 训练族 (训练/真机L2) 激活训练类节点 · 未激活灰显"""
        p = node.setdefault("params", {})
        cur = p.get("mode", "train")
        nxt = MODE_ORDER[(MODE_ORDER.index(cur) + 1) % len(MODE_ORDER)] \
            if cur in MODE_ORDER else MODE_ORDER[1]
        p["mode"] = nxt
        it = self._items.get(node["id"])
        if it:
            it.update()
        self._apply_mode_highlight(nxt)
        self._log(f"🔀 模式切换 → {MODE_LABEL[nxt]}")
        # 🐛 2026-08-19 老倪"选择训练怎么没有提示": 切换后给明确操作引导 + 高亮数据源节点
        if nxt == "real_l2":
            self._log("   ▶ 真机数据 L2 训练模式: 点「▶ 运行」(或双击 📦 数据源) → 打开「🎯 真机数据 L2 训练」面板, "
                      "开始边干边学 (采集真机帧+自动标注 → 训练 → 同口径对照 → 有提升才上在役)")
            self._log("   └ 前置: 真机旁路在跑 (cam_rs 新鲜) · 交付门槛=同口径有提升 · val 只由人工标注构成")
        elif nxt == "train":
            self._log("   ▶ 训练模式: 双击「📦 metaworld 数据源」→ 训练真实模型 (left_right)")
        else:
            self._log("   ▶ 推理模式: 双击「📦 metaworld 数据源」→ 加载真实模型 rollout")
        try:
            src = next((n for n in self.nodes if n.get("params", {}).get("run_env")), None)
            if src is not None:
                self._highlight_node(src, ms=5000)
        except Exception:
            pass
        # 🐛 2026-08-19 老倪"开关不好使": 模式只存内存, 切走切回画布重置回 train
        # → 写回画布 JSON 持久化
        self._save_mode_to_flow(node)

    def _save_mode_to_flow(self, node):
        """💾 模式写回当前画布 JSON (按节点名匹配, 切走切回不丢)"""
        try:
            path = getattr(self, "_flow_path", None)
            if not path or not os.path.exists(path):
                return
            import json as _j
            flow = _j.load(open(path, encoding="utf-8"))
            nm = node.get("name", "")
            for n in flow.get("nodes", []):
                if n.get("name") == nm:
                    n.setdefault("params", {})["mode"] = node["params"]["mode"]
                    break
            _j.dump(flow, open(path, "w", encoding="utf-8"),
                    ensure_ascii=False, indent=2)   # 🐛 2026-09-16: 原 indent=1 会把整个画布 JSON 重排
            self._log(f"💾 模式已保存: {os.path.basename(path)} → {node['params']['mode']}")
        except Exception:
            pass

    def _apply_mode_highlight(self, mode):
        """按模式高亮训练/推理节点: 激活金色边框 + 灰显未激活
        (三态: 📷推理 → 只激活推理类; 🚀训练 / 🎯真机L2 → 激活训练类, 推理类灰显)"""
        for n in self.nodes:
            p = n.get("params", {})
            if p.get("train_gate") or p.get("policy") and n.get("type") == "system" and "训练" in n.get("name", ""):
                p["mode_active"] = "train" if mode in MODE_TRAIN_FAMILY else "off"
            elif p.get("infer_rollout"):
                p["mode_active"] = "infer" if mode == "infer" else "off"
            it = self._items.get(n["id"])
            if it:
                it.update()
        self.canvas._scene.update()

    def on_infer_rollout(self, node):
        """📷 推理模块: 后台加载最新模型 → 仿真插拔 rollout → 评估+视频 (2026-08-12 老倪)
        完成 → 自动发飞书 dataworld 群 (视频 + 文字报告)"""
        p = node.setdefault("params", {})
        frames = p.get("frames", 60)
        self._log(f"📷 推理 (rollout) 开始: 加载最新模型 → 仿真插拔 {frames} 帧评估…")

        def _work():
            import subprocess as _sp
            root = self._repo_root()
            # 🐛 2026-08-30 老倪\"缺少 .venv/bin/python\": 项目无 .venv (GUI 用 gui-venv311,
            # 推理/训练环境在 ~/zmax/venvs/lerobot-venv, torch 2.7.1+cu128 CUDA 可用) → 多候选探测
            py = next((c for c in (os.path.join(root, ".venv", "bin", "python"),
                                   os.path.expanduser("~/zmax/venvs/lerobot-venv/bin/python"),
                                   os.path.join(root, "gui-venv311", "bin", "python"))
                       if os.path.exists(c)), None)
            if not py:
                return False, "缺少推理 python 环境 (需 .venv 或 ~/zmax/venvs/lerobot-venv, 含 torch+CUDA)"
            r = _sp.run([py, os.path.join(root, "tools", "gen_insert_video.py")],
                        capture_output=True, text=True, timeout=600, cwd=root)
            out = (r.stdout or "").strip().splitlines()
            last = out[-1] if out else "?"
            mp4 = os.path.join(root, "reports", "insert_success_demo.mp4")
            if r.returncode == 0 and os.path.exists(mp4):
                self._send_video_to_feishu_async(mp4)
                # 📤 飞书文字报告 (2026-08-12 老倪: 在飞书等报告)
                _msg = "📷 Z700 推理报告\n· 模型: 最新 left_right checkpoint\n· 任务: 仿真插拔 (状态机驱动)\n· 结果: 成功 · 视频已生成\n· 文件: reports/insert_success_demo.mp4"
                self._feishu_send_text_async(_msg)
                return True, "🎬 推理 rollout 完成: reports/insert_success_demo.mp4 (双击 ▶视频 节点可播放)"
            # ❌ 失败: 提示模型质量 (最新模型可能未收敛, 可用 BRAIN_CKPT 回退)
            _hint = " — 最新模型插拔失败(卡阶段), 可换已验收模型重训/或检查训练数据"
            self._log(f"⚠️ 推理失败: {last}{_hint}")
            return False, f"推理失败: {last}"

        self._start_worker(_work, "📷 推理 rollout 进行中…")

    def on_eval_state_space(self, node):
        """📊 模型评估 (状态空间): 后台跑 eval_state_space.py → 稳定性报告
        L2增益/BIBO/自回归谱半径/状态机覆盖 → 终端 + reports/eval_state_space.json + 飞书"""
        p = node.setdefault("params", {})
        self._log("📊 状态空间评估开始: L2增益 → BIBO → 自回归谱半径 → 状态机覆盖 …")

        def _work():
            import subprocess as _sp
            root = self._repo_root()
            # 🐛 2026-08-30: 与 on_infer_rollout 对齐 — 多候选探测推理/评估 python
            py = next((c for c in (os.path.join(root, ".venv", "bin", "python"),
                                   os.path.expanduser("~/zmax/venvs/lerobot-venv/bin/python"),
                                   os.path.join(root, "gui-venv311", "bin", "python"))
                       if os.path.exists(c)), None)
            if not py:
                return False, "缺少评估 python 环境 (需 .venv 或 ~/zmax/venvs/lerobot-venv, 含 torch+CUDA)"
            r = _sp.run([py, os.path.join(root, "tools", "eval_state_space.py"), "0", "1", "2", "3"],
                        capture_output=True, text=True, timeout=600, cwd=root)
            out = (r.stdout or "").strip().splitlines()
            tail = "\n".join(out[-14:]) if out else "?"
            if r.returncode == 0:
                # 📤 飞书报告 (2026-08-12 老倪: 在飞书等报告)
                pdf_path = None
                try:
                    with open(os.path.join(root, "reports", "eval_state_space.json"), encoding="utf-8") as f:
                        rep = json.load(f)
                    _msg = (f"📊 Z700 状态空间稳定性报告\n· 模型: {rep.get('ckpt', '?')}\n"
                            f"· L2增益: {rep['l2_gain']['max']:.4f} ({'✅' if rep['l2_gain']['stable'] else '⚠'})\n"
                            f"· BIBO: 动作≤{rep['bibo']['act_max']:.3f} ({'✅' if rep['bibo']['stable'] else '❌'})\n"
                            f"· 自回归ρ: {rep['autoregressive']['rho']:.4f} ({'✅' if rep['autoregressive']['stable'] else '⚠'})\n"
                            f"· 状态机: 覆盖{rep['state_machine']['coverage']:.0%} 成功率{rep['state_machine']['success_rate']:.0%}\n"
                            f"· 结论: {rep['verdict']}")
                    self._feishu_send_text_async(_msg)
                    # 📄 汇总 PDF 报告生成 + 发飞书 (2026-08-14 老倪: 每图详释+汇总)
                    g = _sp.run([os.path.join(root, ".venv", "bin", "python"),
                                 os.path.join(root, "tools", "gen_report_state_space.py")],
                                capture_output=True, text=True, timeout=120, cwd=root)
                    if g.returncode == 0:
                        cands = sorted(glob.glob(os.path.join(root, "reports", "状态空间稳定性评估报告_*.pdf")),
                                       key=os.path.getmtime)
                        if cands:
                            pdf_path = cands[-1]
                            self._feishu_send_file_work(pdf_path, "pdf",
                                                        "📊 Z700 状态空间稳定性评估报告 (图+公式+数据+结论)")
                except Exception:
                    self._feishu_send_text_async("📊 Z700 状态空间评估完成 (报告见 reports/)")
                return True, ("📊 状态空间评估完成: reports/eval_state_space.json"
                              + (f" + {os.path.basename(pdf_path)}" if pdf_path else ""))
            return False, f"评估失败: {tail.splitlines()[-1] if tail else '?'}"

        self._start_worker(_work, "📊 状态空间评估进行中…")

    def on_eval_report_pdf(self, node):
        """📄 稳定性评估 PDF: 读评估 JSON + 三图 → 汇总报告 PDF → 飞书 (2026-08-14 老倪)"""
        self._log("📄 稳定性评估 PDF 生成中 (九指标+三模块+三图详释)…")

        def _work():
            import subprocess as _sp
            root = self._repo_root()
            g = _sp.run([os.path.join(root, ".venv", "bin", "python"),
                         os.path.join(root, "tools", "gen_report_state_space.py")],
                        capture_output=True, text=True, timeout=120, cwd=root)
            if g.returncode != 0:
                return False, f"PDF 生成失败: {(g.stderr or g.stdout or '?').splitlines()[-1][:120]}"
            cands = sorted(glob.glob(os.path.join(root, "reports", "状态空间稳定性评估报告_*.pdf")),
                           key=os.path.getmtime)
            if not cands:
                return False, "PDF 未产出"
            pdf = cands[-1]
            self._feishu_send_file_work(pdf, "pdf", "📊 Z700 状态空间稳定性评估报告 (图+公式+数据+结论)")
            return True, f"📄 稳定性评估 PDF: {os.path.basename(pdf)} → 飞书"

        self._start_worker(_work, "📄 稳定性评估 PDF 生成中…")

    def on_z_analysis(self):
        """🔍 Z 分析 (2026-08-12 老倪): 一键全面评价 Z700 模型稳定性
        ① 跑 eval_state_space.py (九指标) ② 右侧数据字典切到数学分析 ③ 日志+飞书"""
        self._log("🔍 Z 分析启动: 全面评价 Z700 模型稳定性 (状态空间九指标)…")
        # 右侧数据字典面板切到数学分析视图 (若有)
        try:
            if getattr(self, "model_tree", None):
                self.model_tree.cmb_view.setCurrentIndex(3)  # 🎛 状态空间设计
                self.model_tree.show()
                self.model_tree.raise_()
        except Exception:
            pass
        # 找画布评估节点 (无则用按钮直跑)
        ev = next((n for n in self.nodes if n.get("params", {}).get("eval_state_space")), None)
        if ev is not None:
            self.on_eval_state_space(ev)
        else:
            self._log("⚠️ 画布无 📊 模型评估 (状态空间) 节点 — 请加载 Z700 画布后重试")
        # 飞书预告
        self._feishu_send_text_async("🔍 Z 分析: Z700 模型全面稳定性评估启动 (九指标: L2增益/BIBO/谱半径/状态机/李雅普诺夫/谱范数/接触分离/平滑度)…")

    def _show_internal_detail(self, node):
        """🔬 Z700 内部模块详情 (🐛 2026-08-15 老倪: 双击看各自内容, 原只读提示无内容)
        感知链 → 观测链全景 (YOLO→2D→3D→触觉→Adapter→39D/45D 状态)
        双脑   → 前馈链路 (左脑预测→右脑WM→contact→K_ff 前馈通道)
        状态机 → 各状态表 (5 阶段 Kp/Kd/限幅/误差定义/特征根)
        动作   → 各动作表 (每阶段 u=Kp·e+Kd·ė+u_ff 动作/夹爪/力控)"""
        nm = node.get("name", "")
        p = node.get("params", {})
        # 各阶段增益调度 (画布标定优先, 否则默认表)
        gs = p.get("gain_schedule", {})
        STAGES = [
            {"stage": "接近", "Kp": 2.0, "Kd": 0.3, "limit": [-1.0, 1.0],
             "e_def": "‖hand−peg‖", "act": "u = Kp·e + Kd·ė + u_ff (硬拉回+制动)"},
            {"stage": "抓取", "Kp": 0.1, "Kd": 0.0, "limit": [-1.0, 1.0],
             "e_def": "peg_z − peg_z0", "act": "锁定位置 (act×0.1) + 夹爪闭合 0.6"},
            {"stage": "抬起", "Kp": 0.8, "Kd": 0.0, "limit": [-0.8, 0.8],
             "e_def": "目标高度 0.08m", "act": "z 轴比例上升 (×0.8)"},
            {"stage": "转移", "Kp": 0.6, "Kd": 0.0, "limit": [-0.6, 0.6],
             "e_def": "‖peg−hole‖_xy", "act": "方向归一化 ×0.6 (死区 0.05)"},
            {"stage": "插入", "Kp": 2.0, "Kd": 0.0, "limit": [-0.6, 0.6],
             "e_def": "hole_z − peg_z", "act": "z 比例 ×2.0 限幅 0.6 (防过冲)"},
        ]
        # 物理参数 (从动作节点读标定值)
        act_node = next((n for n in self.nodes
                         if n.get("params", {}).get("z700_internal") and "动作" in n.get("name", "")), None)
        ap = act_node["params"] if act_node else {}
        m2 = ap.get("m", 1.0); b2 = ap.get("b", 2.0); k2 = ap.get("k", 5.0)

        import math as _m
        rows_html = ""
        if "状态机" in nm:
            title = "❖ 状态机 — 5 阶段增益调度表"
            for st in STAGES:
                g = gs.get(st["stage"])
                kp_s = g["Kp"] if isinstance(g, dict) else st["Kp"]
                kd_s = g["Kd"] if isinstance(g, dict) else st["Kd"]
                # 特征根: m·s²+(b+Kd)s+(k+Kp)=0
                a_c, b_c, c_c = m2, b2 + kd_s, k2 + kp_s
                disc = b_c * b_c - 4 * a_c * c_c
                wn = _m.sqrt(c_c / a_c) if c_c > 0 else 0
                zeta = b_c / (2 * _m.sqrt(a_c * c_c)) if a_c * c_c > 0 else 0
                if disc >= 0:
                    pole = f"{-b_c / (2 * a_c):.2f} (实根)"
                else:
                    re_p = -b_c / (2 * a_c)
                    im_p = _m.sqrt(-disc) / (2 * a_c)
                    pole = f"{re_p:.2f}±j{im_p:.2f}"
                rows_html += (
                    f"<tr><td style='color:#ffd700'>{st['stage']}</td>"
                    f"<td>{kp_s:.3f}</td><td>{kd_s:.3f}</td>"
                    f"<td style='color:#9aa4b2'>[{st['limit'][0]:g}, {st['limit'][1]:g}]</td>"
                    f"<td style='color:#58a6ff'>{st['e_def']}</td>"
                    f"<td style='color:#9aa4b2'>ωₙ={wn:.2f} ζ={zeta:.2f} s={pole}</td></tr>")
            html = (f"<h3 style='color:#58a6ff;margin:4px'>❖ 状态机 — 5 阶段增益调度表</h3>"
                    f"<p style='color:#8b949e;font-size:11pt'>每个状态 = 一组特征根 (增益调度: "
                    f"切换阶段即切换特征方程系数)。标定④写入的 gain_schedule 已并入。</p>"
                    f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                    f"<tr style='color:#e6edf3'><th>状态</th><th>Kp</th><th>Kd</th><th>限幅</th>"
                    f"<th>误差定义</th><th>特征根</th></tr>{rows_html}</table>")
        elif "动作" in nm:
            title = "🎮 动作 — 每阶段动作表"
            for st in STAGES:
                g = gs.get(st["stage"])
                kp_s = g["Kp"] if isinstance(g, dict) else st["Kp"]
                kd_s = g["Kd"] if isinstance(g, dict) else st["Kd"]
                rows_html += (
                    f"<tr><td style='color:#3fb950'>{st['stage']}</td>"
                    f"<td style='color:#e6edf3'>{st['act']}</td>"
                    f"<td style='color:#9aa4b2'>Kp={kp_s:.2f} Kd={kd_s:.2f}</td></tr>")
            html = (f"<h3 style='color:#58a6ff;margin:4px'>🎮 动作 — 每阶段动作表</h3>"
                    f"<p style='color:#8b949e;font-size:11pt'>u(t) = Kp·e + Kd·ė + u_ff "
                    f"(u_ff = 前馈加速器输出的速度指令)。夹爪: 抓取闭合 0.6 / 插入保持。</p>"
                    f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                    f"<tr style='color:#e6edf3'><th>阶段</th><th>动作指令</th><th>增益</th></tr>{rows_html}</table>")
        elif "双脑" in nm:
            Kff = p.get("K_ff", 0.2)
            html = (
                f"<h3 style='color:#58a6ff;margin:4px'>🧠 双脑 — 前馈链路</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>前馈 = 左脑预测动作, 在偏差产生前先出力 "
                f"(回路外, 不改极点, 只补静差)</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>环节</th><th>角色</th><th>输出</th></tr>"
                f"<tr><td style='color:#00d4aa'>左脑 MLP</td><td>前馈控制器 u_ff = π(x)</td>"
                f"<td>action 4D = [dx dy dz gripper] · 547K 参数</td></tr>"
                f"<tr><td style='color:#00d4aa'>右脑 WM</td><td>世界模型 x'=f(x,u) (预测下一步)</td>"
                f"<td>next_obs 预测 + contact 概率</td></tr>"
                f"<tr><td style='color:#00d4aa'>contact 判定</td><td>接触阈值 (数据驱动)</td>"
                f"<td>contact_th={p.get('contact_th', 0.5):.2f} — 状态机切换依据</td></tr>"
                f"<tr><td style='color:#ffd700'>前馈增益</td><td>K_ff (画布标定)</td>"
                f"<td>K_ff = {Kff:.3f} → F(s) = K_obs×K_ff 补偿静差</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 前馈物理含义: 即使系统特征解欠阻尼「爱晃」, 前馈给力准/时机好 → 轨迹可无超调 "
                f"(左脑预测在误差产生前先动)</p>")
        elif p.get("neural_kalman"):
            # 🔮 右脑 · 非线性卡尔曼 (2026-08-16 老倪: 脑科学映射)
            A = p.get("A", 0.95); K = p.get("K", 0.5)
            html = (
                f"<h3 style='color:#58a6ff;margin:4px'>🔮 右脑 · 非线性卡尔曼滤波器 (世界模型)</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>经典卡尔曼 = 预测 + 更新; GRU 就是它的非线性黑盒版。</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>卡尔曼组件</th><th>GRU/右脑 对应</th><th>物理含义</th></tr>"
                f"<tr><td style='color:#00d4aa'>状态转移 A</td><td>循环权重 W_hh (隐状态 h_t)</td>"
                f"<td>记住「世界怎么演」= 系统动力学模型</td></tr>"
                f"<tr><td style='color:#00d4aa'>控制输入 B</td><td>action 输入</td>"
                f"<td>动作如何改变世界状态</td></tr>"
                f"<tr><td style='color:#00d4aa'>先验估计</td><td>(h_t₋₁, obs, action) → 潜状态预测</td>"
                f"<td>猜执行动作后世界会变成什么样</td></tr>"
                f"<tr><td style='color:#00d4aa'>观测值</td><td>next_obs / 误差信号</td>"
                f"<td>世界实际变成了什么样</td></tr>"
                f"<tr><td style='color:#00d4aa'>卡尔曼增益 K</td><td>更新门 + 重置门</td>"
                f"<td>自动调节「信预测 vs 信观测」权重</td></tr>"
                f"<tr><td style='color:#ffd700'>先验注入</td><td>ctx_proj (VLM 语义) 初始化 h₀</td>"
                f"<td>带先验的非线性卡尔曼迭代</td></tr>"
                f"<tr><td style='color:#ffd700'>标定参数</td><td>A = {A:.2f} · K = {K:.2f}</td>"
                f"<td>预测强度 / 更新增益</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 输出: out1=状态预测 · out2=contact 概率 — 预测误差大 → 状态机减速/重试</p>")
        elif p.get("neural_cerebellum"):
            # 🧠 左脑 · 小脑 (前馈逆动力学 + 标定参数)
            Kff = p.get("K_ff", 0.2); ag = p.get("act_gain", 0.3); eg = p.get("err_gain", 2.0)
            gt = p.get("gate", 1.0)
            html = (
                f"<h3 style='color:#58a6ff;margin:4px'>🧠 左脑 · 小脑 (前馈逆动力学 + 标定参数)</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>小脑 = 前馈控制 + 感觉-运动映射: "
                f"不依赖漫长反馈回路, 根据当前状态直接算「该用什么力」→ 毫秒级无意识纠偏。</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>项目</th><th>小脑 (神经科学)</th><th>左脑 MLP (工程实现)</th></tr>"
                f"<tr><td style='color:#00d4aa'>功能</td><td>前馈控制 Feedforward</td>"
                f"<td>obs → action 直接映射</td></tr>"
                f"<tr><td style='color:#00d4aa'>标定方式</td><td>配平误差 (攀缘纤维→LTD)</td>"
                f"<td>数据标定: 归一化零偏 + 执行限幅 + 现场微调</td></tr>"
                f"<tr><td style='color:#ffd700'>旋钮① 零偏</td><td>校准零点</td>"
                f"<td>x_mean={p.get('x_mean', 0.0):.2f} · x_std={p.get('x_std', 1.0):.2f} — 换位只更新零偏不重训</td></tr>"
                f"<tr><td style='color:#ffd700'>旋钮② 执行力</td><td>限位器</td>"
                f"<td>act_gain={ag:.2f} (肌肉记忆占比) · err_gain={eg:.2f} (误差纠正) — act=act·act_gain+clip(δ·err_gain)</td></tr>"
                f"<tr><td style='color:#ffd700'>旋钮③ 微调</td><td>小脑手术</td>"
                f"<td>20-30 条示教 → 4090 微调 5min → 热加载 .pt</td></tr>"
                f"<tr><td style='color:#ffd700'>LTD 警戒</td><td>gate 突触抑制</td>"
                f"<td>gate={gt:.2f} — 左脑不准时降 gate (1.0→0.1→0.01)</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 左脑标定 ≠ 调权重: 权重是肌肉记忆 (547K), 标定是数据与执行旋钮 — 见 🔧 左脑标定实验</p>")
        elif p.get("neural_cortex"):
            # 🧭 皮层 · 状态机 (认知决策)
            cth = p.get("contact_th", 0.6); Kp = p.get("Kp", 2.0); th = p.get("thresh", 0.06)
            html = (
                f"<h3 style='color:#58a6ff;margin:4px'>🧭 皮层 · 状态机 (认知决策)</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>前额叶 = 规划与决策: "
                f"卡尔曼只估计「世界在什么状态」, 不决定「该做什么」; 皮层决定何时切换阶段。</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>输入</th><th>来源</th><th>用途</th></tr>"
                f"<tr><td style='color:#00d4aa'>contact 概率</td><td>右脑卡尔曼 out2</td>"
                f"<td>感知异常阻力 → 减速/退出重试</td></tr>"
                f"<tr><td style='color:#00d4aa'>几何误差</td><td>状态机链路</td>"
                f"<td>判断任务是否完成 → 阶段切换</td></tr>"
                f"<tr><td style='color:#00d4aa'>阶段序列</td><td>接近→对位→下降→抓取→抬起→转移→插入→完成</td>"
                f"<td>6 阶段认知规划 (状态机)</td></tr>"
                f"<tr><td style='color:#ffd700'>标定参数</td><td>contact_th={cth:.2f} · Kp={Kp:.2f} · thresh={th:.3f}m</td>"
                f"<td>接触判定阈值 / 阶段P增益 / 几何阈值</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 系统 = 物理约束(小脑) + 学习的非线性卡尔曼(世界模型) + 认知规划器(状态机) — "
                f"不是简单黑箱</p>")
        elif p.get("neural_climbing"):
            # 🧬 攀缘纤维 · 误差警戒
            gth = p.get("gate_th", 2.0); gmin = p.get("gate_min", 0.1)
            html = (
                f"<h3 style='color:#58a6ff;margin:4px'>🧬 攀缘纤维 · 误差警戒 (生物标定机制)</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>人类小脑不用计算角度/力矩, 只用「预测误差」标定自己:</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>生物机制</th><th>LeftRight 对应</th><th>说明</th></tr>"
                f"<tr><td style='color:#00d4aa'>平行纤维 (上下文)</td><td>左脑 MLP 输出</td>"
                f"<td>携带「我猜应该这么做」的预设动作指令</td></tr>"
                f"<tr><td style='color:#00d4aa'>攀缘纤维 (误差信号)</td><td>右脑 contact + 力传感器对比</td>"
                f"<td>力传感器 5N vs 右脑预测 0.5N → 大误差 = 复杂脉冲</td></tr>"
                f"<tr><td style='color:#00d4aa'>复杂脉冲轰击</td><td>误差超阈值</td>"
                f"<td>gate_th={gth:.1f}N — 触发浦肯野细胞 LTD</td></tr>"
                f"<tr><td style='color:#00d4aa'>长时程抑制 LTD</td><td>gate 系数骤降</td>"
                f"<td>gate 1.0 → {gmin:.2f} — 压制错误通路贡献</td></tr>"
                f"<tr><td style='color:#ffd700'>标定参数</td><td>gate_th={gth:.1f}N · gate_min={gmin:.2f}</td>"
                f"<td>误差阈值 / 最大抑制 (3-5 次试错即学会)</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 小脑实时标定: 不需要睡眠巩固, 误差一出现立即在线修正</p>")
        elif p.get("neural_ltd"):
            # 🛡 gate · 突触抑制 (LTD)
            g = p.get("gate", 1.0); go = p.get("gate_off", 0.1); go2 = p.get("gate_off2", 0.01)
            html = (
                f"<h3 style='color:#58a6ff;margin:4px'>🛡 gate · 突触抑制 (LTD)</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>发现左脑预测不准时, 不改 MLP 权重, 瞬间降 gate 强行压制左脑输出影响力:</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>gate 档位</th><th>系数</th><th>语义</th></tr>"
                f"<tr><td style='color:#00d4aa'>全开</td><td>{g:.2f}</td><td>左脑主导 (肌肉记忆正常发挥)</td></tr>"
                f"<tr><td style='color:#00d4aa'>压制</td><td>{go:.2f}</td><td>左脑不准 → 控制权移交物理传感器</td></tr>"
                f"<tr><td style='color:#00d4aa'>完全移交</td><td>{go2:.2f}</td><td>紧急: 完全靠传感器 (物理安全边界)</td></tr>"
                f"<tr><td style='color:#ffd700'>恢复期</td><td>切阶段后复原</td><td>接触安全位置 → gate 恢复 → 左脑继续主导</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 工程类比: 小脑物理锁定错误动作, 强行走完正确后半程</p>")
        elif p.get("neural_alpha"):
            # ⚖️ α 融合层 (置信度旋钮)
            a = p.get("alpha", 0.5); aa = p.get("alpha_approach", 0.3); ai = p.get("alpha_insert", 0.9)
            html = (
                f"<h3 style='color:#58a6ff;margin:4px'>⚖️ α 融合层 (置信度旋钮 — 等效卡尔曼增益)</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>右脑 GRU 是非线性黑箱, 无法直接改 A 矩阵 → "
                f"在「预测值(GRU输出)」和「观测值(传感器)」之间外挂残差加权器:</p>"
                f"<p style='color:#e6edf3;font-size:7.5pt;font-family:Consolas;background:#161b22;padding:8px;border-radius:4px'>"
                f"fused = (1 − α)·pred + α·meas &nbsp;&nbsp;&nbsp; α ∈ [0,1]</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>α 取值</th><th>含义</th><th>适用场景</th></tr>"
                f"<tr><td style='color:#00d4aa'>α → 0</td><td>完全信任世界模型 (预测)</td>"
                f"<td>传感器噪声大 / 瞬态干扰</td></tr>"
                f"<tr><td style='color:#00d4aa'>α → 1</td><td>完全信任传感器 (观测)</td>"
                f"<td>信号平滑准确时</td></tr>"
                f"<tr><td style='color:#ffd700'>增益调度表</td><td>按状态机阶段切换 α</td>"
                f"<td>接近 α={aa:.1f} (靠模型) · 插入 α={ai:.1f} (绝对靠反馈)</td></tr>"
                f"<tr><td style='color:#ffd700'>标定参数</td><td>alpha={a:.2f} (默认)</td>"
                f"<td>像拧电位器一样调, 不用改 GRU 权重</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 状态机 = 宏观决策 (何时切换阶段) · α = 微观信号融合 (怎么相信传感器) — 完整标定闭环</p>")
        elif p.get("neural_calib"):
            # 🔧 左脑标定实验
            html = (
                f"<h3 style='color:#58a6ff;margin:4px'>🔧 左脑标定实验 (标定靠数据不靠权重)</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>左脑是固定 .pt 权重文件, 工程师用三个「数据/执行」旋钮标定:</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>步骤</th><th>操作</th><th>物理含义</th></tr>"
                f"<tr><td style='color:#00d4aa'>① 感知零偏标定</td>"
                f"<td>静止记录 obs → 新 x_mean; 满行程 → x_std</td>"
                f"<td>校准零点: 光模块换位只更新参考坐标 → 输出整体平移 (最快重标定)</td></tr>"
                f"<tr><td style='color:#00d4aa'>② 执行力标定</td>"
                f"<td>调 act_gain (肌肉记忆占比) / err_gain (误差纠正力度)</td>"
                f"<td>限位器: 重物体调小 err_gain 防过冲 / 调大 act_gain 让 MLP 主导</td></tr>"
                f"<tr><td style='color:#00d4aa'>③ 现场微调</td>"
                f"<td>采集 20-30 条示教 → 4090 微调 5min → 热加载 .pt</td>"
                f"<td>小脑急性手术: 物理特性剧变时换新肌肉记忆模板</td></tr>"
                f"<tr><td style='color:#ffd700'>生物对照</td><td>攀缘纤维 → LTD → gate</td>"
                f"<td>误差信号实时警戒: 左脑不准 → gate 骤降压制 (见 🧬/🛡 节点)</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 产物: reports/cerebellum_calib.json + cerebellum_gate.png (误差尖峰→gate 骤降→恢复)</p>")
        else:  # 感知链
            Kobs = p.get("K_obs", 1.0)
            html = (
                f"<h3 style='color:#58a6ff;margin:4px'>🎯 感知链 — 观测链全景 (2D 像素 → 39D/45D 状态)</h3>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>环节</th><th>输入</th><th>输出</th></tr>"
                f"<tr><td style='color:#00d4aa'>YOLO 2D 检测</td><td>相机图像</td>"
                f"<td>hand/peg/hole 2D 像素框 · conf=0.97/0.99/0.98</td></tr>"
                f"<tr><td style='color:#00d4aa'>2D→3D 反投影</td><td>像素 u,v + 手眼矩阵</td>"
                f"<td>peg3D=[0.150 0.730 0.030] (ray→plane)</td></tr>"
                f"<tr><td style='color:#00d4aa'>Marker 触觉</td><td>六维力/标记点</td>"
                f"<td>触觉 4D = [0.15 0.82 0.31 -0.94] (grasp/contact/dir)</td></tr>"
                f"<tr><td style='color:#00d4aa'>State Adapter</td><td>视觉 39D + 触觉 4D</td>"
                f"<td>融合 43D (双帧堆叠) → 45D (+相对向量 2D)</td></tr>"
                f"<tr><td style='color:#ffd700'>观测模型</td><td>y = C·x</td>"
                f"<td>K_obs = {Kobs:.2f} (观测增益, 非 PID 组件)</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"39D 结构 = node_logic.node_obs39 · 坐标=逻辑主线, 图像=背景 (结构条件叠加)</p>")
        # 对话框
        dlg = QDialog(self)
        dlg.setWindowTitle(f"🔬 {nm}")
        dlg.resize(640, 460)
        lay = QVBoxLayout(dlg)
        from PyQt5.QtWidgets import QTextBrowser
        tb = QTextBrowser()
        tb.setHtml(html)
        tb.setStyleSheet("QTextBrowser { background:#0d1117; color:#e6edf3; "
                         "border:1px solid #30363d; font-size:13pt; padding:8px; }")   # 2026-08-25 老倪: 7.5→13pt
        lay.addWidget(tb)
        b_close = QPushButton("关闭")
        b_close.clicked.connect(dlg.accept)
        b_close.setStyleSheet("QPushButton { background:#30363d; color:#fff; border:none; "
                              "border-radius:4px; padding:6px 16px; }")
        lay.addWidget(b_close, alignment=Qt.AlignRight)
        dlg.exec_()

    def _show_state_space_detail(self, node):
        """🧮 状态空间模型节点详情 (2026-08-17 老倪: 状态空间画布双击)
        每层 = 一个状态空间环节: 感知(观测方程) → 并行(前馈/估计) → 决策(调度) → 执行(限幅)"""
        nm = node.get("name", "")
        p = node.get("params", {})
        if p.get("ff_accel"):
            html = (
                f"<h3 style='color:#FFD700;margin:4px'>⚡ 前馈加速器 (原左脑 MLP) — 快路径</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>快慢分离中的「快」: 直接映射, 无递归无延迟, 偏差产生前给力。</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>项</th><th>内容</th></tr>"
                f"<tr><td style='color:#00d4aa'>输入</td><td>obs 43D 统一状态向量</td></tr>"
                f"<tr><td style='color:#00d4aa'>输出</td><td>建议动作 u_ff (权重 30%)</td></tr>"
                f"<tr><td style='color:#00d4aa'>模型</td><td>MLP 547K 参数 — obs→action 直接映射 (原左脑)</td></tr>"
                f"<tr><td style='color:#ffd700'>融合权重</td><td>w_ff = {p.get('w_ff', 0.3):.2f} — 调度器按此比例采纳建议动作</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 快慢分离: 快=前馈加速器(毫秒级, 无迭代) · 慢=状态估计器(递归校正) — 快给建议, 慢给置信</p>")
        elif p.get("kalman_estimator"):
            html = (
                f"<h3 style='color:#87CEEB;margin:4px'>🔮 自适应状态估计器 (原右脑 GRU) — 慢路径</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>慢=递归潜状态 + 卡尔曼预测-校正: 世界模型判断「现在到底在哪」。</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>卡尔曼组件</th><th>GRU 对应</th><th>物理含义</th></tr>"
                f"<tr><td style='color:#00d4aa'>状态转移 A</td><td>循环权重 W_hh</td><td>记住「世界怎么演」= 系统动力学</td></tr>"
                f"<tr><td style='color:#00d4aa'>卡尔曼增益 K</td><td>更新门 + 重置门</td><td>自动调节「信预测 vs 信观测」</td></tr>"
                f"<tr><td style='color:#00d4aa'>先验估计</td><td>(hₜ₋₁, obs, action) → 潜状态</td><td>猜执行动作后世界变成什么样</td></tr>"
                f"<tr><td style='color:#00d4aa'>输出 out1</td><td>潜状态 → 先验动力学预测器</td><td>预测 next_obs</td></tr>"
                f"<tr><td style='color:#00d4aa'>输出 out2</td><td>潜状态 → 状态校正器</td><td>算残差 & 接触概率</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 快慢分离: 慢路径递归校正, 给调度器「置信度」 — 预测误差大 → 降 u_ff 权重, 改信传感器</p>")
        elif p.get("prior_predict"):
            html = (
                f"<h3 style='color:#87CEEB;margin:4px'>📈 先验动力学预测器 — 预测 next_obs</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>状态空间前向: x̂ₖ₋ = A·x̂ₖ₋₁ + B·uₖ (先验 = 还没看传感器就先猜)。</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>项</th><th>内容</th></tr>"
                f"<tr><td style='color:#00d4aa'>输入</td><td>潜状态 (估计器 out1)</td></tr>"
                f"<tr><td style='color:#00d4aa'>输出</td><td>next_obs 预测 → 状态校正器 (残差基准)</td></tr>"
                f"<tr><td style='color:#ffd700'>状态转移</td><td>A ≈ GRU 循环权重 — 世界模型学到的动力学</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 先验 vs 观测的差 = 残差: 残差大 = 世界出乎意料 → 接触/异常信号</p>")
        elif p.get("state_corrector"):
            html = (
                f"<h3 style='color:#FF6B6B;margin:4px'>🧪 状态校正器 — 残差 & 接触概率</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>卡尔曼更新核心: 用观测 z_k 校正先验, 残差 r = z_k − ĥ(x̂ₖ₋) (新信息)。</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>信号</th><th>来源</th><th>含义</th></tr>"
                f"<tr><td style='color:#00d4aa'>残差 r</td><td>z_k − ĥ(x̂ₖ₋)</td><td>传感器反馈 vs 先验预测之差</td></tr>"
                f"<tr><td style='color:#00d4aa'>接触概率</td><td>σ(残差·增益)</td><td>残差大 → 接触/碰撞概率高</td></tr>"
                f"<tr><td style='color:#ffd700'>校正后潜状态</td><td>x̂ₖ = x̂ₖ₋ + K·r</td><td>反馈闭环: 状态被拉回真实</td></tr>"
                f"<tr><td style='color:#ffd700'>输出 out1</td><td>contact + 残差 → 认知调度器</td><td>调度器据此刻阶段切换/否决</td></tr>"
                f"<tr><td style='color:#ffd700'>输出 out2</td><td>校正后潜状态 → 先验预测器</td><td>闭环: 校正结果喂回动力学</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 卡尔曼反馈闭环: 传感器反馈 z_k (物理世界) → 残差 → 校正 → 预测 — 状态空间全程闭环</p>")
        elif p.get("action_modulator"):
            html = (
                f"<h3 style='color:#FF6B6B;margin:4px'>🧭 动作调制器 (原状态机) — 8阶段状态机 + 否决权 + 夹持锁存</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>决策层: 融合建议与证据, 决定阶段切换与动作 — 快路径无权独自行动。</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>输入</th><th>来源</th><th>用途</th></tr>"
                f"<tr><td style='color:#FFD700'>u_ff 建议动作</td><td>前馈加速器 (权重 30%)</td><td>快路径建议, 可被否决</td></tr>"
                f"<tr><td style='color:#FF6B6B'>contact 概率 + 残差</td><td>状态校正器</td><td>慢路径证据: 异常 → 否决 u_ff</td></tr>"
                f"<tr><td style='color:#00d4aa'>阶段切换</td><td>接近→对位→下降→抓取→抬起→转移→插入→完成</td><td>认知规划序列</td></tr>"
                f"<tr><td style='color:#00d4aa'>动作融合</td><td>u = w_ff·u_ff + (1−w_ff)·u_fb</td><td>建议与反馈加权合成</td></tr>"
                f"<tr><td style='color:#ffd700'>否决权</td><td>残差 > 阈值 → 强制减速/重试</td><td>认知层最后拍板</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 三层架构: 感知(观测) → 并行(快慢分离) → 决策(否决权) — 状态空间模型的核心认知</p>")
        elif p.get("sat_limit"):
            html = (
                f"<h3 style='color:#d29922;margin:4px'>🛡 安全执行边界 — 饱和限幅</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>物理安全: 任何融合后的动作先过限幅再下发执行器。</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>项</th><th>内容</th></tr>"
                f"<tr><td style='color:#00d4aa'>输入</td><td>阶段切换与动作融合结果</td></tr>"
                f"<tr><td style='color:#00d4aa'>输出</td><td>物理指令 → 机器人执行器</td></tr>"
                f"<tr><td style='color:#ffd700'>饱和限幅</td><td>速度/力/位置限幅 — 防过冲防碰撞</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 认知层否决权 + 物理限幅 = 双层安全: 决策层看语义, 执行层卡物理</p>")
        elif ("融合定位" in nm) or ("传感器融合" in nm):
            html = (
                f"<h3 style='color:#58a6ff;margin:4px'>📡 融合定位建图 — 视觉 ⊕ 触觉 → 统一状态空间 (+ 建图: ORB + 关键帧/地图点/回环)</h3>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>传感器</th><th>维度</th><th>信息</th></tr>"
                f"<tr><td style='color:#00d4aa'>RGB-D</td><td>视觉</td><td>位置/姿态/深度 (YOLO 2D→3D)</td></tr>"
                f"<tr><td style='color:#00d4aa'>力觉</td><td>六维力</td><td>接触力/力矩</td></tr>"
                f"<tr><td style='color:#00d4aa'>触觉</td><td>Marker</td><td>抓取/接触/方向</td></tr>"
                f"<tr><td style='color:#ffd700'>输出</td><td>43D 统一状态向量</td><td>obs — 全感知融合 (结构条件叠加)</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 43D = 39D 视觉结构 + 触觉 4D (触觉增维) — 时空感知 = 当前帧 + 历史帧时序</p>")
        elif p.get("detection_targets"):
            # 🎯 YOLO 目标检测 — 检测目标清单 (2026-08-20 老倪: 需求说明书 → 22 目标 6 类)
            try:
                import importlib.util as _ilu
                _dp = os.path.join(self._repo_root(), "src", "lerobot", "policies", "yolo_3d", "detection_targets.py")
                spec = _ilu.spec_from_file_location("yolo_3d.detection_targets", _dp)
                _m = _ilu.module_from_spec(spec)
                spec.loader.exec_module(_m)
                _data = _m.load_detection_targets()
                _rows = []
                for t in _data.get("targets", []):
                    _mtr = t.get("metrics", {})
                    _inf = _mtr.pop("推理时间", None)
                    _ms = " / ".join(f"{k} {v}" for k, v in _mtr.items())
                    _rows.append(
                        f"<tr><td style='color:#FFD700'>{t.get('target_id')}</td>"
                        f"<td style='color:#e6edf3'>{t.get('target')}</td>"
                        f"<td>{t.get('category')}</td>"
                        f"<td style='color:#8b949e'>{'、'.join(t.get('objects', [])[:3])}</td>"
                        f"<td style='color:#3fb950'>{_ms}</td>"
                        f"<td>{_inf or '—'}</td></tr>")
                _baseline = " / ".join(
                    f"{b.get('variant')} {b.get('infer_orin_ms')}ms(Orin)" for b in _data.get("model_baseline", []))
                html = (
                    f"<h3 style='color:#FFD700;margin:4px'>🎯 YOLO 目标检测 — 检测目标清单 "
                    f"({len(_data.get('targets', []))} 个 · {p.get('model', 'yolov8s')})</h3>"
                    f"<p style='color:#8b949e;font-size:11pt'>来源: 五大作业场景需求说明书 · "
                    f"指标含 mAP@0.5 / mAP@0.5:0.95 / 准确率 / 位姿误差 / 推理时间</p>"
                    f"<table border='1' cellspacing='0' cellpadding='3' style='border-color:#30363d;font-size:11pt'>"
                    f"<tr style='color:#e6edf3'><th>ID</th><th>检测目标</th><th>类别</th><th>检出对象</th>"
                    f"<th>评价指标</th><th>推理时间</th></tr>{''.join(_rows)}</table>"
                    f"<p style='color:#8b949e;font-size:11pt;margin-top:6px'>📥 点节点右下角「导出」按钮 → Excel "
                    f"(清单+指标定义+模型基线)。模型基线: {_baseline}</p>")
            except Exception as _e:
                html = f"<h3 style='color:#FFD700;margin:4px'>🎯 YOLO 目标检测</h3><p style='color:#f85149'>{_e}</p>"
        elif p.get("task_planner"):
            html = (
                f"<h3 style='color:#a78bfa;margin:4px'>🧠 任务规划器 (LLM) — 慢决策 · 回路外</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>大模型管「想」, 小模型管「动」: 任务开始时规划一次, 不进实时控制回路。</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>项</th><th>内容</th></tr>"
                f"<tr><td style='color:#00d4aa'>输入</td><td>MES 工单 / 自然语言指令 / 场景ID (五大作业场景)</td></tr>"
                f"<tr><td style='color:#00d4aa'>输出</td><td>技能Token序列 [SKILL_xxx] → 🧭动作调制器 (规则校验后)</td></tr>"
                f"<tr><td style='color:#00d4aa'>模型</td><td>Qwen3-7B 可插拔 (llm_url); 未配置走规则拆解 (确定性优先)</td></tr>"
                f"<tr><td style='color:#ffd700'>技能库</td><td>242 条原子技能 (flows/atomic_skill_tokens.json, 9 大类)</td></tr>"
                f"<tr><td style='color:#ffd700'>校验</td><td>非法序列拒绝: Token 必须在库 + 阶段顺序合法</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 源码: src/lerobot/policies/left_right/state_space/planner.py · TaskPlanner</p>")
        elif p.get("exception_reasoner"):
            html = (
                f"<h3 style='color:#f0883e;margin:4px'>🔍 异常推理器 (LLM) — 慢决策 · 回路外</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>状态机阻塞时诊断异常 + 恢复建议 (触发: 连续否决/阶段卡死/未接触)。</p>"
                f"<table border='1' cellspacing='0' cellpadding='4' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>异常分类</th><th>触发条件</th><th>恢复建议</th></tr>"
                f"<tr><td style='color:#ff6b6b'>力控异常</td><td>连续否决 ≥ max_veto</td><td>减速重试 + 复核力阈值</td></tr>"
                f"<tr><td style='color:#ff6b6b'>对准失败</td><td>接近停留 &gt;5s 未接触</td><td>视觉复核孔位坐标 + 重新对准</td></tr>"
                f"<tr><td style='color:#ff6b6b'>插入未到位</td><td>接触但距离超阈值</td><td>复测 + 低力重插</td></tr>"
                f"<tr><td style='color:#ff6b6b'>未接触</td><td>接触概率 &lt;0.3</td><td>检查末端位置与目标坐标</td></tr>"
                f"</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                f"📌 源码: planner.py · ExceptionReasoner (规则诊断, LLM 可插拔)</p>")
        elif p.get("skill_composer"):
            html = (
                f"<h3 style='color:#3fb950;margin:4px'>🛠 技能编排器 (LLM) — 场景驱动</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>五大作业场景定义 → 技能序列 + 参数 (performance 覆盖默认)。</p>"
                f"<table border='1' cellspacing='0' cellpadding='3' style='border-color:#30363d;font-size:11pt'>"
                f"<tr style='color:#e6edf3'><th>场景</th><th>技能链</th><th>力限N</th><th>节拍s</th></tr>")
            try:
                import importlib.util as _ilu
                _sp2 = os.path.join(node_logic._SS_DIR, "planner.py")
                spec = _ilu.spec_from_file_location("state_space.planner", _sp2)
                _pm = _ilu.module_from_spec(spec)
                spec.loader.exec_module(_pm)
                _c = _pm.SkillComposer()
                _nm2 = {s["tokens"]["id"]: s["name"] for s in _c.skills.values()}
                for _sid in _c.scene_by_id:
                    _o = _c.compose(_sid)
                    _pr = _o["params"]
                    _chain = "→".join(t.replace("[SKILL_", "").replace("]", "") for t in _o["sequence"][:6])
                    html += (f"<tr><td style='color:#FFD700'>{_sid}</td>"
                             f"<td style='color:#8b949e'>{_chain}</td>"
                             f"<td>{_pr.get('force_limit')}</td><td>{_pr.get('tact_time')}</td></tr>")
            except Exception:
                pass
            html += ("</table><p style='color:#8b949e;font-size:11pt;margin-top:6px'>"
                     f"📥 点节点右下角「导出」按钮 → Excel (全部任务)。源码: planner.py · SkillComposer</p>")
        else:
            html = (
                f"<h3 style='color:#58a6ff;margin:4px'>🧩 {nm}</h3>"
                f"<p style='color:#8b949e;font-size:11pt'>{p.get('desc', '')}</p>")
        dlg = QDialog(self)
        dlg.setWindowTitle(f"🧮 {nm}")
        dlg.resize(640, 460)
        lay = QVBoxLayout(dlg)
        from PyQt5.QtWidgets import QTextBrowser
        tb = QTextBrowser()
        tb.setHtml(html)
        tb.setStyleSheet("QTextBrowser { background:#0d1117; color:#e6edf3; "
                         "border:1px solid #30363d; font-size:13pt; padding:8px; }")   # 2026-08-25 老倪: 7.5→13pt
        lay.addWidget(tb)
        b_close = QPushButton("关闭")
        b_close.clicked.connect(dlg.accept)
        b_close.setStyleSheet("QPushButton { background:#30363d; color:#fff; border:none; "
                              "border-radius:4px; padding:6px 16px; }")
        lay.addWidget(b_close, alignment=Qt.AlignRight)
        dlg.exec_()

    def on_ff_pd_config(self, node):
        """⚙️ 前馈 PD 参数配置 (增益调度 PID → Z700 内部模块)"""
        mods = [n for n in self.nodes if n.get("params", {}).get("z700_internal")]
        if not mods:
            self._log("⚠️ 请先打开「⚙️ 前馈 PD」顶层系统 (Z700 内部模块在此)")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("⚙️ 前馈 PD 参数配置 (增益调度 PID → Z700 内部)")
        dlg.setMinimumWidth(460)
        lay = QVBoxLayout(dlg)
        title = QLabel("前馈 PD 参数注入 Z700 内部模块 (标定后写回画布)")
        title.setStyleSheet("color:#e6edf3; font-size:7.5pt; font-weight:600;")
        lay.addWidget(title)
        form = QFormLayout()
        spin_map = {}  # (module_id, key) -> QDoubleSpinBox
        for n in mods:
            p = n["params"]
            name = n["name"]
            hdr = QLabel(f"▸ {name}")
            hdr.setStyleSheet("color:#58a6ff; font-size:11pt; font-weight:600; margin-top:6px;")
            form.addRow(hdr)
            keys = [("Kp", 0.1, 10.0), ("K_obs", 0.0, 10.0), ("K_ff", 0.0, 2.0),
                    ("Kd", 0.0, 5.0), ("thresh", 0.001, 0.5)]
            for k, lo, hi in keys:
                if k not in p:
                    continue
                sp = QDoubleSpinBox()
                sp.setRange(lo, hi)
                sp.setSingleStep(0.05 if k != "thresh" else 0.005)
                sp.setValue(float(p.get(k, 0)))
                sp.setDecimals(3 if k == "thresh" else 2)
                form.addRow(f"  {k}", sp)
                spin_map[(n["id"], k)] = sp
            if "limit" in p:
                lim = QLineEdit(",".join(str(x) for x in p["limit"]))
                form.addRow("  limit", lim)
                spin_map[(n["id"], "limit")] = lim
        lay.addLayout(form)
        btns = QHBoxLayout()
        b_run = QPushButton("▶ 运行对比分析")
        b_save = QPushButton("💾 保存标定")
        b_close = QPushButton("关闭")
        for b, st in ((b_run, "background:#1f6feb;"), (b_save, "background:#238636;"),
                      (b_close, "background:#30363d;")):
            b.setStyleSheet(f"color:#e6edf3; padding:6px 14px; border:none; border-radius:4px; {st}")
            btns.addWidget(b)
        lay.addLayout(btns)

        def _apply():
            for n in mods:
                for (mid, k), w in spin_map.items():
                    if mid != n["id"]:
                        continue
                    if k == "limit":
                        try:
                            n["params"][k] = [float(x.strip()) for x in w.text().split(",")]
                        except Exception:
                            pass
                    else:
                        n["params"][k] = w.value()
            self.canvas.update()
            self._log("⚙️ 前馈 PD 参数已标定 → 写回 Z700 内部模块 (感知/双脑/状态机/动作)")
            self._feishu_send_text_async("⚙️ 前馈 PD 参数标定: " +
                " · ".join(f"{n['name'][2:]}: " +
                           ",".join(f"{k}={n['params'].get(k)}" for k in ("Kp", "K_ff", "Kd", "thresh") if k in n["params"])
                           for n in mods))
        b_save.clicked.connect(lambda: (_apply(), self._qmsg_info("⚙️ 前馈 PD", "参数已写回画布模块 ✓")))
        b_run.clicked.connect(lambda: (_apply(), self.on_ff_pd()))
        b_close.clicked.connect(dlg.close)
        dlg.exec_()

    def on_ff_pd(self):
        """⚙️ 前馈 PD 分析 (2026-08-14 老倪): 等效 PID 思想
        状态机=增益调度 P · 限幅=隐性 D(死区/饱和=非线性阻尼) · 左脑=前馈(直接预测动作)
        · 右脑=预测器(预判接触提前减速) — 跑对比仿真 + 图 + 报告"""
        self._log("⚙️ 前馈 PD 分析启动: 增益调度 P + 隐性 D + 前馈预测 → 对比仿真…")

        def _work():
            import subprocess as _sp
            root = self._repo_root()
            r = _sp.run([os.path.join(root, ".venv", "bin", "python"),
                         os.path.join(root, "tools", "ff_pd_analysis.py")],
                        capture_output=True, text=True, timeout=300, cwd=root)
            out = (r.stdout or "").strip().splitlines()
            tail = "\n".join(out[-8:]) if out else "?"
            if r.returncode == 0:
                # 📤 飞书 (2026-08-14 老倪: 在飞书等报告)
                try:
                    with open(os.path.join(root, "reports", "ff_pd.json"), encoding="utf-8") as f:
                        rep = json.load(f)
                    cmp = rep.get("compare", [{}])[0]
                    _msg = (f"⚙️ Z700 前馈 PD 等效分析\n· 结论: {rep.get('verdict', '?')}\n"
                            f"· 纯PD: 到阈值{cmp.get('pd', {}).get('steps', '?')}步 超调{cmp.get('pd', {}).get('overshoot', '?'):.3f}\n"
                            f"· 前馈PD: 到阈值{cmp.get('ff_pd', {}).get('steps', '?')}步 超调{cmp.get('ff_pd', {}).get('overshoot', '?'):.3f}")
                    self._feishu_send_text_async(_msg)
                    cmp_png = os.path.join(root, "reports", "ff_pd_compare.png")
                    if os.path.exists(cmp_png):
                        self._feishu_send_file_work(cmp_png, "png", "⚙️ 前馈 PD vs 纯 PD 误差衰减对比图")
                except Exception:
                    self._feishu_send_text_async("⚙️ Z700 前馈 PD 分析完成 (reports/ff_pd.json)")
                return True, "⚙️ 前馈 PD 分析完成: reports/ff_pd.json + ff_pd_compare.png"
            return False, f"前馈 PD 分析失败: {tail.splitlines()[-1] if tail else '?'}"

        self._start_worker(_work, "⚙️ 前馈 PD 分析进行中…")

    def open_ff_pd_top(self):
        """⚙️ 前馈 PD 顶层系统 (2026-08-14 老倪: Simulink 顶层/子系统层级)
        前馈PD = 顶层总系统: 📡参考输入 → 🔬Z700子系统 → 🖥输出Scope + ⚙️前馈PD分析
        Z700 子系统块: 双击展开 → 加载 Z700 画布 (dual_brain_peg_yolo.json, 原画布不动)
        🐛 2026-08-14: 去掉确认框 (用户点按钮直接打开, 工具按钮要好使)"""
        self.clear()
        flow = os.path.join(self._repo_root(), "flows", "ff_pd_top.json")
        if not os.path.exists(flow) or not self.load_flow_file(flow, confirm=False):
            self._qmsg_info("⚙️ 前馈 PD", "顶层系统画布加载失败")
            return
        self._log("════ ⚙️ 前馈 PD 顶层系统 (Simulink 层级) ════")
        self._log("顶层: 📡参考输入 u(t) → 🔬Z700子系统 → 🖥输出Scope (增益调度PID+前馈 = 总系统)")
        self._log("双击「🔬 Z700 子系统」→ 展开底层 Z700 完整工程 (感知+双脑+状态机+交付)")
        self._log("双击「⚙️ 前馈 PD 分析」→ 前馈vs纯PD对比仿真 + 图")
        self._log("⬅ 在 Z700 子系统内点工具栏「⬅ 返回总系统」恢复顶层")
        _oneshot(self, 300, self._ff_pd_top_hint)

    def _ff_pd_top_hint(self):
        """前馈 PD 顶层加载后气泡引导: 高亮 Z700 子系统块"""
        try:
            sub = next((n for n in self.nodes if n.get("params", {}).get("z700_subsystem")), None)
            if sub is not None:
                self._highlight_node(sub, ms=6000)
                it = self._items.get(sub["id"])
                if it is not None:
                    gp = self.canvas.mapToGlobal(
                        self.canvas.mapFromScene(it.sceneBoundingRect().center()))
                    self._show_bubble(gp, "👆 双击金色高亮「🔬 Z700 子系统」\n→ 进入底层 Z700 完整工程", ms=6000)
        except Exception:
            pass

    # ══════════════ 🗂 独立功能页 (2026-10-11 老倪: 「状态空间 工位总览 3D场景 数据空间 这些按钮,
    #   实际上都是打开独立的功能页面」⇒ 统一成「点按钮 = 开独立页面」, 不占用/不覆盖主画布) ══════════════
    def _src_md5(self, path):
        """文件内容 md5 (判断"画布显示的是不是这份内容") — 读不到返回 None。"""
        try:
            import hashlib
            with open(path, "rb") as f:
                return hashlib.md5(f.read()).hexdigest()
        except Exception:                                                        # noqa: BLE001
            return None

    def _canvas_fingerprint(self):
        """当前画布显示内容指纹: 非 row_bg 节点的 (名字,x,y,w,h) 排序元组 (与文件指纹同口径)。"""
        try:
            rows = []
            for n in (self.nodes or []):
                if n.get("type") == "row_bg":
                    continue
                rows.append((str(n.get("name") or ""), round(float(n.get("x") or 0), 3),
                             round(float(n.get("y") or 0), 3), round(float(n.get("w") or 0), 3),
                             round(float(n.get("h") or 0), 3)))
            return tuple(sorted(rows))
        except Exception:                                                        # noqa: BLE001
            return None

    def _file_fingerprint(self, path):
        """文件里节点几何指纹 (与 _canvas_fingerprint 同口径)。"""
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            rows = []
            for n in (d.get("nodes") or []):
                if n.get("type") == "row_bg":
                    continue
                rows.append((str(n.get("name") or ""), round(float(n.get("x") or 0), 3),
                             round(float(n.get("y") or 0), 3), round(float(n.get("w") or 0), 3),
                             round(float(n.get("h") or 0), 3)))
            return tuple(sorted(rows))
        except Exception:                                                        # noqa: BLE001
            return None

    def _frozen(self, on):
        """冻结/解冻画布重绘: 重建期间不逐帧刷, 解冻后只刷一帧 (老倪 2026-10-11「不要闪烁」)。"""
        targets = []
        try:
            c = getattr(self, "canvas", None)
            if c is not None:
                targets.append(c)
                sc = getattr(c, "_scene", None)
                if sc is not None:
                    targets.extend(list(sc.views()) or [])
        except Exception:                                                        # noqa: BLE001
            pass
        for w in targets:
            try:
                if hasattr(w, "setUpdatesEnabled"):
                    w.setUpdatesEnabled(not on)
            except Exception:                                                    # noqa: BLE001
                pass
        if not on:
            try:
                self.canvas._scene.update()
            except Exception:                                                    # noqa: BLE001
                pass

    def normalize_after_load(self, persist=True, reason="normalize_after_load"):
        """**加载后归一 (两个入口同一套)** —— 老倪 2026-10-11「两个入口走同一套加载后归一」

        ① 节点尺寸规则: load_flow_file 内已按 DW/DH(280x110) 撑开 (JSON 里 160x68 只是输入)
        ② 按行重排: `_relayout_row_gaps()` 按 y 分桶把同行节点推到"前一个右缘+56"
        ③ **几何落盘回唯一依据**: 只把 x/y/w/h 写回 (其余字段以磁盘为准, 不污染唯一依据) ⇒ 唯一依据==屏幕
           收敛后幂等 (第二次加载不再产生差异), 从此「🧮状态空间」路 与「📂加载工程文件」路结果一致。
        返回 {relayout_moved, persisted, fields, backup, path}
        """
        out = {"relayout_moved": 0, "persisted": False, "fields": 0}
        try:
            before = {n.get("id"): (n.get("x"), n.get("y")) for n in self.nodes}
            self._relayout_row_gaps()
            out["relayout_moved"] = sum(1 for n in self.nodes
                                        if before.get(n.get("id")) != (n.get("x"), n.get("y")))
        except Exception as e:                                                   # noqa: BLE001
            self._log("⚠️ 加载后归一: 按行重排失败 %s: %s" % (type(e).__name__, e))
        if not persist:
            return out
        try:
            import project_file as _pj
            flows = _pj._flows()
            path = flows.canvas_path()
            with open(path, encoding="utf-8") as f:
                disk = json.load(f)
            # ⚠️ 必须按 **name** 配对: load_flow_file 给画布里的节点分的是新 id (id_map),
            #    与文件里的 id 不同 ⇒ 按 id 配对会全部落空 (fields 永远 0, 归一形同虚设)。
            def _key(n):                                   # row_bg(行背景)不参与归一
                return str(n.get("name") or "")
            ondisk = {}
            for n in (disk.get("nodes") or []):
                if n.get("type") != "row_bg":
                    ondisk.setdefault(_key(n), []).append(n)
            fields = 0
            for n in self.nodes:                       # 只同步几何, 不回写会话/状态类字段
                if n.get("type") == "row_bg":
                    continue
                lst = ondisk.get(_key(n)) or []
                d = lst.pop(0) if lst else None            # 同名多个按顺序一一对应
                if d is None:
                    continue
                for k in ("x", "y", "w", "h"):
                    if k in n and d.get(k) != n.get(k):
                        d[k] = n.get(k)
                        fields += 1
            out["fields"] = fields
            if fields:
                p, bak = flows.save_canvas(disk, reason=reason)
                out.update({"persisted": True, "path": p, "backup": bak})
                self._log("🗂 加载后归一: 几何收敛 %d 处 → 已写回画布唯一依据 (备份 %s)"
                          % (fields, os.path.basename(str(bak))))
            else:
                self._log("🗂 加载后归一: 唯一依据与屏幕已一致, 无需写盘")
        except Exception as e:                                                   # noqa: BLE001
            self._log("⚠️ 加载后归一: 写回唯一依据失败(画布不受影响) %s: %s" % (type(e).__name__, e))
        # 🧮 记账: 把"该文件内容的归一后状态"存下来 ⇒ 同一份文件再点按钮 = 零重绘 (不闪烁)
        try:
            import project_file as _pj2
            self._norm_md5 = self._src_md5(_pj2._flows().canvas_path())
            self._loaded_src_md5 = self._norm_md5            # 此刻画布内容 == 该唯一依据
            self._loaded_src = os.path.abspath(_pj2._flows().canvas_path())
        except Exception:                                                        # noqa: BLE001
            self._norm_md5 = None
        try:
            self._norm_fp = self._canvas_fingerprint()
        except Exception:                                                        # noqa: BLE001
            self._norm_fp = None
        return out

    def open_monitor_window(self):
        """📈 实时监控 → 打开【独立功能页】(2026-10-11 老倪: 「增加 实时监控 按钮, 打开实时监控的独立的功能页」)

        独立进程 (= tools/gui/canoe_graphic.py 自开窗口), 与控制台进程隔离, 不占控制台页面;
        已有窗口时脚本只置顶, 不重复开。首屏默认只显示 3D 场景数据 (与 3D场景 同源快照)。
        """
        import subprocess as _sp
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "open_graphic_window.sh")
        if not os.path.exists(script):
            self._qmsg_info("📈 实时监控", "缺启动脚本:\n%s" % script)
            return
        # 🔴 2026-10-11 实测根因: 控制台进程带着 QT_QPA_PLATFORM=xcb 起, 子进程里 Qt 会去
        #   gui-venv311/.../cv2/qt/plugins 找 xcb 插件 ⇒ 找不到就整进程退出 (实测日志:
        #   'Could not load the Qt platform plugin "xcb" ... This application failed to start'),
        #   看着就是"点了实时监控没反应"。手动从干净 shell 跑同一脚本却正常 ⇒ 差别只在 env。
        #   ⇒ 子进程 env 去掉这几个平台/插件变量 (让 Qt 自己探测), 并顺带修 DBUS/XDG (浏览器同款)。
        try:
            env = _zmax_sane_env()
        except Exception:                                                       # noqa: BLE001
            env = dict(os.environ)
        for _k in ("QT_QPA_PLATFORM", "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_PLUGIN_PATH"):
            env.pop(_k, None)
        env.setdefault("DISPLAY", ":0")
        try:
            _sp.Popen(["bash", script], env=env, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,
                      start_new_session=True)
            self._log("📈 实时监控: 已请求打开独立功能页 (信号分析; 已有窗口则只置顶)")
        except Exception as e:                                                   # noqa: BLE001
            self._qmsg_info("📈 实时监控", "打开失败\n\n%s: %s" % (type(e).__name__, e))

    def open_state_space(self):
        """🧮 状态空间模型画布 (2026-08-17 老倪: 按流程做状态空间新按钮 — 打开模型画布)
        融合定位建图 (视觉 ⊕ 触觉 → 统一状态空间 43D obs; 兼建图)
        并行处理层 (快慢分离: 前馈加速器 MLP + 自适应状态估计器 GRU → 预测/校正)
        认知决策层 (动作调制器握否决权 → 安全执行边界)
        执行层: 机器人执行器 → 物理世界 → 卡尔曼反馈闭环 (z_k → 状态校正)
        """
        # 🚫 2026-10-11 老倪: 「我已经加载了状态空间的工程 proj 文件, 再点击画布的状态空间按钮, 屏幕又闪烁了好几下。
        #   不是同一个源头么? 不要闪烁」——根因: 这条腿**无条件** clear() → 逐个重建 89 节点 → 再按行重排,
        #   每一步都重绘 (整屏空 → 半成品 → 节点挪位) 就是"闪烁好几下"; 而画布上实际已经是同一份文件的归一状态。
        #   修法: ① 已是"该文件内容的归一后状态"⇒ 直接不重建 (零重绘, 只落一行日志);
        #         ② 真要重建 (换了文件/几何确实需归一) ⇒ 全程冻结重绘, 最后只刷一帧 ⇒ 只有一次"到位置", 不再闪。
        flow = _flows_path("state_space_obs.json")          # v5.15.8: 多候选定位 (修"画布加载失败")
        _md5 = self._src_md5(flow)
        _fp = self._canvas_fingerprint()
        if (self.nodes and _md5 is not None and _md5 == getattr(self, "_norm_md5", None)
                and _fp is not None and _fp == getattr(self, "_norm_fp", None)):
            self._log("🧮 状态空间: 画布已在显示同一份工程 (唯一依据 md5 %s… · %d 节点几何==归一后状态) ⇒ 不重建, 零闪烁"
                      % (_md5[:8], len(self.nodes)))
            self._l5_start_poll(1000)                        # 幂等: 保证状态轮询还在跑
            return
        _ok = False
        self._frozen(True)
        try:
            self.clear()
            if os.path.exists(flow) and self.load_flow_file(flow, confirm=False):
                _ok = True
        finally:
            self._frozen(False)
        if not _ok:
            self._qmsg_info("🧮 状态空间", "状态空间模型画布加载失败")
            return
        self._log("════ 🧮 状态空间模型 (时空感知 → 并行认知 → 决策执行 → 物理闭环) ════")
        self._log("融合定位建图: 📡视觉(YOLO→2D→3D) ⊕ 触觉4D ⊕ 外观质量 → 🧩统一状态空间 43D obs")
        self._log("并行处理层 (快慢分离): ⚡前馈加速器(原左脑MLP, u_ff权重30%) ‖ 🔮自适应状态估计器(原右脑GRU)")
        self._log("   └ 📈先验动力学预测器(预测next_obs) → 🧪状态校正器(残差&接触概率)")
        self._log("认知决策层 (握有否决权): 🧭动作调制器(原状态机, 8阶段状态机: 接近→对位→下降→抓取→抬起→转移→插入→完成) → 🛡安全执行边界(饱和限幅)")
        self._log("执行层: 🤖机器人执行器 → 🌍物理世界 → z_k传感器反馈 → 🧪状态校正器 (卡尔曼校正闭环)")
        # 2026-08-25 老倪: 节点放大后按行重排, 避免紧贴/重叠;
        # 2026-10-11: 抽成 normalize_after_load() ⇒ 与「文件→加载工程文件」同一套归一 + 几何落盘(唯一依据==屏幕)
        self.normalize_after_load(reason="open_state_space")
        _oneshot(self, 300, self._state_space_hint)
        # 🚩 2026-09-28 老倪第 3 次投诉「点击运行没反馈」: **画布一打开就挂 L5 状态轮询**。
        #   原来只有"从画布点运行"那条路才建 QTimer ⇒ 闭环是在别处/上一个进程起的时,
        #   画布(他正看的界面)永远不刷新, 他当然什么都看不见。常驻 1s, 幂等。
        self._l5_mark_open()      # 🚫 打开工程这一刻记基线: 打开时就有的旧失败不播报 (老倪 2026-09-28)
        self._l5_start_poll(1000)

    def open_ar_page(self):
        # 🔴 2026-11-08 Windows 完整功能: 本机自带 tcp_ar_server.py(:8797) ⇒ 没起就拉起来再开页面
        if os.name == "nt":
            try:
                import local_services as _ls
                _ok, _why = _ls.ensure("tcp_ar_server.py", 8797, timeout=25.0)
                self._log("🥽 AR 3D(本机服务): %s" % _why)
                # 🦾 页面里的双臂骨骼来自本机 8802(/bones.json) —— 后台拉起来, 不拖慢开页面;
                #   页面自己轮询 /api/sim_bones, 服务就位后机器人就出现(老倪 2026-11-09)。
                try:
                    import threading as _th
                    _th.Thread(target=lambda: _ls.ensure(
                        "ar_scene_render_server.py", 8802, timeout=30.0,
                        extra=("--port", "8802", "--hz", "8", "--phys-hz", "50",
                               "--render-hz", "20")), daemon=True).start()
                except Exception:                                           # noqa: BLE001
                    pass
                import webbrowser as _wb
                _wb.open("http://127.0.0.1:8797/ar3d")
            except Exception as _e:                                          # noqa: BLE001
                self._log("❌ AR 3D(本机服务) 失败: %r" % (_e,))
            return
        """🥽 工具栏「AR」: 打开 AR 页面 = http://10.163.146.78:8793/ar (浏览器直开)。

        老倪 2026-10-19: 「画布的 AR按钮, 也要换成 http://10.163.146.78:8793/ar」
        —— 不再走控制台内嵌的 QWebEngineView: 内嵌窗口被判 hidden 时页面只有 1fps,
           而且控制台主线程一忙(建页/绘图)滚轮和点击整段丢事件, 现场就是「卡 / 没以前好使」。
           8793 的 /ar 是 302 → 8797/ar(AR 唯一依据), 入口地址保持他记的这一个。
        """
        try:
            sys.path.insert(0, os.path.join(self._repo_root(), "tools", "gui"))
            import ss_dreamview as _sd                                          # noqa: PLC0415
        except Exception as _e:                                                 # noqa: BLE001
            self._log("⛔ AR 不可用 (ss_dreamview 导入失败): %r" % (_e,))
            return None
        if not getattr(self, "_ar_bus_wired", False):
            try:
                _sd.ar_status_bus().msg.connect(self._ar_status)
                self._ar_bus_wired = True
            except Exception:                                                   # noqa: BLE001
                self._ar_bus_wired = False
        self._log("🥽 正在打开 AR: %s" % _sd.ar_page_url())
        try:
            return _sd.ar_launch()
        except Exception as _e:                                                 # noqa: BLE001
            self._log("⛔ AR 启动失败: %r" % (_e,))
            return None

    def open_se3_board(self):
        """🔷 工具栏「SE(3)」: 打开 SE(3) 分层几何看板 http://192.168.23.50:8815/。

        老倪 2026-11-20: 「http://192.168.23.50:8815/ 做一个 SE3按钮, 放到画布工具栏」。
        取向与 🔦 光纤 一致 (实测过的路径):
          · **非阻塞**: 点击立刻返回, 探活/拉服务/出窗全在后台线程;
          · 走 `_open_page_window`(独立 snap profile) ⇒ 不会被已开的 chromium 吞成后台标签;
          · 8815 没监听时 `systemctl start zmax-se3-geom` 起一次再开; 起不来只在日志里说清。
        """
        import threading as _th
        _url = "http://192.168.23.50:8815/"

        def _run():
            import socket
            import subprocess
            import time as _t
            ok = False
            for _h in ("127.0.0.1", "192.168.23.50"):
                try:
                    _s = socket.create_connection((_h, 8815), timeout=1.2)
                    _s.close()
                    ok = True
                    break
                except Exception:                                        # noqa: BLE001
                    continue
            if not ok:
                self._log("🔷 SE(3) 看板 8815 未监听 → 拉起 zmax-se3-geom")
                try:
                    subprocess.run(["systemctl", "start", "zmax-se3-geom"],
                                   timeout=25, capture_output=True)
                    _t.sleep(1.5)
                except Exception as _e:                                  # noqa: BLE001
                    self._log("❌ 拉起 zmax-se3-geom 失败: %r" % (_e,))
            self._log("🔷 SE(3) 分层几何看板 → %s" % _url)
            try:
                _ok, _why = self._open_page_window(_url, "se3board", "zmax-se3", "se3")
                if not _ok:
                    self._log("❌ SE(3) 出窗失败: %s" % (_why,))
            except Exception as _e:                                      # noqa: BLE001
                self._log("❌ SE(3) 打开异常: %r" % (_e,))

        _th.Thread(target=_run, daemon=True).start()

    def open_fiber_page(self):
        # 🔴 2026-11-08 Windows 完整功能: 光纤工艺卡与 AR 同一个服务(8797), 没起就拉起来
        if os.name == "nt":
            try:
                import local_services as _ls
                _ok, _why = _ls.ensure("tcp_ar_server.py", 8797, timeout=25.0)
                self._log("🔦 光纤(本机服务): %s" % _why)
                import webbrowser as _wb
                _wb.open("http://127.0.0.1:8797/autoLight")
            except Exception as _e:                                          # noqa: BLE001
                self._log("❌ 光纤(本机服务) 失败: %r" % (_e,))
            return
        """🔦 工具栏「光纤」: 打开光纤端面检测工艺卡 = http://10.163.146.78:8797/autoLight。

        老倪 2026-10-22: 「还得增加 光纤 按钮, 自动打开 …/autoLight」。
        实现取向(与 🥽 AR 的差别, 都是实测过的):
          · **非阻塞**: 点击立刻返回, 出窗/搬屏/探活全在后台线程, 控制台主线程不睡;
          · 走 `_open_page_window`(总览页那条路): 独立 snap profile ⇒ 不会被已在跑的
            chromium 吞成后台标签(用户看到的是"点了没反应"), 出窗后搬回控制台这块屏并置前;
          · 8797 没起时后台 `ar_server_ctl.sh start` 起一次再开, 失败只在日志里说清。
        """
        import threading as _th
        # 🔴 2026-10-26: 原来预先固定 "http://10.163.146.78:8797/autoLight" —— 换网/换热点后必然无法打开
        #    (与 AR 按钮同一条坑)。主机按当前默认路由网卡现算, ZMAX_AR_URL 覆盖时取其 host。
        try:
            from ss_dreamview import ar_page_url as _ar_page_url
            _host = _ar_page_url().split("//", 1)[-1].split("/", 1)[0].split(":")[0]
        except Exception:                                                      # noqa: BLE001
            _host = ""
        _url = "http://%s:8797/autoLight" % (_host or "127.0.0.1")

        def _bg():
            try:
                import urllib.request as _u
                try:
                    with _u.urlopen("http://127.0.0.1:8797/api/cams", timeout=2) as _r:
                        _up = 200 <= int(getattr(_r, "status", 200) or 200) < 300
                except Exception:                                              # noqa: BLE001
                    _up = False
                if not _up:
                    self._log("🔦 8797 没起 ⇒ 后台起一次 AR 服务")
                    import subprocess as _sp
                    _sp.Popen(["bash", os.path.join(self._repo_root(), "tools", "ar_server_ctl.sh"), "start"],
                              cwd=self._repo_root(), stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,
                              start_new_session=True)
                    import time as _t
                    for _ in range(20):
                        _t.sleep(1)
                        try:
                            with _u.urlopen("http://127.0.0.1:8797/api/cams", timeout=2):
                                break
                        except Exception:                                      # noqa: BLE001
                            continue
                _ok, _how = self._open_page_window(_url, "光纤", "zmax_fiber_profile", "🔦 光纤:")
                self._log(("✅ " if _ok else "⚠️ ") + "光纤工艺卡: " + str(_how) + " · " + _url)
            except Exception as _e:                                            # noqa: BLE001
                try:
                    self._log("⛔ 光纤页面打开失败: %r" % (_e,))
                except Exception:                                              # noqa: BLE001
                    pass

        self._log("🔦 正在打开光纤工艺卡: %s" % _url)
        _th.Thread(target=_bg, name="open-fiber", daemon=True).start()
        return True

    def _ar_status(self, msg):
        """AR 后台线程的状态回贴 (只写日志, 任何异常都不许冒泡到 Qt 槽)。"""
        try:
            self._log(str(msg))
        except Exception:                                                       # noqa: BLE001
            pass

    def open_ss_3d(self, on_top=True, level=None):
        """🧭 打开 Apollo 风格 3D 分层视图 (2026-08-25 老倪)
        on_top: True=手动点按钮(置顶防被视频窗遮挡); False=运行后自动弹出(不抢画布, 防画布黑屏)
        level: 'L2'/'L3'/'L4' → 按档位预设图层 + 标题标注 (2026-09-13 老倪: 三个档位各一个 dreamview 窗口)

        🧭 2026-10-15 老倪三产品分工: **量产档 (550C) 不开 3D 场景** (稳定性优先, 现场只用远程旁路)。
        判断调一处唯一依据 tools/zmax_profile.py::gui_on('scene_3d'); 调试档 550B 全开 ⇒ 行为不变。"""
        try:
            sys.path.insert(0, os.path.join(self._repo_root(), "tools"))
            import zmax_profile as _zp                                          # noqa: PLC0415
            if not _zp.gui_on("scene_3d"):
                print("🚫 3D 场景: 本产品档不启用 —— %s" % _zp.summary())
                try:
                    self._log("🚫 3D 场景在本产品档关闭 (量产档稳定性优先: 只用远程旁路)")
                except Exception:                                               # noqa: BLE001
                    pass
                return
        except Exception as _e:                                                 # noqa: BLE001
            print("[3D] 产品档位读取失败 (按开保障):", _e)
        try:
            from ss_dreamview import DreamView3D, load_episode
            import ss_dreamview as _DV
        except Exception as e:
            try:
                import sys
                if getattr(sys, "frozen", False):
                    # 2026-08-26: exe 旧版没打 pyqtgraph/PyOpenGL (v3.2.3 已修复, 升级即可)
                    hint = ("当前 exe 是旧版, 缺 3D 渲染组件 (pyqtgraph)。\n"
                            "请用「关于 → 🔄 检查更新」升级到最新版 exe。")
                else:
                    hint = (f"源码模式缺 3D 渲染依赖:\n"
                            f"pip install pyqtgraph PyOpenGL\n\n({e})")
                self._qmsg_info("🧭 3D 视图", f"3D 视图加载失败: {hint}")
            except Exception:
                pass
            return
        try:
            # 🔴 qt-gl 坑 1: 全进程只允许一个 GL 视图。Sim&Real 页里已经内嵌了一个 DreamView3D
            #    ⇒ 这里必须复用 (拎成独立窗口), 绝不能新建第二个 (新建 = 空白)。
            _live = _DV.live_dreamview()
            if _live is not None:
                try:
                    _live.setParent(None)
                    _live.setWindowFlags(Qt.Window if hasattr(Qt, "Window") else _live.windowFlags())
                    _live.setWindowTitle("3D场景")
                    _live.resize(1300, 900)
                    _live.show()
                    _live.raise_()
                    _live.activateWindow()
                except Exception:                                               # noqa: BLE001
                    pass
                # 🔴 2026-10-12 老倪「信号分析运行啊，动起来」——真根因(实测):
                #   这条**提前 return 的复用分支**原来是唯一没登记进 `_ss_3d_windows` 的路径
                #   (新建分支在下面 append, 复用分支在 14098 靠遍历它; 而"把 Sim&Real 页里内嵌的
                #    live DreamView 拎成独立窗口"这条走的就是这里 ⇒ 窗口不在册)。
                #   后果: `_ss_tick` 每 tick 的 `for w in _ss_3d_windows: w.set_frame(idx)` 跳过它
                #   ⇒ 3D 面板不渲染播放帧 ⇒ **它内部唯一的发布者 publish_trace_live 不写**
                #   ⇒ zmax_data/ss_live/trace_live.json 停在上一轮(帧龄 800s+) ⇒ 实时监控·信号分析
                #   永远显示"停下的那一刻"(看着就是"不动")。修: 这条分支照样登记 + 绑 module + 换轨迹。
                try:
                    if not hasattr(self, "_ss_3d_windows"):
                        self._ss_3d_windows = []
                    if getattr(_live, "module", None) is not self:
                        _live.module = self
                    # 轨迹换了要重建场景 (同一窗口/同一 GL 上下文, shader 有效)
                    # ⚠️ 这里**不能**用后面才赋值的局部名 `tr`(Pyright: unbound) ⇒ 用 self._ss_tr
                    _tr_now = getattr(self, "_ss_tr", None)
                    if _tr_now is not None and getattr(_live, "tr", None) is not _tr_now:
                        _live.set_trajectory(_tr_now)
                    if getattr(_live, "_cam_watch", None) is not None \
                            and not _live._cam_watch.isActive():
                        _live._cam_watch.start(50)
                    if _live not in self._ss_3d_windows:
                        self._ss_3d_windows.append(_live)
                    self._log("🧭 3D 视图(复用 Sim&Real 内嵌 live DreamView)已登记到播放同步列表 "
                              "⇒ 运行/播放会逐帧喂帧 (信号分析波形跟着动)")
                except Exception as _e:                                         # noqa: BLE001
                    self._log(f"⚠️ 3D 复用分支登记失败(信号分析可能不刷新): {_e}")
                return _live
        except Exception:                                                       # noqa: BLE001
            pass
        # 🎯 2026-09-02 老倪「3D 显示状态与程序执行状态一致」: 优先用当前程序执行的轨迹
        #   (▶运行产生的 sim.run() tr) — 3D 逐帧跟随 GUI 播放, 不再独立播离线 episode。
        #   没运行过才退回操作视频同源 episode (保持 3D 与视频同源能力)。
        tr = getattr(self, "_ss_tr", None)
        if tr is not None and tr.get("x") is not None and len(tr["x"]) > 1:
            tr = dict(tr)                    # 复制后打源标记, 不污染引擎轨迹
            tr["_viz_src"] = "run"
            self._log(f"🧭 3D 视图数据源: 程序执行轨迹 (sim.run() {len(tr['x'])} 步 — "
                      f"播放/调试到哪一步, 3D 显示到哪一步)")
        else:
            tr = None
            ep, meta = load_episode()
            if ep is not None:
                tr = dict(ep)
                tr["_viz_src"] = "episode"
                self._log(f"🧭 3D 视图数据源: 操作视频同源 episode "
                          f"(metaworld seed={meta.get('seed')} · {meta.get('steps')} 步 · "
                          f"终态 {meta.get('stage_final')} · 相机 corner2 外参精确对齐 — "
                          f"⚠️ EPISODE 回放(预录); 先 ▶运行 后 3D 转本次程序轨迹同步)")
            else:
                tr = getattr(self, "_ss_tr", None)
                if not tr or not tr.get("x"):
                    try:
                        self._qmsg_info("🧭 3D 视图",
                                        "还没有轨迹数据。\n\n① 点「🧮 状态空间」画布里的「▶ 运行」跑一次仿真, 或\n"
                                        "② 跑 tools/gen_ss_metaworld_episode.py 生成与操作视频同源的 episode。")
                    except Exception:
                        pass
                    return
                self._log("🧭 3D 视图数据源: 状态空间 numpy 引擎 (未找到同源 episode trace, "
                          "轨迹与操作视频不同源 — 跑 tools/gen_ss_metaworld_episode.py 可同源)")
        # 🔁 复用已打开窗口 — 🐛 2026-08-28 老倪「第二次打开场景背景没了」根因:
        #   pyqtgraph shader program 全局缓存绑定第一个 GL 上下文, 窗口关闭后新建
        #   窗口 = 新上下文 + 失效 shader 句柄 → glUseProgram GLError 1281 → 所有
        #   GL 元素(场景/台面/机械臂/网格)绘制失败, 只剩纯背景色 (实测 531589→0 px)。
        #   验证: 同一窗口 close→show 非背景像素不变 (531589→531589) → 只复用不新建。
        #   窗口 close 只是隐藏 (无 WA_DeleteOnClose), 对象与 GL 上下文都还在。
        for w in getattr(self, "_ss_3d_windows", []):
            if w is not None:
                try:
                    # 🕹 v3.4.7: 窗口绑定画布 module (3D 上的 ▶运行/⏹停止 = 画布同引擎)
                    if getattr(w, "module", None) is not self:
                        w.module = self
                    # 数据源变了 → 重建场景 (同一窗口同一上下文, shader 有效)
                    if tr is not None and getattr(w, "tr", None) is not tr:
                        w.set_trajectory(tr)
                    # 🐛 2026-08-28: close 时停掉的定时器要重启 (否则文字标注不跟随视角)
                    if getattr(w, "_cam_watch", None) is not None \
                            and not w._cam_watch.isActive():
                        w._cam_watch.start(50)
                except Exception:
                    pass
                w.show()
                w.raise_()
                w.activateWindow()
                return
        dv = DreamView3D(tr, on_top=on_top, module=self, level=level)   # 🧭 level=L2/L3/L4 → 档位预设+标题
        # 🆕 2026-10-10 老倪: 「3D 视图…你要管理和编辑这个场景」⇒ 给 3D 视图挂场景编辑
        #   (对象列出/选中编辑/显隐/新增; 写库走 scene_edit.py 单一写路径; 幂等, 失败不拖垮 3D)
        try:
            # 🔴 2026-10-10: 本函数下面 except 里有一句 `import sys` ⇒ `sys` 在此函数内是**局部名**,
            #   这里再写 `sys.path` 会 UnboundLocalError (实测: 场景编辑面板从来没挂上, 只打了失败日志)。
            #   ⇒ 用 `import sys as _sys`, 不撞局部名。
            import sys as _sys
            _d = os.path.dirname(os.path.abspath(__file__))
            if _d not in _sys.path:
                _sys.path.insert(0, _d)
            from dreamview_scene_edit import attach_scene_edit
            attach_scene_edit(dv)
        except Exception as _e:                                            # noqa: BLE001
            print("[3D场景编辑] 挂载失败(不影响 3D 视图): %r" % (_e,))
        if not hasattr(self, "_ss_3d_windows"):
            self._ss_3d_windows = []
        # 只清理真正被销毁的对象 (isVisible 过滤会误删已关闭但可复用的窗口)
        import sip
        def _alive(w):
            try:
                return w is not None and not sip.isdeleted(w)
            except Exception:
                return True
        self._ss_3d_windows = [w for w in self._ss_3d_windows if _alive(w)]
        self._ss_3d_windows.append(dv)
        dv.show()
        dv.raise_()
        dv.activateWindow()
        self._log("🧭 已打开 3D 分层视图 (Apollo 风格): 场景/YOLO框/前馈/融合指令u/限幅/状态估计/接触 各层可开关")

    def _ss_vision_on(self, cap, model_exec, l2_compat) -> bool:
        """R1 真实视觉 (每步 render → YOLO detect_3d) 是否开启 — 单一判据 (可单测)

        🐛 2026-09-17 老倪: 「单独选择 L2 也应该进入断点; 要保证 L2 功能首先独立运行,
           要进入 YOLO 检测的断点」→ **L2 档默认开 R1 真实视觉** (L2 自己的感知链真跑,
           detect_3d 每步被调用 → 断点命中)。关掉: SS_L2_YOLO=0 (回到 R0 真值 + 解析前馈)。
        ⚠️ 代价诚实告知: R1 是**每步**真渲染 + 真 YOLO (不节流/不冻结 — 老倪红线),
           L2 insert 一轮 ~500-1000 步 ⇒ 数分钟级 (日志会打印提示)。
        """
        c = str(cap or "").upper()
        if model_exec:
            return False
        if c.startswith("L4"):
            return bool(l2_compat)
        if c == "L3":
            return True
        if c == "L2":
            return os.environ.get("SS_L2_YOLO", "1") != "0"
        return False

    # ── 2026-10-19 老倪: 「现在我还没有点击运行按钮, 应该没有运行的力啊」─────────────
    #   根因: tools/ss_engine_loop.py 是**常驻后台** (10Hz 一直写 engine_latest/torque_live),
    #   太阳系/万有引力表按"文件新鲜度"判在跑 ⇒ 没点运行也显示力和旋转。
    #   正解: 控制台自己发一个运行态 **ui_run.json** (只有点 ▶ 运行 = true, 停止/关窗 = false),
    #   观察窗口只认它; pid 死了也算没在跑 (崩溃/被杀不留假在跑)。
    def _ui_run_publish(self, running):
        try:
            import json as _json
            _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            _p = os.path.join(_root, "zmax_data", "ss_live", "ui_run.json")
            os.makedirs(os.path.dirname(_p), exist_ok=True)
            with open(_p, "w", encoding="utf-8") as f:
                # 🎚 把**当前能力档位**一起发布: 运行 L2 时 L3/L4/L5 没被调用, 力就不该有输出
                #   (老倪 2026-10-19: 「我现在运行的 L2, 为什么 L3 L4 L5 还有力的输出呢?」)
                _cap = ""
                try:
                    _cap = str(self._cap_level_now() or "").upper()
                except Exception:                                                # noqa: BLE001
                    _cap = str(getattr(self, "_cap_level", "") or "").upper()
                # L5 闭环在跑 ⇒ 这轮就是 L5 全链 (画布档位节点可能还停在 L4, 别拿它压掉 L5)
                try:
                    _l5p = os.path.join(_root, "zmax_data", "l5_loop", "state.json")
                    if os.path.isfile(_l5p) and (time.time() - os.path.getmtime(_l5p)) < 900:
                        if str((json.load(open(_l5p, encoding="utf-8")) or {}).get("status") or "").lower() == "running":
                            _cap = "L5"
                except Exception:                                                # noqa: BLE001
                    pass
                _json.dump({"running": bool(running), "ts": time.time(), "pid": os.getpid(),
                            "task": str(getattr(self, "task_id", "") or ""), "cap_level": _cap,
                            "src": "控制台 ▶ 运行/⏹ 停止"}, f, ensure_ascii=False)
        except Exception:                                                        # noqa: BLE001
            pass

    def _cap_publish(self):
        """🎚 档位一变就落盘到 `ui_run.json.cap_level` —— 不必等 ▶/⏹。

        为什么: 万有引力表/太阳系按 `ui_run.cap_level` 决定哪几层有输出。若只在 ▶ 时发布,
        老倪切到 L5 后直接看表, 里面还是上一轮的 L2 ⇒ 表上写「缺 L5: 本次未调用」,
        看起来就是「选了 L5 却没有 L5 的力」。只改 cap_level + ts, 不动 running/pid。
        """
        try:
            import json as _json
            _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            _p = os.path.join(_root, "zmax_data", "ss_live", "ui_run.json")
            _d = {}
            try:
                with open(_p, encoding="utf-8") as f:
                    _d = _json.load(f) or {}
            except Exception:                                                    # noqa: BLE001
                _d = {}
            _d["cap_level"] = str(self._cap_level_now() or getattr(self, "_cap_level", "") or "").upper()
            _d["ts"] = time.time()
            _d.setdefault("src", "控制台 档位切换")
            os.makedirs(os.path.dirname(_p), exist_ok=True)
            _t = _p + ".tmp"
            with open(_t, "w", encoding="utf-8") as f:
                _json.dump(_d, f, ensure_ascii=False)
            os.replace(_t, _p)
        except Exception:                                                        # noqa: BLE001
            pass

    def _start_real_sim(self):
        self._ui_run_publish(True)
        """🎥 真实化运行 (2026-09-04 老倪: YOLO 断点每步可进, 不造假)
        metaworld 真实物理 + 每帧 render→YOLO detect_3d (RealStateSpaceSim vision)
        每帧 ~0.5-1s → 后台线程跑 (主线程不冻结), QTimer 轮询完成 → 播放真实轨迹
        断点注意: VSCode F5 调试时断点命中在后台线程 → pydevd 同进程挂起该线程, GUI 不冻"""
        self._ff_reset_wins()   # 🔭 2026-09-05: 新一轮仿真 → 可视化窗口清旧轮数据
        # 🚀 2026-09-08 L3 接入: 任务链模式 (主线程读 checkbox → worker 用属性, 禁 QObject 跨线程)
        # 🧭 2026-09-08 能力档位 (数据源层节点双击切换): L2→insert / L3·L4→full; 优先于 chk 勾选
        # 🐛 2026-09-09: 档位以画布节点 params.cap_level 为准 (radio 持久/重启不丢), 保障内存
        _cap = None
        try:
            for _n in self.nodes:
                if _n.get("params", {}).get("cap_switch"):
                    _cap = _n["params"].get("cap_level") or _cap
        except Exception:
            pass
        _cap = _cap or getattr(self, "_cap_level", None)
        if _cap is not None:
            self._cap_level = _cap
        # 🎯 2026-09-10: 档位归一 L2/L3/L4 (旧 L4D 并入 L4 = 90° 抗干扰演示)
        _cap = str(_cap or "L2").upper()
        _cap = {"L4D": "L4"}.get(_cap, _cap if _cap in ("L2", "L3", "L4") else "L2")
        self._cap_level = _cap
        _demo_cap = (_cap == "L4")
        self._l3_mode = ("full" if _cap in ("L3", "L4") else
                         ("full" if (getattr(self, "chk_l3_full", None) is not None
                                     and self.chk_l3_full.isChecked()) else None))
        _mdesc = {
            "L2": "基础 L2: 插装光模块 (insert 8 段)",
            "L3": "🚀 L3 全链: 插→拔→AOI检测→放回 (13段, smolvla)",
            "L4": "L4: 默认「🧠 模型执行」= 引擎真链路 + SmolVLA-Lew 接管 + 二态意图 "
                  "(full 13段: 插→拔→AOI检测→放回); 取消勾选 = 原 90° 抗干扰演示",
        }.get(_cap, "插装即完成 (8段, 原演示)" if self._l3_mode is None else "🚀 L3 全链 full: 插→拔→AOI检测→放回 (13段)")
        self.btn_run.setText("🎬 L4 演示运行中… (90°全链, ~2-4分钟)" if _demo_cap else "🎥 真实运行中… (每帧 YOLO)")
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        if _demo_cap:
            self._log(f"🎬 抗干扰 90° 演示档: 来料转台把光模块水平旋转90° → 绕z抓横 → 治具回正 "
                      f"→ 标准抓取 → 插入 → 拔出 → AOI镜头 → 光耦合 η (全真物理)")
            self._log("   └ 演示链数据源 gen_l4_demo_video.L4Demo; 3D 可见转台/peg 朝向动画")
        else:
            self._log(f"🎥 真实化运行 [{_mdesc}]: metaworld 物理闭环 + 每帧 render → YOLO detect_3d")
            self._log("   ├ detect_3d / fuse_sensors 断点每步命中 (真流程)")
            self._log("   └ 约 5-9 分钟/轮 (500 步 × ~1s) — 真流程的代价, ⚡引擎快演可退回 0.1s 演示"
                      if self._l3_mode != "full" else
                      "   └ 本机实测 ~20-40s/轮 (L3 全链 13 段 ~880 步, GPU YOLO) — 完整动作链实时可见")
        # 🆕 2026-09-04 老倪两次报"卡死,只能鼠标动": F5 调试会话中, 断点命中
        #   (detect_3d/fuse_sensors/引擎源码) → pydevd/debugpy 默认挂起**整个进程所有线程**
        #   (VSCode 线程面板全部变暂停), GUI 主线程也被挂 → 表现=只能鼠标动(X server 画的
        #   鼠标还在动), 窗口/日志全停 — 不是 bug, 是调试器断点暂停。提示用户:
        try:
            import sys as _sys
            _dbg = False
            # 优先: debugpy 客户端已连接 (F5 launch / attach) — listen 未附加不算
            try:
                import debugpy as _dbgpy
                _dbg = bool(_dbgpy.is_client_connected())
            except Exception:
                _dbg = False
            if not _dbg and _sys.gettrace() is not None:
                _dbg = True
            if _dbg:
                self._log("⚠️ 检测到 VSCode 调试会话 (F5): 源码断点命中会挂起整个 GUI —")
                self._log("   表现\"卡死,只能鼠标动\"= 断点暂停, 不是故障。处理:")
                self._log("   ① VSCode 按 F5/继续 放行 (每帧都停 → 逐次放行) ② 删掉引擎源码断点,"
                          "只留想看的那一行 ③ 想全程无停 → 取消 F5 调试直接跑")
                self._show_bubble(self.rect().center(),
                                  "F5 调试中: 断点命中=整个 GUI 暂停(像卡死), 去 VSCode 按 F5 放行",
                                  8000)
        except Exception:
            pass
        import threading
        self._real_tr = None

        def _work():
            _logs = []
            self._real_logs = _logs          # 共享引用 → 轮询增量 flush
            self._real_log_ix = 0
            try:
                from state_space_sim_real import RealStateSpaceSim
                # log=线程安全收集器 (worker 线程禁 QObject 方法 — 崩溃铁律)
                # 🐛 2026-09-07 静静: seed=100 是已知失败布局 (R0 实测: 夹持偏浅→peg 滑脱→
                #   重抓时间耗尽; 10 轮回归仅 seed101/102/103/104/108 通过, 104 最快 352 步)。
                #   演示固定成功 seed, seed100 类布局留给真机/夹持质量修复后再覆盖。
                _cap = getattr(self, "_cap_level", None)
                self._last_run_cap = str(_cap or "")   # v5.6.6: 台账要写"这一轮跑的哪一档"
                # 🎯 2026-09-10: L4 = 抗干扰 90° 演示全链 (demo_l4 → 引擎委托 L4Demo 控制器:
                #   来料转台90°外力干扰+绕z抓横+治具回正+插拔闭环+AOI+光耦合; 不走 YOLO/attempts)
                # 🎯 2026-09-11 (v2, 老倪最高优先级「L4 必须有干扰旋转, 必须渲染出来」):
                #   引擎路径看不到干扰的根因 (静态核实, 已实测):
                #     metaworld stock XML **没有 shell_yaw 关节** → _inject_peg_jitter 里
                #     「体壳水平转 90°」是静默 no-op (被 try/except 吞掉), 物理只转
                #     可成功域 ±15° 且发生在第 0 帧之前 → 画面上没有任何旋转动作 = 与 L3 无差别。
                #   → L4 档走 L4Demo 控制器 (真机构 + 真物理):
                #     ① 来料转台 tt_yaw 关节 100 帧 0→90° 连续转动, 光模块随治具同步转 90°
                #        (渲染帧与 3D 都看得见"外力把光模块转横"); ② 夹爪绕z 90° 姿态适配抓横放模块;
                #     ③ 治具回正 → ④ 标准抓取 → ⑤ 插入49mm → ⑥ 拔出56mm → ⑦ AOI → ⑧ 光耦合 η。
                #     实测 success=True 全链绿 (2026-09-11 13:22 本机复现, 1641 帧渲染)。
                #   「🧠 模型执行」勾选 = 引擎解析链 (插→拔→AOI; 干扰仅姿态级, 无 90° 旋转)。
                #   ⚠️ L3 档完全不受影响 (vision=True 引擎路径原样)。
                _demo_cap = (str(_cap or "").upper() == "L4")
                # 🧠 2026-09-11 (A) 主线程读控件 (worker 线程禁碰 QObject — 崩溃铁律):
                #   勾「🧠 流形 yaw 执行」= L4 演示档 ② 段 yaw 由流形预测器决策 (Arm B)
                try:
                    _ckm = getattr(self, "chk_mani_yaw", None)
                    self._mani_yaw_exec = bool(_ckm is not None and _ckm.isChecked())
                except Exception:
                    self._mani_yaw_exec = False
                # 流形预测通道默认开 (旁路数据真出: mani_pred/mani_yaw/mani_phi 逐帧真值;
                #   打包版无权重的场合会诚实标 trained=False, 不冒称)
                try:
                    os.environ["SS_MANI_PRED"] = "1"
                except Exception:
                    pass
                # 🧠 2026-09-11 老倪: "我要看到 L4 档位的区别" —— 加「模型执行」开关:
                #   关(默认) → 原来的 L4Demo 演示 (保留 90° 转台特色)
                #   开       → **不走 L4Demo**, 改走引擎真链路 + L3 模型接管(SS_L3=1) + 二态意图
                #              → 同一个 L4 档, 一眼看出"固定演示"与"模型在干活"的区别
                #   注: L3 档不受影响 (老倪: L3 档是正常的, 不用改)
                # 🎯 2026-09-11 实测结论 (老倪: "L4 档怎么没有拔出光模块"):
                #   L4=干扰布局(光模块被移位/转向) + 模型接管 → **卡在插入之前**, 走不到拔出
                #     (模型在无干扰固定布局上训练, 没见过干扰后的布局 → 动作不适用)
                #   同一干扰下 **解析链能跑完整 13 段**(862步 · 拔出164 · AOI PASS) ✓
                #   → 所以默认走解析链(保证"看得到拔出/AOI"), 模型执行改为**可选展示**开关。
                #   要用模型: 勾「🧠 模型执行」(注意: 干扰布局下可能卡, 属数据覆盖问题非代码问题)
                _model_exec = bool(getattr(self, "_model_exec", False))
                if _model_exec:
                    os.environ["SS_L3"] = "1"
                    _demo_cap = False
                    _logs.append("🧠 模型执行已开: L3 模型接管 (默认 ckpt) — 与固定演示对比用")
                else:
                    os.environ.pop("SS_L3", None)
                # 🤖 2026-09-12 老倪: "现在选择 L4 后, 应该切换到 INTACT 节点工作"
                #   勾「🤖 L4 用 INTACT 节点执行」(默认) → L4 档不用固定演示, 把控制权交给 INTACT 节点:
                #   引擎三档 (state_space_sim_real.py:1526) —— SS_INTACT=1 接管 u_ff / SHADOW=1 影子 /
                #   不设 = 解析链。这里设 SS_INTACT=1 并清 SHADOW, 每 SS_INTACT_EVERY 步一次真推理。
                #   诚实标注: 域内微调 ckpt 离线判闸未过 (MAE≈常数基线 · 预测std小16倍) → 本档可能失败,
                #   属模型能力问题; 取消勾选 = 回到 L4Demo 90° 全链 (稳定演示保底)。
                try:
                    _cki = getattr(self, "chk_intact_exec", None)
                    _intact_exec = bool(_cki is not None and _cki.isChecked())
                except Exception:
                    _intact_exec = False
                self._intact_exec_on = _intact_exec      # 供下方装配块读取 (worker 线程不碰 QObject)
                if _demo_cap and _intact_exec:
                    os.environ["SS_INTACT"] = "1"
                    os.environ.pop("SS_INTACT_SHADOW", None)
                    os.environ.setdefault("SS_INTACT_EVERY", "8")
                    os.environ.setdefault("INTACT_RUNTIME", "root")
                    _ckp = os.environ.get("INTACT_POLICY", "intact_l4_current")
                    os.environ["INTACT_POLICY"] = _ckp
                    os.environ.pop("SS_L3", None)
                    # 🎯 2026-09-14 (老倪: 画布 ssintact_dec → ssdec(DiT) 那条连线"必须改"成真接;
                    #   "L4 功能需要兼容 L3 功能" → L3 档一字不动, 只在 L4 档给同一颗 DiT 加条件通道):
                    #   L4 意图(192 维单位向量) 作为**额外条件 token** 进同一颗 DiT (smolvla_lew 动作头),
                    #   输出与 INTACT 动作按 β 融合后下发 (u_ff 槽位 / 直驱动作各一处, 同一实现)。
                    #   不设 SS_L4_DIT = 逐位零变化 (零回退); 关掉下面这个勾 = 回到纯 INTACT。
                    try:
                        _ckd = getattr(self, "chk_l4_dit", None)
                        _l4_dit = bool(_ckd is not None and _ckd.isChecked())
                    except Exception:
                        _l4_dit = False
                    if _l4_dit:
                        os.environ["SS_L4_DIT"] = "1"
                        os.environ.setdefault("SS_L4_DIT_EVERY", "16")   # 每 16 步一次真前向 (CPU 友好)
                        os.environ.setdefault("SS_L4_DIT_BETA", "0.5")
                        _logs.append("🎯 L4 DiT 条件通道已开: INTACT 意图 → 同一颗 DiT(额外条件 token) "
                                     f"→ β={os.environ.get('SS_L4_DIT_BETA')} 融合下发 "
                                     f"(每 {os.environ.get('SS_L4_DIT_EVERY')} 步一次真前向)")
                        _logs.append("   └ 口径: 该条件投影**未训练**(随机小初始化) ⇒ 通道真实参与前向, "
                                     "增益需后续训练; L3 档链路一字未改")
                    else:
                        os.environ.pop("SS_L4_DIT", None)
                    _demo_cap = False       # 不走固定演示 → INTACT 节点真干活
                    _logs.append(f"🤖 L4 = INTACT 节点工作: u_ff 槽位由 INTACT 真推理接管 "
                                 f"(每 {os.environ.get('SS_INTACT_EVERY')} 步一次真推理)")
                    # 🎯 2026-09-14: 默认权重由预先固定轮次改为**稳定指针** `intact_l4_current`
                    #   (checkpoints/intact_l4_current/weights.pt 软链 → 当前模型; 换模型只动软链:
                    #    bash tools/l4_use_ckpt.sh [轮次关键字] [epoch]) —— 原来预先固定
                    #    `intact_goal_zmax_v2_s3072/weights_epoch_3.pt` 是上一代权重, 续训换名后必然过期。
                    #   标注也改**动态**: 指针实际指向哪个文件就报哪个, 判闸数字不预先固定在此处 (会变假话)。
                    _ptr_root = os.environ.get("STABLEWM_HOME", "/home/ubuntu/zmax/zmax_data/stable-wm-cache")
                    _ptr = os.path.join(_ptr_root, "checkpoints", str(_ckp))
                    _real = os.path.realpath(_ptr)
                    _sz = os.path.getsize(_real) if os.path.isfile(_real) else 0
                    _logs.append(f"   ├ 权重: {_ckp} → "
                                 f"{os.path.basename(_real) if _sz else '❌ 指针未解析到文件'}"
                                 f" ({_sz} B) · runtime={os.environ.get('INTACT_RUNTIME')}"
                                 f" · 节点 src/lerobot/policies/intact/")
                    _logs.append("   └ 判闸口径: 同权重同帧 skill=on/zero 消融 (赢常数基线 ∧ on<zero "
                                 "∧ std比≥0.30); 结论以 /home/ubuntu/zmax/zmax_data/l4_ab/judged/ 的 json 为准, "
                                 "此处不预先固定数字")
                elif not _demo_cap:
                    os.environ.pop("SS_INTACT", None)   # 非 L4 档: 清掉, 不影响解析链/L3
                # 🧠 2026-09-16 老倪: "L2 功能应该和 L4 功能兼容, 运行 L4 的时候 L2 也要运行" ——
                #   档位内接线 (全局默认值不动):
                #     ①前馈蒸馏 MLP 真身 (L2 执行层): 不设 SS_USE_MLP 时装配期
                #       state_space_sim_real.py:399 把 accel.forward 覆盖成 analytic_forward
                #       → 那段真身一次都不进 (实测 真身进入 0 次 / n_mlp=0 / n_guard=0);
                #     ②R1 真实视觉 (L2 感知链 YOLO): 原来只给 L3 档 → L4 档日志恒打
                #       "YOLO 未启动" (实测 [n/4000] 行);
                #   只在 **L4 + 引擎路径** (勾「🤖INTACT 节点执行」/「🧠模型执行」) 生效;
                #   L4 纯演示档走 L4Demo 独立链, 与引擎 vision 无关, 不动;
                #   非 L4 档: pop 回原状 → L2/L3 逐位零回退。开关 SS_L4_L2_COMPAT=1 可开 (默认关)。
                #   档位内接线; **默认关** —— 同口径 A/B (gui-venv311 · seed104 · 120 步 · cap=l4):
                #     臂A 现状 n_mlp=0 · YOLO 未启动 · 终点 0.42mm
                #     臂B 接线 n_mlp=120(每帧真身) · YOLO 240/240 检出 · 终点 **6.82mm** (16×)
                #   ⇒ 接了但不进默认档 (老倪门槛: 未证明提升不得进默认档); 要开: SS_L4_L2_COMPAT=1
                # 🧩 2026-09-16 勾选框入口 (老倪要"工具按钮好使"): 读控件状态存属性, 下方装配块只读属性
                try:
                    _ckz = getattr(self, "chk_l2_compat", None)
                    self._l2_compat_on = bool(_ckz is not None and _ckz.isChecked())
                except Exception:
                    self._l2_compat_on = True
                _l4_cap = str(_cap or "").upper().startswith("L4")
                _l2_compat = bool(_l4_cap and (not _demo_cap) and self._l2_compat_on
                                  and os.environ.get("SS_L4_L2_COMPAT", "1") != "0")
                if _l4_cap and not _demo_cap:
                    _logs.append("🧩 L2 兼容勾选框 = " + ("✅ 勾选 (L2 同档真跑)" if self._l2_compat_on
                                                          else "⬜ 未勾 (L4 用 R0 真值 + 解析前馈)"))
                if _l2_compat:
                    os.environ["SS_USE_MLP"] = "1"
                    _logs.append("🧩 L4 档 · L2 兼容已开 (勾选框 ✅ / SS_L4_L2_COMPAT=1): 前馈蒸馏 MLP 真身 "
                                 "(SS_USE_MLP=1) + R1 真实视觉 YOLO (vision=True) 同档运行")
                    _logs.append("   └ ⚠️ 实测代价 (seed104/120步): 终点距离 0.42 → 6.82mm (YOLO 检测"
                                 "误差进 obs + MLP 在分布边缘), 属精度回退 ⇒ 默认关")
                else:
                    os.environ.pop("SS_USE_MLP", None)   # 非 L4/演示档: 原位不动 (零回退)
                # 🎯 2026-09-17 老倪: L2 档也真跑 R1 视觉 → detect_3d 每步被调用, 断点可进。
                _ss_vision = self._ss_vision_on(_cap, _model_exec, _l2_compat)
                # 🛡 2026-10-08: 能力闸 —— 本环境没有 ultralytics/torch (Windows/macOS 桌面
                #   包按设计不内置) 时, 把 R1 关掉照跑 R0, 而不是整轮 ModuleNotFoundError。
                _cap_ok, _cap_why = r1_vision_capability()
                _ss_vision, _vis_note = resolve_r1_vision(_ss_vision, _cap_ok)
                if _vis_note:
                    _logs.append(_vis_note)
                    _logs.append(f"   └ 原因: {_cap_why}")
                    _logs.append("   └ 要开 R1: 用源码 venv 跑 (pip install ultralytics torch) "
                                 "或本机 Linux 控制台; 桌面包不带 torch")
                if str(_cap or "").upper() == "L2" and not _model_exec:
                    _logs.append("🎯 L2 档 · R1 真实视觉 = " + ("✅ 开 (每步 metaworld 渲染 → YOLO detect_3d, "
                                 "断点可进; 代价: 每步真推理 ⇒ 一轮数分钟; 关: SS_L2_YOLO=0)"
                                 if _ss_vision else "⬜ 关 (R0 真值 + 解析前馈)"))
                sim = RealStateSpaceSim(seed=104,
                                        # 🎯 L3 档用 R1 视觉(原样, 老倪明确不动); 
                                        #   L4 改为引擎链路后用 R0 真值 — R1 每帧 YOLO 要 5-9 分钟/轮,
                                        #   太慢看不清完整"插→拔→AOI"链 (老倪要看全链动作)
                                        # 🧩 2026-09-16 老倪改口: "运行 L4 时 L2 也要运行" →
                                        #   L4 引擎路径也开 R1 视觉 (代价: 每帧 detect_3d, 一轮 5-9 分钟);
                                        #   L2 兼容整体关 (SS_L4_L2_COMPAT=0) 时回到 R0 真值。
                                        # 🎯 2026-09-17 老倪: L2 档同样开 R1 视觉 (L2 功能独立运行 + 断点可进)。
                                        vision=_ss_vision,
                                        vision_every=1,
                                        mode=getattr(self, "_l3_mode", None),
                                        demo_l4=_demo_cap,
                                        mani_yaw=bool(getattr(self, "_mani_yaw_exec", False)),
                                        log=lambda *a: _logs.append(
                                            " ".join(str(x) for x in a)))
                self._real_sim_ref = sim          # 调试期引用 (防 GC)
                self._ss_last_sim = sim           # 🔭 可视化层: probe 数据源 (真实化每帧更新)
                # 🤖 2026-09-12 老倪: "现在选择 L4 后, 应该切换到 INTACT 节点工作"
                #   真把控制权交给 INTACT 节点: 用**原项目逻辑**直驱 (模型动作 → env.step,
                #   唯一变换=训练归一化逆变换), 目标帧取解析链完成态 (reports/intact_goal_frame.npy)。
                #   装配器与 tools/intact_direct_rollout.py 共用 (install_direct_act) — 同一份代码路径,
                #   不在 GUI 里另写一套 (防"两套实现结果不一致")。
                _intact_ok = False
                if str(_cap or "").upper() == "L4" and bool(getattr(self, "_intact_exec_on", False)):
                    try:
                        _root = self._repo_root()
                        _tp = os.path.join(_root, "tools")
                        if _tp not in sys.path:
                            sys.path.insert(0, _tp)
                        import intact_direct_rollout as _idr                      # noqa: PLC0415
                        from lerobot.manifold.intact_node import (IntactNode,   # noqa: PLC0415
                                                                  IntactRuntime)
                        # ⚠️ task 名是原项目运行时的**注册表名**, 不是我们的任务名: 我们的域内 ckpt
                        #   由 INTACT_POLICY 显式指定 + runtime=root; 用 task="insert" 会被解析成
                        #   论文的 recovery_delta_full_insert_s3072 (不存在) → trained=False, 零动作。
                        #   实测可用配置 = 与 tools/intact_direct_rollout.py 一致 (task="pusht")。
                        _rti = IntactRuntime(task="pusht", device="cpu")             # CPU: 不与训练抢 GPU
                        _nd = IntactNode(horizon=8, runtime=_rti)
                        if not getattr(_nd.runtime, "trained", False):
                            _logs.append(f"❌ INTACT 未就绪 ({getattr(_nd.runtime, 'reason', '?')}) → 保持解析链")
                        else:
                            _gf = os.path.join(_root, "reports", "intact_goal_frame.npy")
                            # 🎯 2026-09-22: 反归一化统计**按 ckpt 训练集自动同源** (原来预先固定 zmax_action_stats.json,
                            #   它源自旧 zmax_insert.h5 → 与在役 v6 权重不同源, dx/dz 幅度差约 2 倍)
                            _stf, _stf_why = _idr.resolve_stats()
                            _logs.append(f"   {_stf_why}")
                            if not (os.path.isfile(_gf) and os.path.isfile(_stf)):
                                _logs.append(f"❌ 缺目标帧/归一化统计 "
                                             f"({os.path.basename(_gf)} / {os.path.basename(_stf)}) → 保持解析链")
                            else:
                                _nd.set_goal(np.load(_gf))
                                _am, _as, _m = _idr.load_stats(_stf)
                                _rec, _stt = _idr.install_direct_act(sim, _nd, _am, _as, infer_every=1)
                                sim.attach_intact(_nd, None)
                                sim._intact_drive = {"node": _nd, "rec": _rec, "state": _stt}
                                _intact_ok = True
                                _logs.append("🤖 L4 = INTACT 节点直驱: 每帧「模型动作 → env.step」(无解析控制器)")
                                # 🛡 2026-09-15: 直驱已装配 → 关掉 SS_INTACT 的 u_ff 槽位**重复注入**
                                #   (模型只保留一条通道 = 直驱动作 经 L2 收口闸; 否则被闸否决的步骤
                                #    仍从 u_ff 通道注入 → 抓取点偏移 → 滑脱死循环; 实测 33mm 滑脱)
                                os.environ.pop("SS_INTACT", None)
                                _logs.append("   ├ u_ff 槽位重复注入已关 (SS_INTACT) — 模型通道仅「直驱+收口闸」")
                                _logs.append(f"   ├ 权重 {os.environ.get('INTACT_POLICY')} · "
                                             f"目标帧 {os.path.basename(_gf)} · 变换 a_raw=z·std+mean (唯一变换)")
                                _logs.append("   └ 判闸口径: 同权重同帧 skill=on/zero 消融 (赢常数基线 ∧ "
                                             "on<zero ∧ std比≥0.30); 结论以 /home/ubuntu/zmax/zmax_data/l4_ab/judged/ "
                                             "的 json 为准, 此处不预先固定数字")
                    except Exception as _ei:
                        import traceback
                        traceback.print_exc()
                        _logs.append(f"❌ INTACT 直驱装配失败: {type(_ei).__name__}: {_ei} → 保持解析链")
                # 🎯 2026-09-09 L4 抗干扰 attempts: cap=L4 → 每次 run 自动注入新干扰布局
                #   (拿起前光模块移位/转向); 失败 (布局死局/未完成) → 换新干扰重试 ≤5 次,
                #   = 来料重摆语义, 直到任务最终成功 (容忍干扰, 最后完成任务)
                _attempts = 1
                while True:
                    _prev_round = getattr(sim, "_jitter_round", 0)
                    sim._jitter_round = _prev_round + 1
                    tr = sim.run(cap=_cap)
                    # 🐛 2026-09-10: 判真防 ndarray (L4Demo np 列曾致 ValueError 崩 worker)
                    _dl = tr.get("done")
                    _done = bool(_dl[-1]) if (_dl is not None and len(_dl)) else False
                    _aoi = ((tr.get("_meta") or {}).get("aoi_report") or {})
                    _ok = _done and ((_cap or "").lower() != "l4" or sim.mode != "full"
                                     or _aoi.get("ok"))
                    if _ok or _demo_cap or _intact_ok or str(_cap).lower() != "l4" or _attempts >= 5:
                        # 🤖 _intact_ok: INTACT 直驱不做"换干扰重试" (它不是抗干扰演示; 重试 5 次
                        #   × 600 步 CPU 推理 ≈ 1 小时 → 无意义), 跑一轮就出结果/出结论。
                        if _attempts > 1:
                            _logs.append(f"🎯 L4 抗干扰: 第 {_attempts} 次布局尝试成功 "
                                         f"(来料重摆 {_attempts-1} 次)")
                        break
                    _attempts += 1
                v = sim._vis
                # 🤖 INTACT 直驱溯源: 真推理次数 / 错误 / 最终动作 (老倪: 日志须能看出"实际在跑什么")
                if getattr(sim, "_intact_drive", None):
                    _std_ = sim._intact_drive["state"]
                    _da = getattr(sim, "_direct_act", None)
                    _logs.append(f"🤖 INTACT 直驱统计: 真推理 {_std_['calls']} 次 · "
                                 f"错误 {_std_['err'] or '无'} · 最后下发动作 "
                                 f"{np.round(_da, 3).tolist() if _da is not None else '无'}")
                    _logs.append(f"   └ 插入深度 {round(float(tr['dist'][-1]) * 1000, 1) if tr.get('dist') else '?'}mm "
                                 f"· done={bool(tr['done'][-1]) if tr.get('done') else None} "
                                 f"(解析链同种子对照: 成功时 65.1mm/387 步)")
                    # 🛡 2026-09-15: 收口闸计数必须打出来 —— 否则"手没动/跑满预算"看起来像模型在干活
                    #   (老倪红线: 日志须能看出**实际在跑什么**)。blend=0 就是"模型提案全被否决"。
                    _gt = (_std_.get("gate") or {})
                    if _gt:
                        _logs.append(
                            f"   └ 🛡 L2 收口闸: 共 {_gt.get('n', 0)} 步 · 阶段白名单外 {_gt.get('stage_out', 0)} · "
                            f"方向/一致度否决 {_gt.get('veto_dir', 0)} · 幅度否决 {_gt.get('veto_mag', 0)} · "
                            f"采纳融合 {_gt.get('blend', 0)} · 幅值限幅 {_gt.get('clamped', 0)}")
                        if int(_gt.get("blend", 0)) == 0:
                            _logs.append("      ⚠️ 本轮模型提案**一次都没通过收口闸** (全部交执行层执行) — "
                                         "属模型闭环一致度不足 (真推理+提案已留档 state['gate']), 不是接线问题")
                    try:
                        sim._intact_drive["node"].close()
                    except Exception:
                        pass
                rate = (v["n"] / (v["shot"] * 2) * 100) if v.get("shot") else 0.0
                self._real_tr = ("ok", tr, sim, rate, list(_logs))
            except Exception as _e:
                import traceback as _tb2
                _tb_txt = _tb2.format_exc()
                # 🛡 2026-10-08: 缺 Python 模块 (桌面包不内置 ultralytics/torch 之类) 时,
                #   把"怎么修"直接打给用户 —— 只甩一句 ModuleNotFoundError 查不出路
                if isinstance(_e, ModuleNotFoundError) or isinstance(
                        getattr(_e, "__cause__", None), ModuleNotFoundError):
                    _mm = (getattr(_e, "name", None)
                           or getattr(getattr(_e, "__cause__", None), "name", None) or "?")
                    _logs.append(f"   └ 缺 Python 模块: {_mm} — Windows/macOS 桌面包按设计不内置 "
                                 f"ultralytics/torch; 用源码 venv (`pip install {_mm}`) "
                                 f"或本机 Linux 控制台跑 (R1 视觉关掉时走 R0 真值 + 解析前馈)")
                # 🐛 2026-09-15: frozen(--windowed) 下 sys.stderr 为 None, 直接 print_exc 会再抛
                #   AttributeError 把真错误盖掉 → 有 stderr 才打印
                try:
                    if sys.stderr is not None:
                        sys.stderr.write(_tb_txt)
                except Exception:
                    pass
                # 🐛 2026-09-15: 把底层 cause 一起打出来 —— PyInstaller 的 ctypes 钩子会把
                #   "WinError 126 找不到依赖 DLL" 包装成 "not found when the application was frozen",
                #   真实原因(哪个 DLL 缺)只在 __cause__ 里; 不打印就查不出来
                _cause = getattr(_e, "__cause__", None)
                _tail = _tb_txt.strip().splitlines()[-1] if _tb_txt.strip() else "?"
                self._real_tr = ("err", (f"{_e} ← 底层: {type(_cause).__name__}: {_cause}" if _cause
                                         else f"{_e} ← 底层: {_tail}"), None, 0.0, list(_logs))
            # ⚠️ 勿加 env.close(): _make_env 是进程级单例 _ENV, 跨轮复用 (reset 重 seed);
            #   close 单例 → 下轮复用已关 env → 渲染黑 → YOLO 0% → 手飞 9.9m (09-09 自引入回归实锤)

        # 🐛 2026-09-09: 真实化引擎任务 — 全部提交到进程级单线程池 (mujoco renderer 绑定
        #   创建线程: 每轮新 worker 线程复用 env → 渲染黑帧 → YOLO 0% 检出 → 手飞 9.9m 实锤;
        #   单线程池 = 首轮建 env 的线程永远渲染, abort/join 语义不变 (future.done 轮询))
        _prev = getattr(self, "_real_future", None)
        if _prev is not None and not _prev.done():
            self._log("⏳ 上一轮真实化仍在收尾 (单线程池) — 先 ⏹ 停止, 再点 ▶ 运行")
            return
        self._real_future = _REAL_SIM_EXECUTOR.submit(_work)
        t = _tq(self)
        t.setInterval(400)
        t.timeout.connect(self._on_real_poll)
        self._real_poll_timer = t
        t.start()

    def _on_real_poll(self):
        """QTimer 轮询真实化线程结果 (SimulinkModule 无类级 signal → 轮询最简可靠)
        🆕 2026-09-04: 运行中增量 flush worker 日志 (进度可见, 防"5-9分钟静默=像卡死")
        🆕 2026-09-07: 运行中按 worker 当前阶段高亮原子技能 SK01-08 (老倪: 技能节点要随阶段亮)"""
        # 🧩 运行中阶段 → 原子技能 SK 高亮 (读 sim._vis["stage"], 线程安全共享)
        try:
            _sim = getattr(self, "_real_sim_ref", None) or getattr(self, "_ss_last_sim", None)
            if _sim is not None:
                _st = (getattr(_sim, "_vis", {}) or {}).get("stage", "")
                if _st:
                    self._highlight_sk_for_stage(str(_st))
        except Exception:
            pass
        # 运行中: 增量 flush 周期进度日志 (线程安全: 只读已 append 的部分)
        _logs = getattr(self, "_real_logs", None)
        if _logs:
            _ix = getattr(self, "_real_log_ix", 0)
            while _ix < len(_logs):
                try:
                    self._log(_logs[_ix])
                except Exception:
                    pass
                _ix += 1
            self._real_log_ix = _ix
        r = getattr(self, "_real_tr", None)
        if r is None:
            return
        try:
            self._real_poll_timer.stop()
        except Exception:
            pass
        if not self._ar_playing():          # AR 双臂播放中: 运行按钮由 _ar_play_ui 唯一写
            self.btn_run.setText("▶ 运行")
            self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        if r[0] == "ok":
            tr, sim, rate, logs = r[1], r[2], r[3], r[4]
            for _l in logs:
                self._log(_l)
            ok = False
            _dl = tr.get("done", [])
            if _dl is not None and len(_dl):
                ok = bool(_dl[-1])
            self._log(f"🎥 真实化运行完成: {len(tr['t'])} 步 · "
                      f"{'✅ 插拔完成' if ok else '⚠️ 未完成 (真实感知下的真实结果)'}"
                      f" · YOLO 检出 {rate:.0f}%")
            # v5.6.6: 完成即打 AOI 报告 + 落一份运行台账 json —— headless 工具同款两行,
            #   GUI 里也能一眼看出"插到位没有/AOI 判了什么", 并留下能拿走的证据文件
            _aoi = ((tr.get("_meta") or {}).get("aoi_report") or {})
            if _aoi:
                self._log(f"🔍 AOI 报告: ok={_aoi.get('ok')} · 插入最浅 {_aoi.get('insert_depth_min_mm')}mm · "
                          f"峰值力 {_aoi.get('force_peak')} · 卡滞 {_aoi.get('insert_stall_events')} 次 · "
                          f"回抓 {_aoi.get('went_back_grasp')}")
            try:
                _led = self._write_run_ledger(tr, rate, ok)
                self._log(f"📄 运行台账已存: {_led}")
            except Exception as _le:
                self._log(f"⚠️ 运行台账写入失败: {type(_le).__name__}: {_le}")
            self._real_finish(tr)
        else:
            for _l in r[4]:
                self._log(_l)
            self._log(f"⚠️ 真实化运行失败: {r[1]}")

    def _write_run_ledger(self, tr, rate, ok):
        """v5.6.6: 真实化运行台账落盘 (老倪铁律: 口头不算, 要能拿走的证据文件)。

        写 reports/gui_real_run_<时间>.json: 档位/步数/done/插入深度/YOLO 检出/收口闸计数/AOI 报告/阶段覆盖。
        L2·L3 (解析链, 无直驱) 时收口闸与阶段为空 —— 照写不误, 不编数。
        """
        import json as _json
        import os as _osr
        import time as _tr
        _rep = _osr.path.join(self._repo_root(), "reports")
        _osr.makedirs(_rep, exist_ok=True)
        _sim = getattr(self, "_ss_last_sim", None)
        _drv = getattr(_sim, "_intact_drive", None) if _sim is not None else None
        _gate, _stages, _calls = {}, {}, None
        if isinstance(_drv, dict):
            _gate = dict((_drv.get("state") or {}).get("gate") or {})
            _calls = (_drv.get("state") or {}).get("calls")
            _st = list((_drv.get("rec") or {}).get("stage") or [])
            _stages = {x: _st.count(x) for x in sorted(set(_st))}
        _dist = list(tr.get("dist") or [])
        _led = {
            "ts": _tr.strftime("%F %T"),
            "cap": getattr(self, "_last_run_cap", None),
            "mode": getattr(self, "_l3_mode", None),
            "steps": len(tr.get("t") or []),
            "done": bool(ok),
            "insert_mm": (round(float(_dist[-1]) * 1000, 1) if _dist else None),
            "yolo_detect_pct": round(float(rate), 1),
            "model_calls": _calls,
            "gate": _gate,
            "aoi_report": dict((tr.get("_meta") or {}).get("aoi_report") or {}),
            "stage_counts": _stages,
            "grasped": (bool(getattr(_sim, "_vis", {}).get("grasped")) if getattr(_sim, "_vis", None) else None),
        }
        _out = _osr.path.join(_rep, "gui_real_run_" + _tr.strftime("%Y%m%d_%H%M%S") + ".json")
        with open(_out, "w", encoding="utf-8") as _f:
            _json.dump(_led, _f, ensure_ascii=False, indent=1)
        return _out

    def _real_finish(self, tr):
        """🎥 真实轨迹 → 播放/3D/总线 (io_trace 与引擎同构 13 模块, dw 复用)"""
        self._ss_tr = tr
        # 💾 2026-10-14 老倪: 轨迹落盘唯一依据 ⇒ 常驻流形引擎周期循环 (tools/ss_engine_loop.py) 才吃得到
        try:
            _p = _dump_ss_traj_true_source(tr)
            self._log("💾 轨迹唯一依据落盘: %s (常驻流形引擎回路按周期吃它)" % (_p or "失败"))
        except Exception as _e:                                                  # noqa: BLE001
            self._log("⚠️ 轨迹落盘异常: %s" % _e)
        # 🐛 2026-10-12 老倪「信号分析运行啊，动起来」: 播放前把**本轮**轨迹推给在册 3D 窗口。
        #   窗口的 tr 可能是上一轮/离线 episode ⇒ set_frame(idx) 画的是旧轨迹的帧,
        #   更糟的是 3D 面板是 trace_live.json **唯一发布者**(ss_dreamview.publish_trace_live),
        #   不喂它 ⇒ 实时监控·信号分析的波形永远停在"停下的那一刻"。
        for _w in list(getattr(self, "_ss_3d_windows", [])):
            try:
                if _w is not None and getattr(_w, "tr", None) is not tr:
                    _w.set_trajectory(tr)
                    self._log("🧭 3D 视图已切换为本轮真实轨迹 (信号分析波形将随播放刷新)")
            except Exception as _e:                                             # noqa: BLE001
                self._log(f"⚠️ 3D 轨迹切换失败(不影响播放): {_e}")
        try:
            from data_world import DataWorld
            self._dw = DataWorld(tr)
        except Exception as _e:
            self._dw = None
            self._log(f"⚠️ DataWorld 构建失败 (播放降级): {_e}")
        self._ss_round = 0
        # 🐛 2026-09-09: 排除开关类节点 (能力档位 radio) — 播放执行它 = 触发切档副作用 (L4→L2 实锤)
        # 🐛 2026-09-09: 按能力档位过滤执行链 — L2 档播放不高亮 L3/L4 行 (老倪实锤)
        # 🐛 2026-09-09: 排除观察器/质量门 (viz_kind/verif_layer) — 播放不自动弹窗/跑用例
        _cnum = self._ss_cap_num()
        self._ss_order = [n for n in self.nodes if n.get("type") != "row_bg"
                          and not n.get("params", {}).get("cap_switch")
                          and not self._ss_is_observer(n)
                          and self._ss_node_cap_level(n) <= _cnum]
        _src = [n for n in self._ss_order if "数据源" in n.get("name", "")]
        _rest = [n for n in self._ss_order if n not in _src]
        self._ss_order = _src + _rest
        for n in self.nodes:
            n["status"] = "idle"
            it = self._items.get(n["id"])
            if it:
                it.update()
        try:
            _mt = getattr(self, "model_tree", None)
            if _mt is not None and getattr(_mt, "bus", None) is not None \
                    and _mt.view_is("bus"):
                _mt.bus.begin_stream()
        except Exception:
            pass
        self._ss_tick_ms = 30
        self._ss_ticks = max(len(self._ss_order), min(len(tr["t"]), 267))
        self._ss_idx = 0
        self._ss_round = 0
        self.btn_run.setText("⏳ 播放真实轨迹…")
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self._ss_timer = _tq(self)
        self._ss_timer.timeout.connect(self._ss_tick)
        self._ss_timer.start(getattr(self, "_ss_tick_ms", 30))
        self._log("▶ 真实轨迹播放中: 画布/3D/总线逐帧展示真实检测与控制 (单帧~1s 物理)")

    def _highlight_sk_for_stage(self, stage_text):
        """🧩 按引擎当前阶段高亮原子技能 SK01-08 (运行中+播放共用)
        stage_text: 阶段名 (可含"阶段 "前缀/·后缀), 如 "接近" / "阶段 插入" / "插入·SK07"
        对应 sssk1-8 节点: 当前阶段 → running, 其余 → success (节点状态驱动金色/绿色高亮)"""
        try:
            _st = str(stage_text).replace("阶段 ", "").split("·")[0].strip()
            _MAP = {"接近": "sssk1", "对位": "sssk2", "下降": "sssk3",
                    "抓取": "sssk4", "抬起": "sssk5", "转移": "sssk6",
                    "插入": "sssk7", "完成": "sssk8"}
            _sk_id = _MAP.get(_st)
            if _sk_id is None:
                return
            _changed = False
            _order = getattr(self, "_ss_order", None) or (self.nodes if hasattr(self, "nodes") else []) or []
            for n in _order:
                if str(n.get("id", "")).startswith("sssk"):
                    _want = "running" if n.get("id") == _sk_id else "success"
                    if n.get("status") != _want:
                        n["status"] = _want
                        _it = (getattr(self, "_items", {}) or {}).get(n["id"])
                        if _it:
                            _it.update()
                        _changed = True
            if _changed:
                try:
                    self.canvas._scene.update()
                except Exception:
                    pass
        except Exception:
            pass

    def _ss_drop_mods(self):
        """清六层 state_space 模块缓存 —— 让 pydevd 在下次运行重新 compile 时注入新断点。

        🔴 2026-10-29 老倪「断点取消后, 又打断点, 进不了」: pydevd 只在模块 compile 时把断点
        注入字节码; 这个 debugpy 版本没有 _pydevd_frame_eval(*.so 不存在), 对已加载模块在运行时
        加断点是静默失效。清缓存强制重新编译 ⇒ 取消/重加的断点下一次运行就能停。
        同时清 ss_real.* (engine/runtime.py 的六层控制器) 与 state_space.* (library._ss_import)。
        """
        import sys as _sys
        try:
            from lerobot.middleware.nodes.impl import shared_runtime as _LIB
            _LIB._SS_MODS.clear()
        except Exception:                                                  # noqa: BLE001
            pass
        for _k in [k for k in list(_sys.modules)
                   if k.startswith("state_space.") or k.startswith("ss_real.")
                   or k.startswith("lerobot.policies.left_right.state_space.")]:
            _sys.modules.pop(_k, None)

    def _start_state_space_sim(self):
        """🧮 状态空间真实仿真 (2026-08-18 老倪: state_space_sim.py 六层源码引擎)
        引擎 500 步纯 numpy <0.1s 快跑 → 收集时间序列 → QTimer 动画逐节点执行
        + 每轮打印真实数值 (距离/残差/接触概率/阶段), 完成自动汇总"""
        # 🔴 2026-10-29 老倪「断点取消后, 又打断点, 进不了」—— 机制与修法:
        #   pydevd 在 **模块 compile 那一刻** 把断点注入字节码。这个 debugpy 版本没编译
        #   _pydevd_frame_eval (目录里没有 .so), 所以对**已加载**的模块在运行时加断点不生效:
        #   取消再添加 = 静默不绑, 不报错。这跟文件路径/spec/loader 都无关。
        #   修法: 每次点 ▶运行 先清掉六层模块缓存, 让它重新 compile —— 新断点在编译时被注入,
        #   于是"取消 → 重新打断点 → 再运行"就能停。代价是每轮多几十 ms 编译, 可接受。
        try:
            self._ss_drop_mods()
            self._log("🔁 已清六层模块缓存 — 新加的断点下一次运行生效")
        except Exception as _e:                                            # noqa: BLE001
            self._log("⚠️ 清模块缓存失败(不影响运行): %s: %s" % (type(_e).__name__, _e))
        self._ui_run_publish(True)           # 2026-10-19: 点 ▶ 运行 (快演档) 也发运行态
        # 🕹 v3.4.7 老倪: 点画布 ▶运行后 3D 视图被画布覆盖 — 运行开始把可见 3D 窗口拉前,
        #   3D 逐帧同步画布信号时用户看得见 (窗口仍可被点回, 不置顶不抢画布焦点)
        self._ff_reset_wins()   # 🔭 2026-09-05: 新一轮仿真 → 可视化窗口清旧轮数据
        try:
            import sip as _sip
            for _w in getattr(self, "_ss_3d_windows", []):
                if _w is not None and not _sip.isdeleted(_w) and _w.isVisible():
                    _w.raise_()
                    _w.activateWindow()
        except Exception:
            pass
        try:
            from state_space_sim import StateSpaceSim
        except Exception as e:
            self._qmsg_info("🧮 状态空间", f"仿真引擎加载失败: {e}")
            return
        self._log("🧮 状态空间真实仿真 — 六层源码引擎: 📡感知→⚡前馈‖🔮估计→📈预测→🧪校正→🧭调度→🛡限幅→🤖执行→🌍物理闭环")
        # 🐛 2026-09-02 老倪: 数据源节点优先于引擎执行 — 数据流源头语义;
        #   引擎 run() 同步 500 步, 引擎内部断点(感知/前馈/校正等真实源码)会先命中并
        #   堵死主线程 → 节点播放永不开始 → probe_data_source 断点"进不去"。
        #   数据源先执行 → 点运行第 1 个命中的就是数据源节点(断点/ZMAX_DEBUG_BREAK)。
        try:
            from node_logic import execute_node_logic
            for _dn in self.nodes:
                if _dn.get("type") != "row_bg" and "数据源" in _dn.get("name", ""):
                    execute_node_logic(self, _dn, label="▶运行-数据源")
                    break
        except Exception:
            pass
        try:
            sim = StateSpaceSim(log=self._log)
            # 🧠 训练模型前馈 (parallel.FeedforwardAccelerator 已内置 npz+守卫+探针,
            #   旧 load_trained_left_brain 覆盖会停探针/去守卫, 已废弃)
            self._ss_last_sim = sim      # 🔭 可视化层: 引擎 sim 引用 (probe 数据源)
            tr = sim.run(io_every=25)   # 纯 numpy, 500 步 <0.1s; io_every=25 记录数据总线快照
        except Exception as e:
            import traceback
            self._log(f"⚠️ 仿真引擎异常: {e}")
            traceback.print_exc()
            self.btn_run.setText("▶ 运行")
            self.btn_run.setEnabled(True)
            return
        self._ss_tr = tr
        # 💾 2026-10-14 老倪: 轨迹落盘唯一依据 (常驻流形引擎周期循环的数据源; 失败只告警, 不影响运行)
        try:
            _p = _dump_ss_traj_true_source(tr)
            self._log("💾 轨迹唯一依据落盘: %s" % (_p or "失败"))
        except Exception as _e:                                                  # noqa: BLE001
            self._log("⚠️ 轨迹落盘异常: %s" % _e)
        # 🎯 2026-09-03 老倪: ▶运行 真实 YOLO 感知 — 原引擎轨迹里 YOLO/2D→3D 快照是
        #   state_space_sim._io_snapshot 固定不变的 conf 0.99 仿真伪装 (detect_3d 从不执行),
        #   已改为 conf -- (引擎无 YOLO 模型, 不伪装)。这里真实执行一次 ss_yolo 节点:
        #   detect_3d 断点可进 + 真实 conf/3D 日志 (证据), 供播放演示展示。
        self._real_yolo_sense_once()
        # 🗺 v3.4.6 DataWorld: 引擎轨迹 → 逐帧全模块信号总成 (io_trace 已逐帧全量)。
        #   画布播放 / 3D 视图 / 数据总线共用一个 dw + 单一游标 → 点击▶运行后
        #   3D 渲染数据与画布实际信号严格同帧 (Dreamview 数据世界语义)。
        try:
            from data_world import DataWorld
            self._dw = DataWorld(tr)
        except Exception as _e:
            self._dw = None
            self._log(f"⚠️ DataWorld 构建失败 (3D 同步降级为轨迹直读): {_e}")
        # 🧭 2026-09-06 手机3D 实况同步 (老倪: 手机版3D要与状态空间模型运行同步):
        #   ▶运行 → 全轨迹上传 datadrive.world + 播放期逐心跳 (失败软降级, 零影响播放)
        self._ss_live = None
        if os.environ.get("ZMAX_SS3D_LIVE", "1") != "0":
            try:
                from ss3d_live import SS3DLive
                self._ss_live = SS3DLive(log=self._log)
                self._ss_live.publish_run(tr)
                self._log("🧭 手机3D实况: 轨迹上传中 — state-3d.html 将随本运行同步 (无网络/断连自动降级)")
            except Exception as _e:
                self._ss_live = None
                self._log(f"⚠️ 手机3D实况发布不可用 (播放不受影响): {_e}")
        self._ss_round = 0
        # 🐛 2026-09-09: 排除开关类节点 (能力档位 radio) — 播放执行它 = 触发切档副作用 (L4→L2 实锤)
        # 🐛 2026-09-09: 按能力档位过滤执行链 — L2 档播放不高亮 L3/L4 行 (老倪实锤)
        # 🐛 2026-09-09: 排除观察器/质量门 (viz_kind/verif_layer) — 播放不自动弹窗/跑用例
        _cnum = self._ss_cap_num()
        self._ss_order = [n for n in self.nodes if n.get("type") != "row_bg"
                          and not n.get("params", {}).get("cap_switch")
                          and not self._ss_is_observer(n)
                          and self._ss_node_cap_level(n) <= _cnum]
        # 🐛 2026-09-01 老倪: 数据源节点优先执行 — 数据流源头; 且断点调试时点运行第 1 帧
        #   即命中数据源断点 (原排 17 位, 前面传感器融合/YOLO 真实采样卡 20-40s, 断点"进不去")
        #   ⚠️ 只按节点名"数据源"匹配 — params.source 是右键源码映射字段, 全画布节点都有
        _src = [n for n in self._ss_order if "数据源" in n.get("name", "")]
        _rest = [n for n in self._ss_order if n not in _src]
        self._ss_order = _src + _rest
        if _src and getattr(self, "_log", None):
            self._log(f"⏩ 数据源节点优先: 「{_src[0]['name']}」第 1 帧执行 (断点调试命中快)")
        if not self._ss_order:
            self.btn_run.setText("▶ 运行")
            self.btn_run.setEnabled(True)
            return
        # 全部节点 reset
        for n in self.nodes:
            n["status"] = "idle"
            it = self._items.get(n["id"])
            if it:
                it.update()
        # 🔌 数据总线: 运行开始清空表格, 准备逐帧动态追加 (2026-08-22 老倪)
        try:
            _mt = getattr(self, "model_tree", None)
            if _mt is not None and getattr(_mt, "bus", None) is not None \
                    and _mt.view_is("bus"):
                _mt.bus.begin_stream()
        except Exception:
            pass
        # 🎯 v3.4.8 老倪「运行后没有连续动作, 像阻塞」: 播放改 30ms/tick 逐引擎步平滑
        #   (旧 80ms/tick × 60 tick = 大步跳帧 + 慢节点冻结 → 不连续)。tick 上限 ≈ 8s。
        self._ss_tick_ms = 30
        self._ss_ticks = max(len(self._ss_order), min(len(tr["t"]), 267))
        self._ss_idx = 0                 # 播放步 (节点序列)
        self._ss_round = 0               # 已播放轮数 (一轮 = 全部节点)
        self.btn_run.setText("⏳ 仿真中…")
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self._ss_timer = _tq(self)
        self._ss_timer.timeout.connect(self._ss_tick)
        self._ss_timer.start(getattr(self, "_ss_tick_ms", 30))
        self._log("▶ 仿真开始 · 物理世界: 末端 (0.10, -0.06, 0.12) → 孔位 (0.25, 0, 0.05) · 光模块插拔")

    def _publish_trace_min(self, idx, tr):
        """▶运行但没有可见 3D 窗口时, 由控制台**自己**发布一份 trace_live 快照。

        为什么要它: `trace_live.json` 的唯一发布者是 3D 面板 (ss_dreamview.publish_trace_live,
        在 set_frame 渲染时写)。不打开 3D 窗口 ⇒ 这份文件停在上一轮 ⇒ 太阳系/万有引力表读到的
        "力"永远不更新 (老倪 2026-10-19: 「运行后合力怎么没跟随着变化?」)。
        这里只发**能取到真值**的字段 (取不到就跳过, 不编)。
        """
        try:
            from ss_dreamview import publish_trace_live, _stage_maps
            import numpy as _np
            _i = int(idx)
            _t = tr.get("t")
            _pay = {
                "ts": time.time(),
                "src": "控制台 ▶运行 · 无 3D 窗口时直发 (与 3D 面板同一字段名/同一单位)",
                "帧": _i,
                "总帧": int(len(_t) - 1) if _t is not None else _i,
                "时间_s": round(float(_t[_i]), 3) if _t is not None and len(_t) > _i else None,
                "八阶段表": _stage_maps()[2],
                "scene": getattr(self, "_ss_scene", "") or "",
            }
            _st = tr.get("stage")
            if _st is not None and len(_st) > _i:
                _pay["阶段"] = str(_st[_i]).replace("阶段 ", "")
            _x = tr.get("x")
            if _x is not None and len(_x) > _i:
                _v = _np.asarray(_x[_i], float)[:3]
                _pay["末端"] = [float(_v[0]), float(_v[1]), float(_v[2])]
                for _j, _ax in enumerate("xyz"):
                    _pay["末端_%s" % _ax] = round(float(_v[_j]), 5)
            for _nm, _k2 in (("前馈速度", "u_ff_vec"), ("安全边界", "u_limit_vec"), ("动作调制", "u_fuse_vec")):
                _arr = tr.get(_k2)
                if _arr is None or len(_arr) <= _i:
                    continue
                _v2 = _np.asarray(_arr[_i], float)
                for _j, _ax in enumerate("xyz"):
                    _pay["%s_%s_mms" % (_nm, _ax)] = round(float(_v2[_j]) * 1000.0, 2)
            publish_trace_live(_pay)
        except Exception as _e:                                                  # noqa: BLE001
            if not getattr(self, "_trace_min_warned", False):
                self._trace_min_warned = True
                try:
                    self._log("⚠️ 直发 trace_live 失败(太阳系力会停): %s" % _e)
                except Exception:
                    pass

    def _ss_tick(self):
        """播放一帧 (v3.4.8 平滑逐引擎步): 30ms/tick 线性推进引擎步 —
        3D set_frame **每 tick** (动作连续不跳帧); 节点动画轮转 + 演示执行 /
        日志 / 数据总线 feed 按抽稀间隔散布全程 (慢节点不再冻结播放)。
        全部消费同一帧 idx (同一 DataWorld 游标) → 3D 与画布信号严格同帧。"""
        try:
            tr = self._ss_tr
            n_steps = max(1, len(tr["t"]))
            io_trace = tr.get("io_trace", [])
            dw = getattr(self, "_dw", None)
            # 播放步距: 总 tick ≈ min(引擎步, 267) ≈ 8s @30ms; stride 由步数/tick 决定
            stride = max(1, (n_steps - 1) // max(1, self._ss_ticks)) if n_steps > 1 else 1
            idx = min(self._ss_round * stride, n_steps - 1)
            if dw is not None:
                dw.set_cursor(idx)      # 单一游标 — 3D/总线/数值全部从它读
            # 🧭 2026-09-06 手机3D实况: 播放心跳 (内部 ≥120ms 节流, 失败自禁用)
            _lv = getattr(self, "_ss_live", None)
            if _lv is not None:
                try:
                    _lv.push_engine(idx)
                except Exception:
                    pass
            n_order = len(self._ss_order)
            # 节点演示轮: 抽稀散布全程 (每 exec_every tick 轮转一个节点)
            exec_every = max(1, self._ss_ticks // max(1, n_order))
            if self._ss_round % exec_every == 0:
                _node_i = min(self._ss_round // exec_every, n_order - 1)
                _node = self._ss_order[_node_i]
                # 上一节点 → success
                for n in self._ss_order:
                    n["status"] = "success"
                    it = self._items.get(n["id"])
                    if it:
                        it.update()
                # 当前节点 → running
                _node["status"] = "running"
                it = self._items.get(_node["id"])
                if it:
                    it.update()
                self.canvas._scene.update()
                # 🎯 v3.4.8: ▶运行 播放演示 = demo 轻量路径 (读 DataWorld 帧展示,
                #   不重跑 YOLO/LLM 等重节点函数 — 冷加载 1.6s+ 曾冻结播放 = "阻塞"根因)。
                #   调试 (单步/右键/双击) 仍走真实执行 fn (断点可进)。
                try:
                    from node_logic import execute_node_logic
                    execute_node_logic(self, _node, label="▶运行", demo=True)
                except Exception:
                    pass
                # 🎯 3D「画布信号」: 画布正在执行的节点广播 (演示轮才更新, 不刷屏)
                try:
                    import sip as _sip
                    for _w in getattr(self, "_ss_3d_windows", []):
                        if _w is None or _sip.isdeleted(_w) or not _w.isVisible():
                            continue
                        if hasattr(_w, "set_active_node"):
                            _w.set_active_node(_node.get("name", ""), dw)
                except Exception:
                    pass
            # 打印该步真实数值 (抽稀 ≈ 40 行, 避免 300+ 行刷屏)
            if self._ss_round % max(1, self._ss_ticks // 40) == 0:
                stage = tr["stage"][idx].replace("阶段 ", "")
                self._log(f"  ⏱ t={tr['t'][idx]:5.2f}s · 距离孔位 {tr['dist'][idx]:.4f}m · "
                          f"前馈|u_ff|={tr['u_ff'][idx]:.3f} · 残差 {tr['residual'][idx]:.4f} · "
                          f"接触概率 {tr['contact_p'][idx]:.2f} · 指令|u|={tr['u_sat'][idx]:.3f} · {stage}")
            # 🧩 2026-09-07 老倪: 原子技能层 SK01-08 按引擎当前阶段逐个高亮 —
            #   运行到哪一阶段(接近→…→完成), 对应 sssk1-8 节点就 running, 其余 success。
            try:
                _st_now = str(tr["stage"][idx]).replace("阶段 ", "").split("·")[0].strip()
                _SK_MAP = {"接近": "sssk1", "对位": "sssk2", "下降": "sssk3",
                           "抓取": "sssk4", "抬起": "sssk5", "转移": "sssk6",
                           "插入": "sssk7", "完成": "sssk8"}
                _sk_id = _SK_MAP.get(_st_now)
                if _sk_id is not None:
                    _changed = False
                    for n in getattr(self, "_ss_order", []) or []:
                        if str(n.get("id", "")).startswith("sssk"):
                            _want = "running" if n.get("id") == _sk_id else "success"
                            if n.get("status") != _want:
                                n["status"] = _want
                                _it = self._items.get(n["id"])
                                if _it:
                                    _it.update()
                                _changed = True
                    if _changed:
                        self.canvas._scene.update()
            except Exception:
                pass
            # 🎯 2026-09-02 老倪「3D 视图显示状态与程序执行状态保持一致」:
            #   推引擎步 idx — **每 tick** (30ms/帧 → 3D 动作连续, 不再大步跳)
            _vis = 0
            try:
                import sip as _sip
                for _w in getattr(self, "_ss_3d_windows", []):
                    if _w is None or _sip.isdeleted(_w) or not _w.isVisible():
                        continue
                    if getattr(_w, "tr", None) is not tr:
                        _w.set_trajectory(tr)
                    _w.set_frame(idx)
                    _vis += 1
            except Exception:
                pass
            # 🔴 没有可见 3D 窗口 ⇒ trace_live 没人写 ⇒ 力的方向会冻住。控制台自己发一份。
            if _vis == 0:
                self._publish_trace_min(idx, tr)
            # 🔭 2026-09-05 老倪(信号同步严查): 直方图/归因/Scope 接同一播放帧流 —
            #   每 2 tick 从 probe_seq[idx] push (运行过程逐帧动态), Scope 光标到 idx (波形增长)
            try:
                ps = tr.get("probe_seq") or []
                if ps and idx < len(ps):
                    _wh = self._viz_win("hist")
                    _wa = self._viz_win("attrib")
                    if _wh is not None or _wa is not None:
                        _p = ps[idx]
                        if _wh is not None:
                            _wh.push(_p)
                        if _wa is not None:
                            _wa.push(_p)
                import sip as _sip
                for _w in getattr(self, "_ss_scope_wins", []):
                    if _w is None or _sip.isdeleted(_w) or not _w.isVisible():
                        continue
                    if hasattr(_w, "set_cursor"):
                        _w.set_cursor(idx)
            except Exception:
                pass
            # 🔌 数据总线: 抽稀 feed (每 ~5 tick 一次快照, 动态滚动不刷爆)
            if io_trace and idx < len(io_trace) and self._ss_round % 5 == 0:
                try:
                    _mt = getattr(self, "model_tree", None)
                    if _mt is not None and getattr(_mt, "bus", None) is not None \
                            and _mt.view_is("bus"):
                        _t_snap, _io = io_trace[idx]
                        _mt.bus.feed(_t_snap, _io)
                except Exception:
                    pass
            self._ss_round += 1
            if idx >= n_steps - 1:
                self._ss_finish()
        except Exception:
            self._ss_finish()

    def _ss_finish(self):
        """仿真完成: 全绿 + 汇总 + 3D/DataWorld 推到引擎末帧 (终态对齐)"""
        try:
            if hasattr(self, "_ss_timer") and self._ss_timer is not None:
                self._ss_timer.stop()
        except Exception:
            pass
        tr = getattr(self, "_ss_tr", {}) or {}
        # 🎯 v3.4.6: 播放 stride 可能差几引擎步 → 结束后 3D/游标精确落在末帧 (终态一致)
        try:
            _n1 = max(0, len(tr.get("t", [])) - 1)
            _dw = getattr(self, "_dw", None)
            if _dw is not None:
                _dw.set_cursor(_n1)
            import sip as _sip
            for _w in getattr(self, "_ss_3d_windows", []):
                if _w is None or _sip.isdeleted(_w):
                    continue
                if getattr(_w, "tr", None) is not tr and tr.get("x"):
                    _w.set_trajectory(tr)
                _w.set_frame(_n1)
        except Exception:
            pass
        for n in self.nodes:
            n["status"] = "success" if n.get("type") != "row_bg" else n.get("status", "idle")
            it = self._items.get(n["id"])
            if it:
                it.update()
        self.canvas._scene.update()
        if not self._ar_playing():          # AR 双臂播放中: 运行按钮由 _ar_play_ui 唯一写
            self.btn_run.setText("▶ 运行")
            self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self._sim_running = False
        done = bool(tr.get("done") and tr["done"][-1])
        t_end = tr["t"][-1] if tr.get("t") else 0
        d_end = tr["dist"][-1] if tr.get("dist") else 0
        r_max = max(tr["residual"]) if tr.get("residual") else 0
        cp_max = max(tr["contact_p"]) if tr.get("contact_p") else 0
        # 🧭 2026-09-06 手机3D实况: 收尾心跳 (终态 + 结果横幅触发)
        _lv = getattr(self, "_ss_live", None)
        if _lv is not None:
            try:
                _lv.finish(done=done, dist=round(float(d_end), 4))
            except Exception:
                pass
            self._ss_live = None
        self._log("════ 🧮 状态空间仿真完成 ════")
        self._log(f"{'✅ 插入完成' if done else '⚠️ 未完成'} · 用时 {t_end:.2f}s · 最终距离 {d_end:.4f}m"
                  f" · 残差峰值 {r_max:.4f} · 接触概率峰值 {cp_max:.2f}")
        self._log("链路: 📡43D感知 → ⚡前馈加速器+🔮状态估计器 → 📈先验动力学预测器 → 🧪状态校正器 → 🧭动作调制器 → 🛡安全执行边界 → 🤖机器人执行器 → 🌍物理世界反馈")
        self._refresh_status()
        # 🎛 刷新右侧变量监控 (2026-08-20 老倪: 仿真完成自动出全量 I/O 变量)
        try:
            _mt = getattr(self, "model_tree", None)
            if _mt is not None:
                # 🐛 2026-10-13: 原 `if _idx == 3: _mt._show_state_space()` 指旧 11 项布局的
                #   「状态空间变量」页; 侧栏重排成 4 项后 index 3 = **运行开关** ⇒ 停在运行开关页
                #   跑完会被误跳视图。该页已从侧栏移除 (v5.24.2「测量, 只保留数据总线」)
                #   ⇒ 这里不再自动跳转 (对象/方法都还在, 要复活只需改这一处判定)。
                # 🔌 数据总线: 跑完补一次**全量刷新** —— 老倪 2026-10-13 实报「跑过了总线还是空」:
                #   原实现只有"切到该页"才 refresh, 且运行中的动态 feed 因预先固定 index 9 成了死分支
                #   ⇒ 停在总线页看运行的人全程看不到数据。现在: 运行中逐帧 feed (已修) + 结束全量铺一次。
                if getattr(_mt, "view_is", None) and _mt.view_is("bus") and getattr(_mt, "bus", None) is not None:
                    _mt.bus.refresh()
        except Exception:
            pass
        # 🎥 2026-08-18 老倪: 仿真完成自动输出操作视频 → 后台渲染 mp4 + 传 ECS + 打印链接
        tr = getattr(self, "_ss_tr", None)
        if tr and tr.get("x"):
            # 🐛 2026-08-26: Mac 黑屏根因排查 — 视频导出子进程跑 metaworld 渲染,
            #   在无 GPU/EGL 的 Mac 上可能卡死/抢占 → 自动导出跳过, 手动点「▶ 生成视频」节点
            if sys.platform != "darwin":
                self._start_video_export(tr)
            else:
                self._log("🎬 Mac 版跳过自动视频导出 (metaworld 渲染需 GPU/EGL) — 需要时手动触发")
            # 🧭 2026-08-25 老倪: 仿真完成自动打开 3D 分层视图 (Apollo 风格)
            # 🐛 2026-08-26: 自动打开置顶/抢占 → simulink 画布黑屏 (Mac 实测)
            #   改为不自动弹, 用户点「🧭 3D 视图」按钮手动打开 (黑屏零风险)
            # self.open_ss_3d(on_top=False)

    def _start_video_export(self, tr):
        """🎥 后台渲染操作视频 → 上传 ECS (datadrive.world) → 打印链接 (不卡 UI)
        🐛 2026-08-18: Pillow 渲染持 GIL, 线程内渲染卡主线程 (点运行后拖滚动条卡死)
        → 渲染移子进程 (gen_state_space_video.py 自跑仿真, 主线程零阻塞)"""
        import threading
        import subprocess as _sp
        import os as _os

        def _worker():
            try:
                root = self._repo_root()
                tools_dir = _os.path.join(root, "tools")
                # 🎯 2026-08-25 老倪 (「3D 视图和操作视频的内容/角度/轨迹都不一样」):
                #   操作视频改用「同源 episode」生成器 — 状态空间六层真实源码直接驱动
                #   metaworld, 一次产出 同一条 episode 的 mp4 + trace(处理层向量);
                #   3D 视图读同一个 trace → 视频与 3D 视图 轨迹/动作/视角 完全一致。
                #   (原 gen_insert_video.py 是双脑策略的另一条 episode, 与状态空间不同源)
                out = _os.path.join(root, "reports", "ss_episode_latest.mp4")
                _env = {**_os.environ, "MUJOCO_GL": (os.environ.get("MUJOCO_GL") or ("cgl" if sys.platform == "darwin" else "wgl" if sys.platform == "win32" else "egl")), "MUJOCO_EGL_DEVICE": "0", "PYTHONIOENCODING": "utf-8"}
                # 🎯 2026-09-09 (老倪: L4 档 3D 视频必须看到"外力把光模块旋转90°"): L4 档自动导出
                #   切到 L4 演示全链生成器 (来料转台 90° 外力干扰 → 夹爪绕z回正抓取 → 对接 →
                #   AOI → 光耦合精密操作 η 收敛), 覆盖同一条 ss_episode_latest.mp4 链接;
                #   非 L4 档保持原同源 episode 生成器 (回归/演示两不相扰)
                _cap_l4 = str(getattr(self, "_cap_level", "") or "").lower() in ("l4", "l4d")
                if _cap_l4:
                    _gen = _tool_script("gen_l4_demo_video.py")   # 🐛 09-11: frozen 多候选
                    self._safe_log("🎬 L4 档自动导出: 演示全链 (来料转台把光模块水平旋转90° 外力干扰 "
                                   "+ 夹爪绕z姿态适配 + 光耦合精密操作) — 渲染约 1-2 分钟")
                else:
                    _gen = _tool_script("gen_ss_metaworld_episode.py")
                # 🐛 09-11: cwd 用脚本所在目录 (frozen 包根不是 tools/); 并把输出根交给生成器
                #   (ZMAX_L4_ROOT) — 否则 frozen 下生成器写到临时目录父级, GUI scp 找不到文件
                _cwd = _os.path.dirname(_gen) or tools_dir
                _env = {**_env, "ZMAX_L4_ROOT": root}
                # 🧠 2026-09-11 老倪: L4 视频必须同用流形预测指令 → 勾了「流形 yaw 执行」时
                #   导出子进程也带 --mani-yaw (否则视频还是脚本开环, 与 3D 不一致)
                _mani_flag = ["--mani-yaw"] if bool(getattr(self, "_mani_yaw_exec", False)) else []
                r = _sp.run(([_resolve_python(), _gen, "--also-latest"] + _mani_flag) if _cap_l4
                            else [_resolve_python(), _gen, "--seed", "0", "--seeds", "3"],
                            capture_output=True, text=True, timeout=1200, cwd=_cwd, env=_env)
                if r.returncode != 0:
                    self._safe_log(f"⚠️ 视频生成失败: {(r.stderr or '')[-300:]}")
                    return
                for _ln in (r.stdout or "").strip().splitlines()[-9:]:
                    self._safe_log(f"🎬 {_ln}")
                self._safe_log("🧭 3D 视图现在与该视频同源 — 点「🧭 3D 视图」看同一条 episode 的分层数据")
                # 2026-11-12 老倪「全删云端出口」: 原「scp 到 ECS wwwroot + 打印 datadrive 视频链接」整段删除。
                #   视频本身照旧生成本地, 用「🎥 播放」打开; 云端站点已下线, 再上传只会白等超时。
                self._safe_log(f"🎥 操作视频 (与 3D 视图同源) 本地: {out} (云端出口已删除)")
            except Exception as e:
                self._safe_log(f"⚠️ 视频生成失败: {e}")

        threading.Thread(target=_worker, daemon=True).start()

    def _relayout_row_gaps(self, min_gap=56):
        """🧹 2026-08-25 老倪"重新排布": 节点放大 (240x84 → 280x110) 后原坐标会重叠
        (实测原状态空间画布已有相邻节点间隙 0px) → 按行分组, 每行保持行首 x 不变,
        从左到右依次把后一个节点推到 前一个右边界 + min_gap; 纵向不动 (行距 190~280 够)。
        只整理横向, 不改 y, 不改用户手工保存的 JSON 布局 (仅内置画布生成后调用)。"""
        try:
            rows = {}
            for n in self.nodes:
                if n.get("type") == "row_bg":
                    continue
                # 旧 JSON 里存的是 240 宽 (老默认) → 升级到 DW, 否则新排版 (avail=w-52) 更挤
                if float(n.get("w", DW)) <= 240:
                    n["w"] = DW
                if float(n.get("h", DH)) <= 84:
                    n["h"] = DH
                key = round(float(n.get("y", 0)) / 60.0)
                rows.setdefault(key, []).append(n)
            moved = 0
            for _k, arr in rows.items():
                arr.sort(key=lambda n: float(n.get("x", 0)))
                for i in range(1, len(arr)):
                    prev, cur = arr[i - 1], arr[i]
                    right = float(prev.get("x", 0)) + float(prev.get("w", DW))
                    if float(cur.get("x", 0)) < right + min_gap:
                        cur["x"] = int(right + min_gap)
                        moved += 1
            if moved:
                for n in self.nodes:
                    it = self._items.get(n["id"])
                    if it is not None:
                        it.w = n.get("w", DW)
                        it.h = n.get("h", DH)
                        it.setPos(n["x"], n["y"])
                        it.prepareGeometryChange()
                        it.update()
                self._sync()
                self.canvas._scene.update()
                self._log(f"🧹 画布重新排布: {moved} 个节点右移避让 (节点 {DW}×{DH}, 行内最小间距 {min_gap}px)")
        except Exception as e:
            self._log(f"⚠️ 画布重排失败: {e}")

    def _state_space_hint(self):
        """🧮 状态空间加载后气泡引导: 高亮动作调制器 (握否决权核心)"""
        try:
            sched = next((n for n in self.nodes if n.get("params", {}).get("action_modulator")), None)
            if sched is not None:
                # 🐛 2026-08-18: 高亮 6s → 2.5s (VcXsrv 高亮动画闪烁太久)
                self._highlight_node(sched, ms=2500)
                it = self._items.get(sched["id"])
                if it is not None:
                    gp = self.canvas.mapToGlobal(
                        self.canvas.mapFromScene(it.sceneBoundingRect().center()))
                    self._show_bubble(gp, "👆 双击「🧭 动作调制器」\n→ 状态空间决策详情", ms=2500)
        except Exception:
            pass

    def _toggle_switch(self, node):
        """双击 Switch 节点: orin ↔ metaworld 切换 (Simulink Switch 块语义)"""
        p = node.setdefault("params", {})
        p["switch"] = "metaworld" if p.get("switch", "orin") == "orin" else "orin"
        it = self._items.get(node["id"])
        if it:
            it.update()
        self.canvas._scene.update()
        sel = p["switch"]
        label = "Orin 真实数据 (relay/latest)" if sel == "orin" else "metaworld 占位集"
        self._log(f"🔀 Switch 切换到 → {label} · 训练将使用该数据源 (双击可再切换)")
        self._sync()

    def _toggle_train_gate(self, node):
        """双击 ☑ 训练开关节点: 打勾=训练 / 不打=不训练 (checkbox 语义, 2026-08-05 老倪)"""
        p = node.setdefault("params", {})
        p["train_enabled"] = not p.get("train_enabled", True)
        it = self._items.get(node["id"])
        if it:
            it.update()
        self.canvas._scene.update()
        en = p["train_enabled"]
        self._log(f"☑ 训练开关: {'打勾 → 训练启用' if en else '不打勾 → 训练跳过'} (双击可再切换)")
        self._sync()

    def _toggle_yolo_gate(self, node):
        """双击 🎯 YOLO 感知开关: 勾选=开 (state 39D 完整观测) / 取消=关 (3D)
        🐛 2026-08-30: 原 node_yolo_gate 调 _set_yolo_gate_ctx 不存在 → 开关状态从不落地,
        与 train_gate 对齐 (checkbox 语义)"""
        p = node.setdefault("params", {})
        p["yolo_enabled"] = not p.get("yolo_enabled", True)
        p["state_dim"] = 39 if p["yolo_enabled"] else 3
        it = self._items.get(node["id"])
        if it:
            it.update()
        self.canvas._scene.update()
        en = p["yolo_enabled"]
        self._log(f"🎯 YOLO 感知开关: {'开 → state 39D (YOLO检测产出)' if en else '关 → state 3D (无感知)'} (双击可再切换)")
        self._sync()

    def _toggle_yolo_gate_ctx(self, name, yolo_enabled):
        """node_logic 框架动作: 按节点名找到 YOLO 开关节点并切换 (兼容右键逻辑执行)"""
        for n in self.nodes:
            if n.get("name") == name:
                self._toggle_yolo_gate(n)
                return (True, f"YOLO 开关: {'开 (39D)' if n.get('params', {}).get('yolo_enabled', True) else '关 (3D)'}")
        return (True, f"YOLO 开关: 状态 {yolo_enabled}")

    # ───────────────── 🧿 L5 标注→训练闭环 (2026-09-28 老倪) ─────────────────
    # 「能力档位节点增加 L5 档位; 选 L5 + 点运行 → 大模型视觉语言自动标注 (为 L2/L3/L4
    #   提供监督标注数据) + 自动启动训练流程 (L2 YOLO 全量 / L3·L4 LoRA → merge)」
    # 编排唯一依据 = tools/l5_annotate_train_loop.py (后台异步, GUI 不阻塞);
    # 状态唯一依据 = ~/zmax/zmax_data/l5_loop/state.json (CLI --status 与画布徽章读同一份, 不造第二套数字)
    L5_STATE = "/home/ubuntu/zmax/zmax_data/l5_loop/state.json"

    def _cap_level_now(self):
        """当前能力档位 (以画布节点 params.cap_level 为准 — radio 持久/重启不丢; 保障内存档位)"""
        try:
            for _n in self.nodes:
                if _n.get("params", {}).get("cap_switch"):
                    _v = _n["params"].get("cap_level")
                    if _v:
                        return str(_v).upper()
        except Exception:                                                       # noqa: BLE001
            pass
        return str(getattr(self, "_cap_level", "") or "").upper()

    def _l5_state(self):
        """读 L5 闭环状态 (与 CLI 同源; 缺失返回 {})"""
        try:
            return json.load(open(self.L5_STATE, encoding="utf-8"))
        except Exception:                                                       # noqa: BLE001
            return {}

    def _l5_pid(self):
        """L5 编排进程 pid (存活才返回)。
        ⚠️ 2026-09-28 现场坑 (draft ①): 原实现只看 `stage_detail.pid` = **当前阶段的子进程** pid
        —— 阶段切换间隙 (子进程刚退、下一个还没起) 会误判"没在跑" → 画布徽章/横幅停更、
        再点运行还会重复启动。口径改宽: state.pid (编排自身 pid) → stage_detail.pid →
        最后 status==running 且 state.json 新鲜 (<180s) 也算在跑 (返回 -1 = 在跑但 pid 不可得)。"""
        st = self._l5_state()
        if st.get("status") != "running":
            return None
        for _cand in (st.get("pid"), (st.get("stage_detail") or {}).get("pid")):
            try:
                _p = int(_cand)
                os.kill(_p, 0)
                return _p
            except Exception:                                                   # noqa: BLE001
                pass
        try:
            if time.time() - os.path.getmtime(self.L5_STATE) < 180:
                return -1                      # 在跑但 pid 不可得 (仍算运行中, 不重复启动)
        except Exception:                                                       # noqa: BLE001
            pass
        return None

    def _l5_node(self):
        """L5 闭环节点定位 —— ⚠️ 按 **params.l5_loop** 找, 不能按 id="ss_l5":
        load_flow_file 会重新分配节点 id (现场实测: JSON 里 ss_l5 → 加载后 n1790550749722aby),
        按 id 查会永远 None → 画布徽章/状态全都不更新 (2026-09-28 实测踩到)。"""
        for n in self.nodes:
            if n.get("params", {}).get("l5_loop"):
                return n
        for n in self.nodes:
            if "L5 ·" in str(n.get("name", "")) and "标注" in str(n.get("name", "")):
                return n
        return None

    def _l5_paths(self):
        """L5 编排脚本/解释器/状态目录 (不靠 import: studio 的 cwd=tools/gui 时
        `import l5_annotate_train_loop` 会 ModuleNotFoundError —— 2026-09-28 实测第一版
        只在日志里写了 ❌, 用户点了没反应)。"""
        try:
            root = self._repo_root()
        except Exception:                                                       # noqa: BLE001
            root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        work = os.path.join(os.environ.get("ZMAX_DATA", "/home/ubuntu/zmax/zmax_data"), "l5_loop")
        return {"root": root, "py": os.path.join(root, "gui-venv311", "bin", "python"),
                "script": os.path.join(root, "tools", "l5_annotate_train_loop.py"),
                "work": work, "state": os.path.join(work, "state.json")}

    def _l5_badge(self, state=None, lines=None):
        """把 L5 状态写回**画布节点** (用户正看的界面) — 边框色 + 三行进度 + update()
        2026-09-28: 内容没变就**不重绘** —— 常驻 1s 轮询才不会让画布每秒闪一次 (也不烧 GPU)。"""
        n = self._l5_node()
        if n is None:
            return False
        p = n.setdefault("params", {})
        _same = (p.get("l5_state") == state) and (list(p.get("l5_lines") or []) == list(lines or []))
        if state:
            p["l5_state"] = state
            n["status"] = {"running": "running", "ok": "success", "error": "error",
                           "idle": "idle"}.get(state, "idle")
        if lines is not None:
            p["l5_lines"] = list(lines)[:3]
        if _same:
            return True                                                        # 无变化 → 不重绘
        it = self._items.get(n["id"])
        if it is not None:
            try:
                it.update()
            except Exception:                                                   # noqa: BLE001
                pass
        try:
            self.canvas._scene.update()
            self.canvas.viewport().update()
        except Exception:                                                       # noqa: BLE001
            pass
        return True

    # L5 闭环阶段全集 (与 tools/l5_annotate_train_loop.py:STAGES 同源, 只用于"完 N/M"的分母)
    L5_STAGES = ("interact", "annotate", "supervision", "slots", "L2_full", "L3_lora", "L4_lora",
                 "merge", "verify")

    def _l5_progress(self, st: dict):
        """(已完成数, 总数) —— 总数取"阶段全集"与"已跑过"的较大者 (--only 子集也不会出现 8/7 这种假数)"""
        done = len(st.get("stages_done") or [])
        return done, max(len(self.L5_STAGES), done)

    def _l5_banner_text(self, st: dict):
        """状态 → **画布顶部通栏横幅**文案 + 颜色档 (running/ok/error/note)。
        判据 (老倪 2026-09-28): 不打开日志栏, 一眼就能读出"L5 在哪个阶段/跑没跑完/为什么失败"。"""
        if not st:
            return "", "note"
        status = st.get("status")
        done, total = self._l5_progress(st)
        cur = st.get("stage") or "-"
        r = st.get("last_result") or {}
        res = st.get("results") or {}
        note = ""
        try:
            if time.time() < float(getattr(self, "_l5_note_until", 0)):
                note = str(getattr(self, "_l5_note", "")) + " · "
        except Exception:                                                       # noqa: BLE001
            note = ""
        if status == "running":
            _secs = 0
            try:
                _t0 = time.strptime(str(st.get("started") or ""), "%Y-%m-%d %H:%M:%S")
                _secs = max(0, int(time.time() - time.mktime(_t0)))
            except Exception:                                                   # noqa: BLE001
                _secs = 0
            return ("%s🟡 L5 运行中 · 阶段 %s (%d/%d) · 已跑 %ds"
                    % (note, cur, done, total, _secs), "running")
        if status == "failed":
            why = (r.get("reason") or r.get("error") or "")
            if not why:
                for _k in self.L5_STAGES:
                    _v = res.get(_k) or {}
                    if _v and not _v.get("ok"):
                        why = "%s: %s" % (_k, _v.get("reason") or "失败")
                        break
            return "🔴 L5 ❌ 失败: %s" % (str(why)[:90] or "未知原因"), "error"
        if status in ("done", "done_with_gaps"):
            _ticks = []
            for _k, _lab in (("L2_full", "L2 全量"), ("L3_lora", "L3 LoRA"),
                             ("L4_lora", "L4 LoRA"), ("merge", "merge")):
                _v = res.get(_k)
                if _v is not None:
                    _ticks.append("%s %s" % (_lab, "✓" if _v.get("ok") else "✗"))
            # 🐛 2026-09-29: 终态口径新增 done_with_gaps (链路验证通过但有如实记录的缺口, 如
            #   "尚未演示槽位"/"L2 零检出未过闸") —— 别再让编排把它报成"失败", 也别装作全绿。
            _gaps = st.get("gaps") or []
            _gtxt = (" · ⚠️ 缺口 " + ",".join(str(g) for g in _gaps)) if _gaps else ""
            return ("🟢 L5 ✅ 完成 · " + (" ".join(_ticks) if _ticks else "全链已跑完 (%d/%d)"
                                         % (done, total)) + _gtxt, "ok")
        return "", "note"

    def _l5_lines_from_state(self, st: dict) -> list:
        """状态 → 文案。⚠️ 2026-10-01 老倪: 「simulink画布 L5运行中, 这几个字, 太丑了,
        在下面终端显示信息就可以了, 赶紧删掉」⇒ **画布上不再画任何 L5 文字**(一律返回 []),
        同一份文案只在**内容变化时**写一次下面终端(1s 轮询不会刷屏)。
        想恢复画布文字: 把 `return []` 换回原组装(源码在 git 历史里)。"""
        if not st:
            return []
        done = st.get("stages_done") or []
        cur = st.get("stage") or "-"
        badge = {"running": "运行中", "done": "已完成", "failed": "失败",
                 "done_with_gaps": "已完成·有缺口"}.get(st.get("status"), st.get("status"))
        d = st.get("stage_detail") or {}
        _dn, _tt = self._l5_progress(st)
        l1 = "L5 %s · 阶段 %s · 完 %d/%d" % (badge, cur, _dn, _tt)
        if d.get("pid"):
            l1 += " · pid %s" % d["pid"]
        r = st.get("last_result") or {}
        l2 = ("批 %s" % os.path.basename((st.get("results", {}).get("annotate") or {}).get("batch_dir") or "")
              ) if (st.get("results", {}).get("annotate") or {}).get("batch_dir") else (r.get("reason") or r.get("stage") or "")
        if st.get("results", {}).get("supervision", {}).get("stats"):
            _s = st["results"]["supervision"]["stats"]
            l2 = "监督: 框 %s 映射 / %s 跳过 · 图 %s" % (_s.get("mapped_boxes"), _s.get("skipped_boxes"),
                                                        _s.get("images_written"))
        l3 = ""
        for k in ("L2_full", "L3_lora", "L4_lora", "merge"):
            v = (st.get("results") or {}).get(k)
            if v:
                l3 = "%s: %s" % (k, "OK" if v.get("ok") else (v.get("reason") or "失败"))
        _txt = " | ".join([x for x in (str(l1), str(l2), str(l3 or r.get("reason") or "")) if x])[:220]
        try:
            if _txt and _txt != getattr(self, "_l5_last_log", None):
                self._l5_last_log = _txt
                self._log("🧿 " + _txt)          # ← 只看下面终端 (内容变了才写一行)
        except Exception:                                                       # noqa: BLE001
            pass
        return []                                # ← 画布节点上不再画这几行字

    # ── 🚩 L5 反馈常显通道 (2026-09-28 老倪第 3 次投诉「点击运行还是没反馈」) ──
    # 判据: 点 ▶运行 的**那一刻**就要看得见 (不依赖 2s 轮询); 三处同显, 全部非阻塞:
    #   ① 画布正上方大横幅 (15pt 粗体高对比, 鼠标事件穿透) — 他盯的就是画布
    #   ② 运行按钮文字 = 他点的那颗按钮自己就是反馈面
    #   ③ 窗口标题 — 横幅放**最前**, 防 GNOME 超长省略号把它截掉
    def _l5_overlay(self):
        """画布顶部通栏大横幅 (懒建; WA_TransparentForMouseEvents → 绝不阻塞画布操作)"""
        lab = getattr(self, "_l5_banner_lab", None)
        if lab is not None:
            return lab
        try:
            from PyQt5.QtWidgets import QLabel
            from PyQt5.QtCore import Qt as _Qt
            cv = getattr(self, "canvas", None)
            if cv is None:
                return None
            lab = QLabel(cv)
            lab.setAttribute(_Qt.WA_TransparentForMouseEvents, True)   # 🔴 不阻塞: 点击照常穿透
            lab.setAlignment(_Qt.AlignCenter)
            lab.hide()
            self._l5_banner_lab = lab
            return lab
        except Exception:                                                       # noqa: BLE001
            return None

    def _l5_banner_show(self, text, kind="note"):
        """L5 状态**只写下面终端**, 画布上不再铺大字横幅。

        ⚠️ 2026-10-01 老倪: 「simulink画布 L5运行中, 这几个字, 太丑了, 在下面终端显示信息就可以了,
        赶紧删掉」⇒ 原实现是 viewport 上的 15pt 粗体 QLabel 大字(盖在图上面), 已改为只 _log()。
        保留函数名与签名 ⇒ 调用点一处不用改; 要恢复横幅就还原这一段(源码在 git 历史里)。"""
        try:
            if not text:
                return False
            # 🔇 2026-11-10 老倪: 「🎬 ✅ 🟢 L5 ✅ 完成 · 全链跑完 别刷屏, 都看不清文字了」——
            #   本函数被 _l5_poll 每 2s 无条件调用(旧横幅时代"每轮询重铺"是给 QLabel 用的),
            #   横幅改成只写终端后 ⇒ 同一句话每 2s 打一行, 把日志面板刷满。
            #   现在按**文案去重**: 同一状态只说一次; 状态/阶段真变了文案就变, 自然会再播报
            #   (_l5_poll 在 _key 变化时会清掉这个游标, 保证新一轮跑完仍看得见)。
            _txt = "🎬 " + str(text)
            if _txt != str(getattr(self, "_l5_log_last", "") or ""):
                self._l5_log_last = _txt
                self._log(_txt)                   # ← 下方终端 (同文案不重复)
            self._l5_banner_on = False
            try:
                _lab = getattr(self, "_l5_banner_lab", None)
                if _lab is not None:
                    _lab.hide()
            except Exception:                                                   # noqa: BLE001
                pass
            return True
        except Exception:                                                       # noqa: BLE001
            return False

    def _l5_banner_show_canvas_disabled(self, text, kind="note"):
        """(旧实现, 已停用) 把 L5 状态铺到画布正上方大横幅"""
        try:
            if not text:
                return False
            lab = self._l5_overlay()
            if lab is None:
                return False
            _bg, _fg, _bd = {"running": ("#3a2c00", "#ffd700", "#ffd700"),
                             "ok": ("#06301a", "#3fb950", "#3fb950"),
                             "error": ("#3a0a0a", "#ff6b6b", "#ff6b6b"),
                             "note": ("#0d1117", "#e6edf3", "#30363d")}.get(
                                 kind, ("#0d1117", "#e6edf3", "#30363d"))
            lab.setStyleSheet(
                "QLabel{background-color:%s;color:%s;border:2px solid %s;border-radius:8px;"
                "padding:8px 20px;font-size:15pt;font-weight:bold;font-family:Consolas;}"
                % (_bg, _fg, _bd))
            lab.setText(str(text))
            cv = lab.parentWidget()
            lab.adjustSize()
            _w = max(360, min(lab.sizeHint().width() + 46, max(360, cv.width() - 40)))
            _h = max(44, lab.sizeHint().height())
            lab.setGeometry(int((cv.width() - _w) / 2), 12, int(_w), int(_h))
            lab.show()
            lab.raise_()
            self._l5_banner_on = True
            return True
        except Exception:                                                       # noqa: BLE001
            return False

    def _l5_banner_hide(self):
        """收掉 L5 大横幅 (只收自己, 不动别的界面)"""
        try:
            lab = getattr(self, "_l5_banner_lab", None)
            if lab is not None and lab.isVisible():
                lab.hide()
            self._l5_banner_on = False
        except Exception:                                                       # noqa: BLE001
            pass

    def _l5_start_poll(self, interval_ms: int = 1000):
        """挂**常驻** L5 状态轮询 (幂等: 重复调用不重复建表)。
        2026-09-28: 画布一打开就调 (open_state_space) —— 闭环不管是画布点的还是别处起的,
        画布都能看到阶段在动 (老倪判据: 不打开日志就能看见)。"""
        try:
            t = getattr(self, "_l5_timer", None)
            if t is None:
                t = QTimer(self)
                t.timeout.connect(self._l5_poll)
                self._l5_timer = t
            t.setInterval(int(interval_ms))
            if not t.isActive():
                t.start()
            self._l5_poll(force=True)
            return True
        except Exception:                                                       # noqa: BLE001
            return False

    def _l5_btn_sync(self, state, stage="", done=0, total=0):
        """运行按钮文字随状态走 (他点的那颗按钮自己就是反馈面)。
        ⚠️ 不 disable —— 常按常新, 绝不把界面卡在他手里。"""
        try:
            b = getattr(self, "btn_run", None)
            if b is None:
                return
            b.setText("⏳ L5 · %s · %d/%d" % (stage or "启动中", done, total)
                      if state == "running" else "▶ 运行")
            if not b.isEnabled():
                b.setEnabled(True)
        except Exception:                                                       # noqa: BLE001
            pass

    def on_l5_annotate_train(self, node=None):
        """▶运行(档位=L5) / 双击 L5 节点 → 启动/查看 L5 标注→训练闭环 (后台异步)"""
        # 🚩 2026-09-28 老倪第 3 次投诉「点击运行没反应」⇒ **点击瞬间先给反馈**, 不等 2s 轮询;
        #    即使后台随后立刻失败, 也要先让他看到"已收到"。
        self._l5_click_ts = time.time()
        self._l5_run_seen = True              # 他点了 ▶运行 ⇒ 之后的失败必须正常播报 (不再算"旧记录")
        self._l5_banner_show("⏳ 已收到 ▶运行 — L5 标注→训练闭环 启动中…", "running")
        self._log("════ 🟡 已收到 ▶运行 (L5 标注→训练闭环) ════")
        self._l5_btn_sync("running", "已收到", 0, 0)
        _p = self._l5_paths()
        pid = self._l5_pid()
        st = self._l5_state()
        if pid:
            self._log(f"🧿 L5 闭环已在运行 (pid {pid} · 阶段 {st.get('stage')}) → 画布显示当前进度, 不重复启动")
        elif not (os.path.isfile(_p["py"]) and os.path.isfile(_p["script"])):
            self._log("❌ L5 闭环缺文件: %s / %s" % (_p["py"], _p["script"]))
        else:
            import subprocess as _sp                                              # noqa: PLC0415
            cmd = [_p["py"], _p["script"], "--run"]
            try:
                os.makedirs(_p["work"], exist_ok=True)
                p = _sp.Popen(cmd, cwd=_p["root"], start_new_session=True,
                              stdout=open(os.path.join(_p["work"], "gui_launch.log"), "a"),
                              stderr=_sp.STDOUT)
                self._log(f"🧿 L5 标注→训练闭环已启动 (后台异步 · 编排 pid {p.pid})")
                self._log("   ├ ① 自动标注: 6 路实拍 → DeepSeek-V4-Flash 视觉语言理解 (每路 ~120s, 不阻塞 GUI)")
                self._log("   ├ ② 监督数据: L2 YOLO 数据集(data/datasets/yolo_annot_l5vlm) + L3/L4 监督 manifest")
                self._log("   └ ③ 自动训练(串行): L2 YOLO 全量 → L3 SmolVLA LoRA → L4 INTACT LoRA → merge")
                self._log("   状态: ~/zmax/zmax_data/l5_loop/state.json · 日志 ~/zmax/zmax_data/l5_loop/*.log")
            except Exception as e:                                              # noqa: BLE001
                self._log(f"❌ L5 闭环启动失败: {type(e).__name__}: {e}")
        # 🔁 画布徽章轮询 (主线程 QTimer; 每 1s 把 state.json 画到 L5 节点 + 画布大横幅 + 标题 + 按钮)
        self._l5_start_poll(1000)
        try:
            _n = self._l5_node()
            if _n is not None and _n["id"] in self._items:
                _it = self._items[_n["id"]]
                # 🐛 2026-09-28 修: 原来直接把 **scenePos()** 当全局屏幕坐标喂 _show_bubble
                #   (scene 坐标 ≠ 屏幕像素) → 气泡飘到别的窗口/画布外, 老倪根本没看见。
                #   正确口径同 _state_space_hint: scene → viewport → global。
                gp = self.canvas.mapToGlobal(
                    self.canvas.mapFromScene(_it.sceneBoundingRect().center()))
                _msg = ("🧿 L5 闭环已在运行 · 阶段 %s\n看画布顶部大横幅" % (st.get("stage") or "-")
                        if pid else "🧿 L5 标注→训练闭环已启动\n看画布顶部大横幅 + 运行按钮")
                self._show_bubble(gp, _msg, ms=5000)
        except Exception:                                                       # noqa: BLE001
            pass

    def _l5_mark_open(self):
        """画布**打开这一刻**记基线 —— 打开时就存在的旧失败不播报。

        老倪 2026-09-28: 「打开状态空间工程后不要显示上次 L5 失败, 太明显了, 很丑, 删掉」。
        口径: 记下打开时的 run_ts/started 当"旧记录指纹" + 清零"本次见过它跑"的标志;
        之后只有**本次界面里真见过它跑**(state=running 或点过 ▶运行)之后的失败才播报。"""
        st = self._l5_state()
        self._l5_base_key = str(st.get("run_ts") or st.get("started") or "")
        self._l5_run_seen = False
        self._l5_stale_logged = None

    def _l5_is_stale_fail(self, st: dict) -> bool:
        """status=failed 是否为「打开画布之前」留下的旧失败 (是 → 界面上不显示)。
        state.json 原文一字不动 (证据保留), 只是不铺红横幅/不进窗口标题/徽章回 idle。"""
        if str(st.get("status")) != "failed":
            return False
        if getattr(self, "_l5_run_seen", False):
            return False
        return (str(st.get("run_ts") or st.get("started") or "")
                == str(getattr(self, "_l5_base_key", "") or ""))

    def _l5_poll(self, force=False):
        """把 L5 闭环状态画到画布 (阶段结束后自动停轮询)
        2026-09-28 老倪: 「点击运行没反应」⇒ 反馈必须显眼: 阶段变化大喊一次 + 窗口标题常显横幅"""
        st = self._l5_state()
        pid = self._l5_pid()
        state = "idle"
        if pid:
            state = "running"
            self._l5_run_seen = True          # 本次界面里见过它跑 ⇒ 之后的失败要正常播报
        elif st.get("status") == "done":
            state = "ok"
        elif st.get("status") == "failed":
            state = "error"
        if state == "error" and self._l5_is_stale_fail(st):
            # 🚫 打开工程就看到的旧失败: 不铺红横幅、不进标题、徽章回 idle (只在日志留一行安静的实话)
            _sk = str(st.get("run_ts") or st.get("started") or "")
            if getattr(self, "_l5_stale_logged", None) != _sk:
                self._l5_stale_logged = _sk
                self._log("· 上次 L5 闭环未跑完 (阶段 %s · %s) — 旧记录, 画布上不播报; 点 ▶运行 会重新开始"
                          % (str(st.get("stage") or "-"), (str(st.get("started") or "")[5:16] or "-")))
            state = "idle"
            st = {}                            # 徽章/进度文案也走 idle 版
        _lines = self._l5_lines_from_state(st)
        self._l5_badge(state=state, lines=_lines)
        # ── 显眼反馈 (老倪点运行要立刻看得见; 三处同显, 全部非阻塞) ─────────────────
        try:
            stage = str(st.get("stage") or "")
            done_n, total_n = self._l5_progress(st)
            _key = "%s|%s|%s" % (state, stage, done_n)
            _banner = {
                "running": "🟡 L5 运行中 · 阶段 %s · 完成 %d/%d" % (stage or "启动中", done_n, total_n),
                "ok": "🟢 L5 ✅ 完成 · 全链跑完",
                "error": "🔴 上次 L5 失败: %s" % (str(st.get("fail_reason") or st.get("reason")
                                                   or (st.get("last_result") or {}).get("reason")
                                                   or st.get("stage") or "未知原因")[:56]),
                "idle": "⚪ L5 未运行 — 点 ▶运行 启动",
            }.get(state, "")
            # ❶ 画布正上方大横幅: **每次轮询都重铺** (不只在状态变化时) — 换页/遮挡后不用管, 它自己回来
            if state == "running":
                self._l5_err_seen = None      # 新一轮启动 → 允许下次失败重新提示
                self._l5_banner_show("⏳ " + _banner, "running")
            elif state == "ok":
                self._l5_err_seen = None
                self._l5_banner_show("✅ " + _banner, "ok")
            elif state == "error":
                # 老倪: 「上次 L5 失败, 这个提示还是无法关掉」⇒ 失败横幅只闪 15s 自行收掉, 不再常驻
                _es = getattr(self, "_l5_err_seen", None)
                if _es is None:
                    _es = self._l5_err_seen = time.time()
                if time.time() - _es < 15:
                    self._l5_banner_show("❌ " + _banner, "error")
                else:
                    self._l5_banner_hide()
            elif time.time() - float(getattr(self, "_l5_click_ts", 0)) > 10:
                # 空闲 + 点运行已过 10s → 才收横幅 (点击瞬间那条"已收到"先留 10s, 保证他看见)
                self._l5_banner_hide()
            # ❷ 运行按钮文字 (他点的那颗按钮自己就是反馈面; 不 disable, 不卡他)
            self._l5_btn_sync(state, stage, done_n, total_n)
            # ❸ 状态/阶段一变就大喊一次 (老倪盯终端 + 底部日志栏)
            if getattr(self, "_l5_last_key", None) != _key:
                self._l5_last_key = _key
                self._l5_log_last = None      # 🔁 状态/阶段/进度真变了 ⇒ 允许同一文案再播报一次 (跨轮次)
                if state == "running":
                    self._log("════ %s ════" % _banner)
                    for _l in _lines[:3]:
                        self._log("      ├ %s" % str(_l)[:90])
                elif state in ("ok", "error"):
                    self._log("════ %s ════" % _banner)
                    for _k in ("annotate", "supervision", "slots", "L2_full", "L3_lora", "L4_lora", "merge"):
                        _v = (st.get("results") or {}).get(_k)
                        if _v:
                            self._log("      %s %-12s %s" % ("✅" if _v.get("ok") else "❌", _k,
                                                             str(_v.get("reason") or (("%.0fs" % (_v.get("secs") or 0)) if _v.get("secs") else ""))[:70]))
            # ❹ 窗口标题: **横幅放最前** —— GNOME 标题居中且超长省略号, 放末尾会被截成看不见
            _w = self.window()
            if _w is not None:
                _base = getattr(self, "_win_title_base", None)
                if not _base:
                    _base = _w.windowTitle() or "XSpace ZMAX"
                    self._win_title_base = _base
                if state == "idle" and not getattr(self, "_ar_play_on", False):
                    _w.setWindowTitle(_base)
                else:
                    _w.setWindowTitle("%s   —   %s" % (_banner, _base))
        except Exception:                                                       # noqa: BLE001
            pass
        # 🔁 2026-09-28: **不再停表**。旧逻辑跑完就 t.stop() → 画布/标题/按钮冻结在最后一次状态上,
        #   而老倪的判据是"任何时候点运行都看得见" ⇒ 画布开着就常驻轮询 (只读一份 json, 开销可忽略;
        #   内容没变时不重绘, 见 _l5_badge)。

    def on_l5_loop_node(self, node):
        """双击 L5 节点 → 画布刷新状态 + 日志打印闭环产物 (状态唯一依据=state.json)"""
        st = self._l5_state()
        if not st:
            self._log("🧿 L5 闭环: 尚无运行记录 (~/zmax/zmax_data/l5_loop/state.json 不存在) — "
                      "选 L5 档后点 ▶运行 启动")
            self._l5_badge(state="idle")
            return
        pid = self._l5_pid()
        self._log(f"🧿 L5 闭环状态: {st.get('status')} · 阶段 {st.get('stage')} · "
                  f"完成 {len(st.get('stages_done') or [])}/7 · " + (f"运行中 pid {pid}" if pid else "无在跑进程"))
        for k in ("annotate", "supervision", "L2_full", "L3_lora", "L4_lora", "merge", "verify"):
            v = (st.get("results") or {}).get(k)
            if not v:
                continue
            extra = ""
            if k == "annotate":
                extra = " 批次 %s" % os.path.basename(v.get("batch_dir") or "")
            if k == "supervision" and v.get("stats"):
                extra = " 框 %s→映射%s / 跳过%s · L2 数据集 %s" % (
                    v["stats"].get("mapped_boxes"), v["stats"].get("images_written"),
                    v["stats"].get("skipped_boxes"), (v.get("build") or {}).get("n_train"))
            self._log("   %s %-12s %s%s" % ("✅" if v.get("ok") else "❌", k,
                                            v.get("reason") or ("%.0fs" % (v.get("secs") or 0)), extra))
        if (st.get("results") or {}).get("supervision", {}).get("supdir"):
            self._log("   监督产物: %s" % st["results"]["supervision"]["supdir"])
        self._l5_poll(force=True)

    def _toggle_cap(self, node, level=None):
        """🧭 能力档位 radio 开关 (2026-09-09 设计 / 2026-09-28 增 L5): level=None → 循环下一档
        (双击); 指定 L2/L3/L4/L5 → 单击圆钮直选。档位写 node.params.cap_level (画布重绘)
        + self._cap_level (▶运行消费), ▶运行 按档位配置任务链。
        L5 = 大模型视觉语言自动标注 → L2/L3/L4 监督数据 + 标注完自动训练 (on_l5_annotate_train)"""
        p = node.setdefault("params", {})
        cur = str(p.get("cap_level") or getattr(self, "_cap_level", None) or "L2").upper()
        # 🎯 2026-09-10: L4D 并入 L4
        cur = {"L4D": "L4"}.get(cur, cur if cur in ("L2", "L3", "L4", "L5") else "L2")
        if level is None:
            level = {"L2": "L3", "L3": "L4", "L4": "L5", "L5": "L2"}.get(cur, "L2")
        else:
            level = str(level).upper()
            level = {"L4D": "L4"}.get(level, level if level in ("L2", "L3", "L4", "L5") else "L2")
        p["cap_level"] = level
        self._cap_level = level
        self._cap_publish()          # 档位即时落盘 (表/太阳系按它决定哪几层有力输出)
        # 🐛 2026-09-09: 切档后重置单步/播放序 — 旧序按上一档位过滤 (L2 35节点),
        #   不重置则切 L3 后单步仍走 L2 序, 永远进不了 VLM/Flow-Matching (老倪实锤)
        _tmr = getattr(self, "_ss_timer", None)
        _playing = _tmr is not None and getattr(_tmr, "isActive", lambda: False)()
        for _a in ("_ss_step_order", "_step_order"):
            if hasattr(self, _a):
                setattr(self, _a, None)
        if not _playing and hasattr(self, "_ss_order"):
            setattr(self, "_ss_order", None)   # 播放中不动播放序 (tick 正用), 下轮重建
        self._ss_step_idx = 0
        it = self._items.get(node["id"])
        if it is not None:
            it.update()
        self.canvas._scene.update()
        desc = {"L2": "基础: 插装即完成 (insert 8段)",
                "L3": "L3 全链: 插→拔→AOI→放回 (13段)",
                "L4": "L4 抗干扰 90°: 来料转台90°外力干扰+绕z抓横回正+插拔闭环+AOI镜头对焦点+光耦合η (全真物理)",
                "L5": "L5 大模型视觉语言自动标注 → L2/L3/L4 监督数据 → 自动训练 (L2 YOLO 全量 / L3 SmolVLA LoRA / "
                      "L4 INTACT LoRA→merge); 点 ▶运行 后台异步跑, 画布 L5 节点显示进度"}.get(level, level)
        self._log(f"🧭 能力档位 → **{level}** [{desc}] (下次 ▶运行生效)")
        if level == "L5":
            self._log("   └ L5 = 标注→训练闭环: 选 L5 后点 ▶运行 即启动 "
                      "(tools/l5_annotate_train_loop.py; 异步后台, GUI 不阻塞)")
        try:
            self._sync()
        except Exception:
            pass
        return (True, f"能力档位: {level} ({desc})")

    def _export_skill_action(self, node):
        """🧩 原子技能 → action JSON (2026-08-09 老倪: W²-VLA Token 落地)
        单技能: 双击技能节点 → 生成该技能的 action 定义 JSON"""
        import json as _j, os as _os, time as _t
        p = node.get("params", {})
        act = {
            "format": "zmax-skill-action",
            "generated": _t.strftime("%Y%m%d_%H%M%S"),
            "skill_id": p.get("skill_id", ""),
            "name": node.get("name", "").replace("🧩 ", ""),
            "tokens": p.get("tokens", {}),
            "action": p.get("action", "operate"),
            "modalities": p.get("modalities", []),
            "encoding": p.get("encoding", {}),
            "gate": p.get("gate", 0.5),
            "input": {"topic": "/dds/cond/" + (p.get("skill_id", "skill").lower())},
            "output": {"topic": "/dds/action/" + (p.get("skill_id", "skill").lower())},
        }
        repo = _repo_root_path()
        out = _os.path.join(repo, "flows", f"action_{p.get('skill_id', 'skill')}.json")
        _j.dump(act, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        self._log(f"🧩 技能 action 已导出: {out}")
        return out

    def export_all_skill_actions(self):
        """🧩 导出画布上全部原子技能 → action JSON (汇总文件, 画板可加载)"""
        import json as _j, os as _os, time as _t
        skills = [n for n in self.nodes if n.get("type") == "skill"]
        if not skills:
            self._log("⚠️ 画布上没有原子技能节点")
            return
        acts = []
        for n in skills:
            p = n.get("params", {})
            acts.append({
                "skill_id": p.get("skill_id", ""),
                "name": n.get("name", "").replace("🧩 ", ""),
                "tokens": p.get("tokens", {}),
                "action": p.get("action", "operate"),
                "modalities": p.get("modalities", []),
                "encoding": p.get("encoding", {}),
                "gate": p.get("gate", 0.5),
            })
        flow = {
            "format": "zmax-actions",
            "generated": _t.strftime("%Y%m%d_%H%M%S"),
            "count": len(acts),
            "actions": acts,
        }
        repo = _repo_root_path()
        out = _os.path.join(repo, "flows", f"actions_{_t.strftime('%Y%m%d_%H%M%S')}.json")
        _j.dump(flow, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        self._log(f"🧩 已导出 {len(acts)} 个技能 action → {out} (画板可加载)")
        return out

    def open_atomic_skill_flow(self, btn_name="🧩 原子"):
        """🧩 原子按钮 (2026-08-09 老倪 v4): SCN-01/02/03 三场景全链, 共用 1 个 SYS1
        每场景: 场景node → 原子技能序列 → 结构条件
        三场景结构条件 → 汇聚 1 个 SYS1 动作系统 → action 输出节点"""
        import os as _os, json as _j, time as _t
        repo = _repo_root_path()
        sp = _os.path.join(repo, "flows", "scene_skills_3scenarios.json")
        try:
            scenes = _j.load(open(sp, encoding="utf-8")).get("scenes", [])
        except Exception as e:
            self._log(f"❌ 场景库读取失败: {e}")
            return
        if not scenes:
            self._log("❌ 场景库为空")
            return
        if self.nodes:
            if not self._qmsg_yes("🧩 原子技能全场景", "将清空当前画布, 重建 SCN-01/02/03 三场景全链?"):
                return
        self.clear()
        old_sync = self._sync
        self._sync = lambda: None
        old_undo = getattr(self, "_suspend_undo", False)
        self._suspend_undo = True
        try:
            _ICON = {"SCN-01": "🔌", "SCN-02": "🤖", "SCN-03": "🔍"}
            _co_nodes = []  # 三场景结构条件节点 (汇聚到同一 SYS1)
            for _si, scene in enumerate(scenes):
                _sid = scene.get("id", f"SCN-{_si+1:02d}")
                _row_y = 60 + _si * 680  # 🐛 2026-08-09: 行距 680 (技能 7×90=630 不重叠)
                # ① 场景节点 (左)
                sn = self.add_node("scene", f"{_ICON.get(_sid,'🏭')} {_sid} {scene.get('name','')[:12]}",
                                   80, _row_y, {"scene_id": _sid,
                                                "desc": scene.get("description", "")[:70]})
                # ② 原子技能序列 (atoms 去重, 中列竖排)
                atoms = []
                for st in scene.get("process_steps", []):
                    for a in st.get("atoms", []):
                        if a not in atoms:
                            atoms.append(a)
                _px, _py = 320, _row_y - 40
                _prev = sn
                for _ai, atom in enumerate(atoms):
                    _aid = atom.split(" ")[0]
                    _anm = atom[len(_aid):].strip() or _aid
                    an = self.add_node("skill", f"🧩 {_aid} {_anm[:10]}", _px, _py + _ai * 90, {  # 🐛 间距 90 不重叠
                        "skill_id": _aid, "scene": _sid, "step": _ai + 1,
                        "action": "operate", "gate": 0.5,
                        "desc": f"{_sid} 第{_ai+1}步: {_anm}"})
                    _fi = self._items.get(_prev["id"]); _ti = self._items.get(an["id"])
                    if _fi and _ti:
                        self.add_link(_fi, _ti, "next")
                    _prev = an
                # ③ 结构条件 (每场景一个)
                _perf = scene.get("performance", {})
                cn = self.add_node("coord_overlay",
                                   f"🧩 结构条件 · {_sid}", _px + 260, _row_y + 200, {  # 🐛 对齐技能列中部
                                       "cond_ref": _sid, "skill": scene.get("name", ""),
                                       "scene": _sid, "gate": 0.5,
                                       "desc": f"🏭 {scene.get('name','')[:14]} 条件编码 (成功率{_perf.get('operation_success_rate','')}, 节拍{_perf.get('cycle_time','')})"})
                _fi = self._items.get(_prev["id"]); _ti = self._items.get(cn["id"])
                if _fi and _ti:
                    self.add_link(_fi, _ti, "cond")
                _co_nodes.append(cn)
                self._log(f"🏭 {_sid} 场景链已建: 场景→{len(atoms)}技能→结构条件")
            # ④ 共用 1 个 SYS1 动作系统 (三场景结构条件汇聚)
            s1 = self.add_node("system", "🧠 SYS1 动作系统", 950, 300, {
                "layer": "sys1", "shared": True,
                "desc": "三场景共用: 接收 SCN-01/02/03 结构条件编码, 执行动作序列"})
            for cn in _co_nodes:
                _ci = self._items.get(cn["id"]); _s1i = self._items.get(s1["id"])
                if _ci and _s1i:
                    self.add_link(_ci, _s1i, "action")
            # ⑤ action 输出节点群 (2026-08-09 老倪: A00~A10 全是 SYS1 的输出)
            #   A001 精密对准 ~ A010 锡焊/钎焊 (操作动作系列, 每动作一个输出节点)
            _A_NAMES = {"A000": "动作库", "A001": "精密对准", "A002": "插入/拔出",
                        "A003": "压装/扣合", "A004": "旋拧/锁付", "A005": "扭矩/角度控制",
                        "A006": "轨迹跟踪加工", "A007": "点胶/涂布/喷涂", "A008": "贴标/贴装",
                        "A009": "撕膜/贴膜", "A010": "锡焊/钎焊"}
            _s1i = self._items.get(s1["id"])
            _act_prev = None
            for _ai in range(1, 11):
                _aid = f"A{_ai:03d}"
                _ax = 1250 + (_ai - 1) % 5 * 190
                _ay = 180 + (_ai - 1) // 5 * 120
                act = self.add_node("action", f"🎯 {_aid} {_A_NAMES.get(_aid, '')[:8]}", _ax, _ay, {
                    "action_out": f"/dds/action/{_aid.lower()}",
                    "scene": "SCN-01/02/03", "gate": 0.5,
                    "desc": f"{_aid} {_A_NAMES.get(_aid, '')} — SYS1 动作输出"})
                _ai2 = self._items.get(act["id"])
                if _s1i and _ai2:
                    self.add_link(_s1i, _ai2, "action")
                _act_prev = act
            # action 汇聚输出
            act_all = self.add_node("action", "📤 Action 汇总", 1250 + 5 * 190 - 100, 180 + 2 * 120, {
                "action_out": "/dds/action/scn_all",
                "scene": "SCN-01/02/03", "gate": 0.5,
                "desc": "A001~A010 动作汇总输出: /dds/action/scn_all (画板可加载)"})
            _ai2 = self._items.get(act_all["id"])
            if _s1i and _ai2:
                self.add_link(_s1i, _ai2, "action")
        finally:
            self._sync = old_sync
            self._suspend_undo = old_undo
            self._sync()
            self.canvas._scene.update()
        self._log(f"🧩 原子技能全场景已建: {len(scenes)} 场景 → 共用 SYS1 → action 输出")

    def open_scene(self, scene_id, node=None):
        """🏭 场景: 打开 ECS 链接 (传场景 JSON) + 建场景节点链 (2026-08-09 老倪)
        数据源: flows/scenes.json — 光模块工厂三大场景 (插拔/搬运/光学检测)
        ECS 链接: https://datadrive.world/scene.html?scene=<scene_id>&json=<base64>"""
        import os as _os, json as _j, base64 as _b64, urllib.parse as _up
        repo = _repo_root_path()
        p = _os.path.join(repo, "flows", "scene_skills_3scenarios.json")
        if not _os.path.exists(p):
            self._log(f"❌ 场景库不存在: {p}")
            return
        try:
            data = _j.load(open(p, encoding="utf-8"))
            scene = next((s for s in data.get("scenes", []) if s.get("id") == scene_id), None)
            if scene is None:
                scene = next((s for s in data.get("scenes", []) if s.get("scene_id") == scene_id), None)
        except Exception as e:
            self._log(f"❌ 场景库解析失败: {e}")
            return
        if not scene:
            self._log(f"❌ 场景不存在: {scene_id}")
            return
        # 1) 2026-11-12 老倪「全删云端出口」: 原打开 datadrive.world/scene-3d.html (云端 3D 场景页) 已删除,
        #    改为打开本机 AR/3D 页 (8797, 在役) —— 有本地产物就不给死链; 本机页没起就如实说。
        try:
            from PyQt5.QtCore import QUrl
            from PyQt5.QtGui import QDesktopServices
            _local3d = "http://127.0.0.1:8797/?cam=arm"
            _alive = False
            try:
                import urllib.request as _ur
                _alive = _ur.urlopen("http://127.0.0.1:8797/", timeout=2).status == 200
            except Exception:
                _alive = False
            if _alive:
                QDesktopServices.openUrl(QUrl(_local3d))
                self._log(f"🏭 已打开本机 3D/AR 场景页: {scene_id} → {_local3d} (云端场景页已删除)")
            else:
                self._log(f"🏭 {scene_id}: 云端 3D 场景页已随云端出口删除; 本机 8797 未起 ⇒ 先起 AR 页再看 3D")
        except Exception as e:
            self._log(f"⚠️ 打开 3D 失败: {e}")
        # 2) 建场景节点链 (画布: 场景节点 + 技能节点序列 → 结构条件 → SYS1)
        self._build_scene_flow(scene, node)

    def _build_scene_flow(self, scene, scene_node=None):
        """🏭 场景节点链: 场景 → 技能序列 (skill) → 结构条件 (coord_overlay) → SYS1"""
        import os as _os, json as _j, time as _t
        repo = _repo_root_path()
        tk_p = _os.path.join(repo, "flows", "atomic_skill_tokens.json")
        try:
            tks = {s["skill_id"]: s for s in _j.load(open(tk_p, encoding="utf-8")).get("skills", [])}
        except Exception:
            tks = {}
        if scene_node:
            sx, sy = scene_node.get("x", 200), scene_node.get("y", 150)
        else:
            sx, sy = 120, 150
        prev = None
        # 🐛 兼容用户场景库: process_steps (用户) / process (旧)
        _steps = scene.get("process_steps") or scene.get("process") or []
        _perf = scene.get("performance") or scene.get("metrics") or {}
        for i, step in enumerate(_steps):
            sid = step.get("skill_id", "")
            tk = tks.get(sid, {})
            # 技能节点
            _sid = scene.get("scene_id") or scene.get("id") or ""
            sn = self.add_node("skill", f"🧩 {sid} {step.get('name','')[:14]}", sx, sy + i * 90, {
                "skill_id": sid, "tokens": tk.get("tokens", {}),
                "action": step.get("action", "operate"), "gate": 0.5,
                "scene": _sid, "step": step.get("step", i + 1),
                "desc": step.get("desc", "")[:60]})
            if prev:
                fi = self._items.get(prev["id"]); ti = self._items.get(sn["id"])
                if fi and ti:
                    self.add_link(fi, ti, "next")
            prev = sn
        # 结构条件节点 (场景级)
        cn = self.add_node("coord_overlay", f"🧩 结构条件 · {_sid}", sx + 260, sy, {
            "cond_ref": _sid, "skill": scene.get("name", ""),
            "tokens": {"scene": _sid}, "gate": 0.5,
            "desc": f"🏭 {str(scene.get('name', ''))[:20]} 条件编码 (成功率{_perf.get('operation_success_rate', '')}, 节拍{_perf.get('cycle_time', '')})"})
        # 技能 → 结构条件
        if prev:
            fi = self._items.get(prev["id"]); ti = self._items.get(cn["id"])
            if fi and ti:
                self.add_link(fi, ti, "cond")
        # SYS1 动作系统
        s1 = self.add_node("system", "🧠 SYS1 动作系统", sx + 260, sy + 120, {
            "layer": "sys1", "desc": f"执行 {str(scene.get('name', ''))[:16]} — 原子技能序列落地"})
        si = self._items.get(cn["id"]); s1i = self._items.get(s1["id"])
        if si and s1i:
            self.add_link(si, s1i, "action")
        self._log(f"🏭 场景 {_sid} 节点链已建: 场景→{len(_steps)}技能→结构条件→SYS1")
        self._sync()

    def open_scene_link(self, scene_id):
        """🏭 场景 → ① POST 场景 JSON 到 ECS scene-api.php ② 打开 3D 链接 (2026-08-09 老倪+web)
        POST: https://datadrive.world/scene-api.php/<insert|handle|aoi> (web 格式 name/skills/specs/kpi)
        URL: scene-3d.html?scene=<k>&json=<base64> — 页面渲染场景工艺指标/结构尺寸/工序
        🐛 WSL 无 xdg-open → QDesktopServices 找不到浏览器 → 用 cmd.exe start (Windows 默认浏览器)"""
        import os as _os, json as _j, base64 as _b64, urllib.parse as _up, subprocess as _sp
        import urllib.request as _rq
        _SCENE3D = {"SCN-01": "insert", "SCN-02": "handle", "SCN-03": "aoi"}
        _k = _SCENE3D.get(scene_id, scene_id.lower())
        url = ""  # 2026-11-12 全删云端出口: 云端 scene-3d.html 已删除 (下面改开本机 8797)
        _scene = None
        try:
            _repo = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
            _sp2 = _os.path.join(_repo, "flows", "scene_skills_3scenarios.json")
            _data = _j.load(open(_sp2, encoding="utf-8"))
            _scene = next((s for s in _data.get("scenes", []) if s.get("id") == scene_id), None)
            if _scene:
                _b = _b64.b64encode(_j.dumps(_scene, ensure_ascii=False).encode()).decode()
                _unused_b64 = _b  # 原 url += &json=<base64> 只服务云端页面, 已删除
        except Exception:
            pass
        # 2026-11-12 老倪「全删云端出口 / 连按钮一起删」:
        #   原 ① POST 场景 JSON 到 datadrive.world/scene-api.php → 删除 (云端 ECS 已下线, 不再外呼);
        #   原 ② 打开云端 scene-3d.html → 改开本机 AR/3D 页 (8797, 在役)。
        _local3d = "http://127.0.0.1:8797/?cam=arm"
        try:
            _alive = False
            try:
                with _rq.urlopen("http://127.0.0.1:8797/", timeout=2) as _r:
                    _alive = _r.status == 200
            except Exception:
                _alive = False
            if _alive:
                _sp.Popen(["cmd.exe", "/c", "start", "", _local3d],
                          stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, cwd="/mnt/c/Windows")
                self._log(f"🏭 已打开本机 3D/AR 页: {scene_id} → {_local3d} (云端场景页与上传已删除)")
            else:
                self._log(f"🏭 {scene_id}: 云端场景页已删除; 本机 8797 未起 ⇒ 先起 AR 页再看 3D")
        except Exception as e:
            self._log(f"⚠️ 打开 3D 失败: {e}")

    def _open_scene(self, node):
        """双击场景节点 (2026-08-09 老倪 v2): 打开 场景JSON上传窗口
        UI: JSON 预览 + 上传链接 + 📤 上传按钮 + 上传结果 (窗口设计)"""
        import os as _os, json as _j, base64 as _b64, urllib.parse as _up, urllib.request as _rq, re as _re, subprocess as _sp
        sid = node.get("params", {}).get("scene_id", "")
        # 读场景 JSON
        _repo = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
        _sp2 = _os.path.join(_repo, "flows", "scene_skills_3scenarios.json")
        _scene = None
        try:
            _data = _j.load(open(_sp2, encoding="utf-8"))
            _scene = next((s for s in _data.get("scenes", []) if s.get("id") == sid), None)
        except Exception as e:
            self._log(f"❌ 场景库读取失败: {e}")
            return
        if not _scene:
            self._log(f"❌ 场景不存在: {sid}")
            return
        # 转换 web 格式 payload
        def _num(v):
            m = _re.search(r"\d+(\.\d+)?", str(v))
            try:
                return float(m.group(0)) if m else 0.0
            except Exception:
                return 0.0
        _sr = _num(_scene.get("performance", {}).get("operation_success_rate", ""))
        _payload = {
            "name": _scene.get("name", sid),
            "skills": [f"{st.get('step', i+1)}.{st.get('name', '')}" for i, st in enumerate(_scene.get("process_steps", []))],
            "specs": {
                "success_rate": round(_sr / 100.0, 4) if _sr > 1 else _sr,
                "cycle_time": _num(_scene.get("performance", {}).get("cycle_time", "")),
            },
            "kpi": _scene.get("performance", {}),
        }
        _json_str = _j.dumps(_payload, ensure_ascii=False, indent=2)
        _SCENE3D = {"SCN-01": "insert", "SCN-02": "handle", "SCN-03": "aoi"}
        _k = _SCENE3D.get(sid, sid.lower())
        # 2026-11-12 全删云端出口: 原 _api_url (scene-api.php) / _view_url (scene-3d.html) 已删除。
        #   本窗口现在只做: 本地 JSON 预览 → 复制 / 存到 reports/ → 3D 视图(本机 8797)
        # ── UI ──
        from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                                     QPlainTextEdit, QPushButton, QLineEdit)
        dlg = QDialog(self)
        dlg.setWindowTitle(f"🏭 场景 JSON · {sid} ({_scene.get('name', '')[:20]}) · 本地")
        dlg.setMinimumSize(640, 560)
        dlg.setStyleSheet("""
            QDialog { background:#0d1117; }
            QLabel { color:#e6edf3; font-size:11pt; }
            QPlainTextEdit { background:#161b22; color:#c9d1d9; border:1px solid #30363d; border-radius:6px; font-family:'Consolas','Menlo',monospace; font-size:11pt; padding:6px; }
            QLineEdit { background:#161b22; color:#00d4aa; border:1px solid #30363d; border-radius:4px; padding:5px 8px; font-size:11pt; }
            QPushButton { background:#21262d; color:#e6edf3; border:1px solid #30363d; border-radius:4px; padding:7px 14px; font-weight:600; }
            QPushButton:hover { border-color:#00d4aa; color:#00d4aa; }
        """)
        lay = QVBoxLayout(dlg)
        # 头部信息
        _perf = _scene.get("performance", {})
        hdr = QLabel(f"📋 {_scene.get('name', '')}  ({sid} · {_scene.get('category', '')})\n"
                     f"📊 成功率 {_perf.get('operation_success_rate', '')} · 节拍 {_perf.get('cycle_time', '')}")
        hdr.setWordWrap(True)
        hdr.setStyleSheet("color:#00d4aa; font-weight:700; font-size:7.5pt;")
        lay.addWidget(hdr)
        # JSON 预览 (🆕 2026-08-30: _CodeEdit — 右键菜单显式深色, 修全黑)
        lay.addWidget(QLabel("📄 场景描述 JSON (可编辑):"))
        editor = _CodeEdit(_json_str)
        editor.setMinimumHeight(240)
        lay.addWidget(editor)
        # 上传链接 — 2026-11-12 全删云端出口: ECS 接收端点已删除, 这里改为显示本机保存目录 (只读)
        lay.addWidget(QLabel("💾 本机保存目录 (云端接收端点已删除):"))
        url_row = QHBoxLayout()
        url_edit = QLineEdit(_os.path.join(_repo, "reports"))
        url_edit.setReadOnly(True)
        url_row.addWidget(url_edit, 1)
        btn_copy = QPushButton("📋 复制")
        url_row.addWidget(btn_copy)
        lay.addLayout(url_row)
        # 结果状态
        status = QLabel("")
        status.setWordWrap(True)
        status.setStyleSheet("color:#8b949e; font-size:11pt;")
        lay.addWidget(status)
        # 操作按钮 — 2026-11-12 老倪「全删云端出口 / 连按钮一起删」:
        #   原「📤 上传到 ECS」按钮及其 POST scene-api.php 的逻辑整块删除 (云端 ECS 已下线);
        #   现在只剩 · 本地 JSON 预览 + 📋 复制 + 保存到本地文件 + 3D 视图 (本机 8797)。
        btn_row = QHBoxLayout()
        btn_save = QPushButton("💾 存到本地文件")
        btn_save.setStyleSheet("QPushButton{background:#0d3b33; color:#fff; border:1px solid #00d4aa; border-radius:4px; padding:8px 16px; font-weight:700;}")
        btn_3d = QPushButton("🌐 3D 视图 (本机)")
        btn_close = QPushButton("✖ 关闭")
        btn_row.addWidget(btn_save, 2)
        btn_row.addWidget(btn_3d, 1)
        btn_row.addWidget(btn_close, 1)
        lay.addLayout(btn_row)
        # 交互
        def _copy():
            from PyQt5.QtWidgets import QApplication as _QA
            _QA.clipboard().setText(editor.toPlainText())
            status.setText("✅ 场景 JSON 已复制到剪贴板 (云端上传已删除)")
        btn_copy.clicked.connect(_copy)
        def _save_local():
            try:
                _p = _j.loads(editor.toPlainText())
            except Exception as e:
                status.setText(f"❌ JSON 格式错误: {e}")
                return
            import time as _t  # 局部导入 (本方法头部没引 time)
            _out = _os.path.join(_repo, "reports", f"scene_{_k}_payload_{_t.strftime('%Y%m%d_%H%M%S')}.json")
            try:
                _os.makedirs(_os.path.dirname(_out), exist_ok=True)
                _j.dump(_p, open(_out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
                status.setText(f"✅ 已存本地: {_out}")
                status.setStyleSheet("color:#3fb950; font-size:11pt;")
            except Exception as e:
                status.setText(f"❌ 保存失败: {e}")
        btn_save.clicked.connect(_save_local)
        def _open3d():
            dlg.accept()
            self.open_scene_link(sid)
        btn_3d.clicked.connect(_open3d)
        btn_close.clicked.connect(dlg.reject)
        dlg.exec_()

    def _pick_atomic_condition(self, node):
        """🧩 ControlNet 思想: 双击结构条件节点 → 从 atomic_skills_conditions.json 选原子技能条件 → 注入节点
        条件编码 (多模态 one-hot) 作为控制信号, latent += proj(cond)×gate (图像是背景, 条件是主线)"""
        import os as _os, json as _j
        path = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "flows", "atomic_skills_conditions.json")
        if not _os.path.exists(path):
            self._log(f"❌ 条件库不存在: {path} (先运行 flows/gen_atomic_conditions.py)")
            return
        try:
            conds = _j.load(open(path, encoding="utf-8"))
        except Exception as e:
            self._log(f"❌ 条件库解析失败: {e}")
            return
        # 弹选择框: 分类 → 技能 → 条件
        from PyQt5.QtWidgets import QDialog, QVBoxLayout, QComboBox, QPushButton, QLabel
        dlg = QDialog(self)
        dlg.setWindowTitle("🧩 结构条件 · 原子技能库 (ControlNet)")
        dlg.setMinimumWidth(480)
        lay = QVBoxLayout(dlg)
        from collections import OrderedDict
        by_cat = OrderedDict()
        for c in conds:
            by_cat.setdefault(c["category"], []).append(c)
        cat_cb = QComboBox()
        cat_cb.addItems(list(by_cat.keys()))
        skill_cb = QComboBox()
        def fill_skills(_):
            skill_cb.clear()
            for c in by_cat.get(cat_cb.currentText(), []):
                skill_cb.addItem(f"{c['cond_id']} {c['skill_name'][:22]} · {c['action']}", c)
        cat_cb.currentIndexChanged.connect(fill_skills)
        fill_skills(0)
        lay.addWidget(QLabel("① 技能大类:"))
        lay.addWidget(cat_cb)
        lay.addWidget(QLabel("② 原子技能 → 条件编码:"))
        lay.addWidget(skill_cb)
        info = QLabel("")
        info.setWordWrap(True)
        info.setStyleSheet("color:#8b949e; font-size:11pt;")
        lay.addWidget(info)
        def show_info(_):
            c = skill_cb.currentData()
            if c:
                enc = c.get("encoding", {})
                on = [k for k, v in enc.items() if v]
                info.setText(f"Topic: {c['topic']}\n模态: {', '.join(c.get('modalities', []))} · 编码位: {on}\n动作: {c['action']} · gate={c.get('gate', 0.5)}")
        skill_cb.currentIndexChanged.connect(show_info)
        show_info(0)
        btn_ok = QPushButton("✅ 注入此条件")
        btn_ok.setStyleSheet("QPushButton{background:#0d3b33; color:#fff; border-radius:4px; padding:8px; font-weight:bold;}")
        def apply():
            c = skill_cb.currentData()
            if not c:
                return
            p = node.setdefault("params", {})
            p["cond_ref"] = c["cond_id"]
            p["skill"] = c["skill_name"]
            p["topic"] = c["topic"]
            p["action"] = c["action"]
            p["modalities"] = c.get("modalities", [])
            p["encoding"] = c.get("encoding", {})
            p["gate"] = c.get("gate", 0.5)
            p["desc"] = f"🧩 {c['skill_name'][:24]} 条件编码 (ControlNet: latent += proj(cond)×{p['gate']})"
            it = self._items.get(node["id"])
            if it:
                it.update()
            self.canvas._scene.update()
            self._log(f"🧩 结构条件 ← {c['cond_id']} {c['skill_name']} (模态 {c.get('modalities')} · gate {p['gate']})")
            dlg.accept()
            self._sync()
        btn_ok.clicked.connect(apply)
        lay.addWidget(btn_ok)
        dlg.exec_()

    def _toggle_train_gate_ctx(self, name, train_enabled):
        """node_logic 框架动作: 按节点名找到画布开关节点并切换 (兼容右键逻辑执行)"""
        for n in self.nodes:
            if n.get("name") == name:
                self._toggle_train_gate(n)
                return (True, f"训练开关: {'打勾 → 训练' if n.get('params', {}).get('train_enabled', True) else '不打勾 → 跳过'}")
        return (True, f"训练开关: 状态 {train_enabled}")

    def _train_gate_state(self, policy=None):
        """画布上 ☑ 训练开关节点状态: 总开关(无policy) + 模型开关(policy匹配) — 🐛 2026-08-08 老倪 每模型独立"""
        gates = [n for n in self.nodes if n.get("type") == "train_gate"]
        if not gates:
            return True
        # 总开关 (无 policy): 任一关 → 跳过
        master = [n for n in gates if not n.get("params", {}).get("policy")]
        if master and not all(n.get("params", {}).get("train_enabled", True) for n in master):
            return False
        # 模型开关 (policy 匹配): 匹配的开关关 → 跳过该模型
        if policy:
            pol_gates = [n for n in gates if n.get("params", {}).get("policy") == policy]
            if pol_gates and not all(n.get("params", {}).get("train_enabled", True) for n in pol_gates):
                return False
        return True

    def _switch_state(self):
        """画布上 Switch 节点当前路由 → 'orin' | 'metaworld' | None"""
        for n in self.nodes:
            p = n.get("params", {})
            if p.get("switch"):
                return p["switch"] if p["switch"] in ("orin", "metaworld") else "orin"
        return None

    def _toggle_source(self, node):
        """切换训练数据源: 当前数据源节点激活, 其他数据源节点取消"""
        node["params"]["active"] = True
        for n in self.nodes:
            if n["id"] != node["id"] and n.get("params", {}).get("source"):
                n["params"]["active"] = False
                it = self._items.get(n["id"])
                if it:
                    it.update()
        it = self._items.get(node["id"])
        if it:
            it.update()
        self.canvas._scene.update()
        src = node["params"].get("source", "?")
        label = "Orin 真实数据 (relay/latest)" if src == "orin" else "metaworld 占位集"
        self._log(f"🔄 训练数据源切换 → {label} · 双击任意数据源节点可再切换")
        self._sync()

    def _toggle_source_ctx(self, name):
        """node_logic 框架动作: 按节点名找到数据源节点并切换激活
        🐛 2026-08-30 老倪: node_logic.py 原调 _toggle_source_node (方法从未存在,
        异常被 _sim_node 吞掉 → 运行流程时数据源\"假激活\") — 参照 _toggle_train_gate_ctx 模式"""
        for n in self.nodes:
            if n.get("name") == name:
                self._toggle_source(n)
                return (True, f"数据源激活: {n.get('params', {}).get('source', '?')}")
        return (True, f"数据源节点未找到: {name}")

    def open_in_vscode(self, node=None, target="node"):
        """🚀 打开 VSCode 调试工程 (2026-08-30 老倪: 右键 → VSCode 单步调试)
        自动配置: .vscode/settings.json 默认解释器=gui-venv311 (Py3.11 GUI 环境);
        .vscode/launch.json 三个调试配置 (全新调试进程 / attach 现有控制台 / 工具脚本 lerobot-venv)
        🐛 2026-08-30: 打开工程同时 -g 定位当前节点实际源文件 (原只开工程 → 源码空)
        🐛 2026-08-31: 「🚀 全新调试进程」提到第一位 = 默认 F5 — attach 需控制台已启动且
        5678 在监听, 老倪找不到 attach 时直接 F5 全新启动一个调试进程

        🧭 2026-10-15 老倪三产品分工: **只有调试档 (550B) 允许 VSCode 联调** (量产档 C 关掉联调口子)。
        判断调一处唯一依据 tools/zmax_profile.py::vscode_ok()。"""
        try:
            sys.path.insert(0, os.path.join(self._repo_root(), "tools"))
            import zmax_profile as _zp2                                         # noqa: PLC0415
            if not _zp2.vscode_ok():
                print("🚫 VSCode 联调: 本产品档不启用 —— %s" % _zp2.summary())
                try:
                    self._log("🚫 VSCode 联调在本产品档关闭 (设计: 只有调试档 550B 允许联调)")
                except Exception:                                               # noqa: BLE001
                    pass
                return
        except Exception as _e2:                                                # noqa: BLE001
            print("[VSCode] 产品档位读取失败 (按开保障):", _e2)
        import subprocess as _sp, shutil as _sh, json as _j
        root = self._repo_root()
        vsc = os.path.join(root, ".vscode")
        os.makedirs(vsc, exist_ok=True)
        # settings.json: 默认解释器 = gui-venv311 (控制台工程)
        sj = os.path.join(vsc, "settings.json")
        try:
            cur = _j.load(open(sj, encoding="utf-8")) if os.path.exists(sj) else {}
        except Exception:
            cur = {}
        cur["python.defaultInterpreterPath"] = os.path.join(root, "gui-venv311", "bin", "python")
        cur["python.terminal.activateEnvironment"] = True
        try:
            with open(sj, "w", encoding="utf-8") as f:
                _j.dump(cur, f, ensure_ascii=False, indent=2)
        except Exception as ex:
            self._log(f"⚠️ settings.json 写入失败: {ex}")
        # launch.json: 三个调试配置
        lj = os.path.join(vsc, "launch.json")
        cfg = _vscode_launch_cfg(root)      # 🧩 单一模板 (改配置只改 _vscode_launch_cfg, 别再手改 json)
        try:
            with open(lj, "w", encoding="utf-8") as f:
                _j.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception as ex:
            self._log(f"⚠️ launch.json 写入失败: {ex}")
        code = _sh.which("code")
        if not code:
            self._log("⚠️ 未找到 code 命令 (VSCode 未装或 PATH 无) — 配置已写入 .vscode/")
            return
        _ws_file = os.path.join(root, "ZMAX.code-workspace")
        # 🚪 2026-10-17 老倪「右键怎么又打开一个 VSCode? 应该进 zmax 工作空间的 vscode」:
        #   原来 cmd = [code, root] 传**文件夹**。他的 VSCode 开的是**工作区**(ZMAX.code-workspace, 4 根),
        #   而"文件夹根"和"工作区根"在 VSCode 里不是同一个东西 ⇒ 判定为新工程 ⇒ 又开一个窗 (且只有 1 根)。
        #   实测(`code --status` 取证): 工作区窗 = 4 个 Folder(gui/lerobot/docs/zmax)、标题**没有** " - <目录> - "
        #   段; 而 `code <工作区文件> -g <文件>:<行>` 会被 VSCode 直接投送到**已开的同一个工作区窗**
        #   (窗口数不变, 已实测 2→2) ⇒ 一律投工作区文件, 别再投文件夹。
        _target = _ws_file if os.path.isfile(_ws_file) else root
        _tgt_kind = ("Z-MAX 工作区 (ZMAX.code-workspace → 4 根: 框架/控制台/文档/工程)"
                     if _target == _ws_file else "仓库文件夹 (未找到工作区文件)")
        cmd = [code, _target]
        # 🐛 2026-08-30 老倪: 打开当前节点实际源代码并定位 (node_logic 映射/外部源码)
        # 🐛 2026-09-13 老倪: 「INTACT意图解码器 右键打开还是原来的 GUI, 没跳到 src/lerobot/policies」
        #   → 原来只认 node_logic 映射, 未映射的键退回 node_logic.py 自身 → 看起来"没跳"。
        #   改为 **节点自己声明的 params.source 优先** (可选 params.source_symbol 动态定位行号, 避免手写行号漂移),
        #   找不到才退回 node_logic 映射 (老节点行为不变)。
        loc_desc = ""
        _loc = None
        _impl_desc = ""
        _loc_kind = ""
        _locerr = ""
        # 🚪 2026-10-17 老倪「右键打开工程, 要先进入这个对应的 node 代码, 能看到输入输出」:
        #   中间件节点模块 src/lerobot/middleware/nodes/<n_id>.py 才是"一个节点的家"
        #   (端口/工程连线/compute 全在里面), 真实现位置作为第二跳写进日志。
        # 🎯 2026-10-17 老倪「动作调制器 右键 没有进入 node」——
        #   「打开 node」不许依赖 `import lerobot.middleware` 成功与否: 在 GUI 进程里
        #   sys.path 可能已被别的同名包/旧路径占住, import 一失败就被 except 吞掉,
        #   于是静默退回 params.source = 打开的是实现源码, 看着就是"没进 node"。
        #   ⇒ 先按**文件名直查** src/lerobot/middleware/nodes/n_<id>.py (不可能失败),
        #     找不到才走 resolve_open_target / params.source。
        if target == "node" and node is not None:
            try:
                _cand_n = self._mw_module_path(node)
                if not os.path.isfile(_cand_n):
                    # 🎯 2026-10-17 老倪「不对, 没打开 node 中间件」: 没有模块就**现场生成**,
                    #   保证「打开 node」一定落到一个 node 文件 (输入输出/compute 都在里面)。
                    try:
                        if self._mw_write_module(node, _cand_n):
                            _locerr = "已现场生成 node 模块"
                    except Exception as _e_g:                                   # noqa: BLE001
                        _locerr = "生成失败 %s: %s" % (type(_e_g).__name__, _e_g)
                if os.path.isfile(_cand_n):
                    _ln = 1
                    with open(_cand_n, encoding="utf-8", errors="ignore") as _f2:
                        for _i2, _l2 in enumerate(_f2, 1):
                            if _l2.strip().startswith("PORTS_IN"):
                                _ln = _i2
                                break
                    _loc = (_cand_n, _ln)
                    _loc_kind = "middleware-node"
            except Exception as _e_n:                                           # noqa: BLE001
                try:
                    self._log(f"⚠️ 中间件节点直查失败: {type(_e_n).__name__}: {_e_n}")
                except Exception:                                              # noqa: BLE001
                    pass
        try:
            import sys as _sys2
            _src_dir = os.path.join(root, "src")
            if _src_dir not in _sys2.path:
                _sys2.path.insert(0, _src_dir)
            from lerobot.middleware import resolve_open_target as _rot     # noqa: PLC0415
            _t = _rot(node, root=root) if node is not None else {}
            # 🎯 2026-10-17: 直查已经定了 node 文件 (上面), 这里只补第二跳的实现位置;
            #   没命中才按 target 走 resolve 结果 / 老保障。
            if _loc is not None:
                if _t.get("impl_path"):
                    _impl_desc = " · 实现在 %s:%s" % (
                        os.path.relpath(_t["impl_path"], root), _t.get("impl_line") or 1)
            elif target == "impl" and _t.get("impl_path"):
                _loc = (_t["impl_path"], _t.get("impl_line") or 1)
                _loc_kind = "impl"
            elif _t.get("path"):
                _loc = (_t["path"], _t.get("line") or 1)
                _loc_kind = _t.get("kind") or ""
                if _t.get("impl_path"):
                    _impl_desc = " · 实现在 %s:%s" % (
                        os.path.relpath(_t["impl_path"], root), _t.get("impl_line") or 1)
            # 🧭 2026-11-15 老倪「右键打开源代码怎么还是 node」二道保险: 落点一律取 realpath。
            #   老路径现在都是软链(geo_plan_impl.py → state_space/plan_guide.py), 若画布/节点
            #   params.source 还指着老路径, VSCode 标题会显示老文件名, 看着就像"没进 state_space"。
            if _loc and os.path.islink(_loc[0]):
                _loc = (os.path.realpath(_loc[0]), _loc[1])
                _loc_kind = (_loc_kind or "impl") + "·realpath"
        except Exception as _e_r:                                               # noqa: BLE001
            # 不许静默: 以前这里 pass → 定位失败时悄悄落到 params.source, 用户只看到"没进 node"
            _locerr = "%s: %s" % (type(_e_r).__name__, _e_r)
            try:
                self._log(f"⚠️ 中间件定位失败 (退回源码映射): {_locerr}")
            except Exception:                                                   # noqa: BLE001
                pass
        if node is not None and _loc is None:
            _p = dict(node.get("params", {}) or {})
            _src = str(_p.get("source") or "")
            # 🐛 2026-09-14 老倪:「DiT 的右键怎么没有进入源代码」→ 两个真因:
            #   ① 节点只写 file 不写符号 → 打开在**第 1 行**, 看着像"没跳进实现";
            #   ② 不少节点把 source 写成**描述式**("路径 · 符号" / "路径 符号" / "路径 --flag"),
            #      `os.path.isfile(join(root, 整串))` 必然失败 → 白丢一次定位机会。
            #   这里: 拆出路径与符号; 若 params.source 只落到 GUI 自身 (node_logic.py) 而 registry
            #   有真实实现, 让 registry 赢 (右键要进"唯一依据码"不是进壳)。
            _parts = [x.strip() for x in _src.replace("·", " ").split() if x.strip()]
            _head = _parts[0] if _parts else ""
            _sym_descr = (_parts[1] if len(_parts) > 1 and not _parts[1].startswith("--") else "")
            _cand = ("" if (not _head or _head.startswith("--"))
                     else (_head if os.path.isabs(_head) else os.path.join(root, _head)))
            _gui_self = os.path.join(root, "tools", "gui", "node_logic.py")
            if _cand and os.path.isfile(_cand) and os.path.abspath(_cand) != os.path.abspath(_gui_self):
                _line = None
                _sym = str(_p.get("source_symbol") or _sym_descr or "")
                if _sym:
                    try:
                        with open(_cand, encoding="utf-8", errors="ignore") as _f:
                            for _i, _l in enumerate(_f, 1):
                                if _l.lstrip().startswith(_sym):
                                    _line = _i
                                    break
                    except Exception:
                        pass
                _loc = (_cand, _line)
        if _loc is None and node is not None:
            try:
                from node_logic import match_node, get_node_location
                key = match_node(node.get("name", ""))
                path, line, _ = get_node_location(key) if key else (None, None, False)
                if path and os.path.exists(path):
                    _loc = (path, line)
            except Exception:
                pass
        if _loc:
            cmd += ["-g", f"{_loc[0]}:{_loc[1] or 1}"]
            loc_desc = f" · 已定位 {os.path.relpath(_loc[0], root)}:{_loc[1] or 1}"
        # 🛡 2026-10-17 老倪「vscode 阻塞了」根因之一: VSCode 原来是本进程直接 Popen ⇒
        #   落在 zmax-studio.service 的 **cgroup** 里。控制台一旦停/崩, systemd 按 cgroup 把
        #   VSCode 一起收走 —— 实测 06:57:45 两者同秒双双消失 (code 还留下 SIGTRAP core),
        #   用户看到的就是"VSCode 阻塞不动"。
        #   改: 经 `systemd-run --user --scope` 起在**独立 transient scope**
        #   (单元 = user@1000.service/app.slice/zmax-vscode-<ts>.scope, 已实测),
        #   与控制台 cgroup 解耦 ⇒ 以后关/崩控制台都不再带走 VSCode。
        _launch = cmd
        try:
            if _sh.which("systemd-run"):
                _launch = ["systemd-run", "--user", "--scope", "--collect",
                           f"--unit=zmax-vscode-{int(time.time())}"] + cmd
        except Exception:                                                       # noqa: BLE001
            _launch = cmd

        def _spawn(argv):
            try:
                _sp.Popen(argv, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
                return True
            except Exception as _ex:                                            # noqa: BLE001
                print("[VSCode] 启动失败:", _ex)
                return False

        _isolated = _launch is not cmd and _spawn(_launch)
        if not _isolated:
            _spawn(cmd)                     # 保障: 没有 systemd-run 时按老路开 (进同一 cgroup)
        # 🎯 2026-10-17 老倪「右键打开 node 没有进到 node 的代码」——
        #   ① 把每次点击的落点写进 ~/.cache/zmax/rightclick.log (右键到底进了哪个文件, 事后可查);
        #   ② 起窗后 1.5s 用 xdotool 把窗口提到前台 (VSCode 窗口原来可能开在别的窗后面 ⇒ 看着像"没反应")。
        try:
            _trace_dir = os.path.expanduser("~/.cache/zmax")
            os.makedirs(_trace_dir, exist_ok=True)
            with open(os.path.join(_trace_dir, "rightclick.log"), "a", encoding="utf-8") as _tf:
                _tf.write("%s target=%s kind=%s loc=%s spawn=%s%s\n" % (
                    time.strftime("%Y-%m-%d %H:%M:%S"), target, _loc_kind or "-",
                    ("%s:%s" % (_loc[0], _loc[1])) if _loc else "-",
                    "isolated" if _isolated else "plain",
                    (" err=" + _locerr) if _locerr else ""))
        except Exception:                                                       # noqa: BLE001
            pass
        if _loc and os.path.basename(_loc[0]).endswith(".py"):
            def _focus(_base=os.path.basename(_loc[0])):
                try:
                    import subprocess as _sp3
                    time.sleep(1.5)
                    for _w in _sp3.run(["xdotool", "search", "--name", _base],
                                       capture_output=True, text=True).stdout.split():
                        _sp3.run(["xdotool", "windowactivate", "--sync", _w], timeout=5)
                        break
                except Exception:                                               # noqa: BLE001
                    pass
            try:
                import threading as _th3
                _th3.Thread(target=_focus, daemon=True).start()
            except Exception:                                                   # noqa: BLE001
                pass
        _where = "进入 " + _tgt_kind
        _mwk = {"middleware-node": "🧩 中间件节点 → ", "impl": "🧩 模块实现 → "}.get(_loc_kind, "")
        self._log(f"🚀 VSCode: {_mwk}{_where}{loc_desc}{_impl_desc} · 解释器 gui-venv311 已配置 "
                  f"(F5 调试, 断点单步; 调试器选「Z-MAX 控制台」或「工具脚本」)"
                  + (" · 已独立进程组 (关控制台不再带走它)" if _isolated else ""))

    def show_dataset_info(self, node):
        """📊 查看数据集 (2026-08-30 老倪): 右键数据源节点 → 数据集信息对话框
        直接链接真实数据源头: 路径映射 → _probe_dataset 探测属性 → 非模态展示"""
        p = node.get("params", {})
        src = p.get("source", "metaworld")
        root = self._repo_root()
        # 路径映射 (与 _ensure_training_data 一致)
        if src == "orin":
            dp = os.path.join(root, "data", "closed_loop")
            label = "Orin 真实产线数据"
        elif src == "ss_sim" or "状态空间" in node.get("name", ""):
            dp = os.path.join(root, "data", "datasets", "ss_insert_lerobot")
            label = "状态空间仿真数据"
        else:
            dp = os.path.join(root, "data", "metaworld_peg_long")
            if not os.path.isdir(dp):
                dp = os.path.join(root, "data", "datasets", "metaworld_peg")
            label = "metaworld 占位集"
        if os.path.isdir(dp):
            info = self._probe_dataset(dp)
            try:
                info["修改时间"] = time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(dp)))
            except Exception:
                pass
        else:
            info = {"探测错误": "目录不存在", "大小": 0}
        dlg = _DatasetInfoDialog(node.get("name", "数据集"), dp, info, label, self)
        self._show_nonmodal(dlg)
        self._popup_on_main_screen(dlg)

    def _probe_dataset(self, dp):
        """探测数据集属性 (2026-08-07 老倪: 双击数据源看实际路径+属性)"""
        import glob as _g
        info = {}
        try:
            ij = os.path.join(dp, "info.json")
            # 🐛 2026-08-30: LeRobot 标准布局 info.json 在 meta/ 子目录 (data/datasets/metaworld_peg/meta/info.json)
            if not os.path.exists(ij):
                ij = os.path.join(dp, "meta", "info.json")
            if os.path.exists(ij):
                with open(ij, encoding="utf-8") as f:
                    d = json.load(f)
                info["总帧数"] = d.get("total_frames", "—")
                info["episodes"] = d.get("total_episodes", "—")
                ft = d.get("features", {})
                if isinstance(ft, dict):
                    for k, v in ft.items():
                        info[f"特征 {k}"] = (v.get("dtype", "—") if isinstance(v, dict) else str(v))
                info["fps"] = d.get("fps", "—")
            ep = os.path.join(dp, "episodes")
            if os.path.isdir(ep):
                n = len(_g.glob(os.path.join(ep, "*")))
                if "episodes" not in info or info["episodes"] == "—":
                    info["episodes"] = n
            nf = len(_g.glob(os.path.join(dp, "**", "*.mp4"), recursive=True))
            nf2 = len(_g.glob(os.path.join(dp, "**", "*.npz"), recursive=True))
            info["视频文件"] = nf
            info["npz 文件"] = nf2
            sz = sum(os.path.getsize(os.path.join(r, f))
                     for r, _, fs in os.walk(dp) for f in fs) / 1e6
            info["大小"] = f"{sz:.0f} MB"
        except Exception as ex:
            info["探测错误"] = str(ex)
        return info

    def _show_source_info(self, node):
        """📦 数据源双击 → 非模态属性框: 实际数据路径 + 属性详情 + 切换激活 (2026-08-07 老倪)"""
        src = node["params"].get("source", "metaworld")
        root = self._repo_root()
        cands = {
            "metaworld": ["data/datasets/metaworld_peg"],
            # 2026-08-07 老倪: orin/closed_loop 数据已删 — orin 候选移除
        }.get(src, ["data/datasets/metaworld_peg"])
        dlg = QDialog(self.window() or self)
        dlg.setWindowTitle(f"📦 数据源: {node['name']}")
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowStaysOnTopHint)
        dlg.setStyleSheet("QDialog{background:#f6f8fa;} QLabel{font-size:11pt;}")
        lay = QVBoxLayout(dlg)
        act = "✓ 激活" if node["params"].get("active") else "○ 未激活"
        lay.addWidget(QLabel(f"来源: {src} · {act} · {node['params'].get('desc', '')}"))
        found = False
        for p in cands:
            dp = os.path.join(root, p)
            if not os.path.isdir(dp):
                continue
            found = True
            info = self._probe_dataset(dp)
            box = QFrame()
            box.setStyleSheet("QFrame{background:#ffffff;border:1px solid #d0d7de;border-radius:6px;}")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 8, 10, 8)
            tl = QLabel(f"📂 实际路径: {p}  ({dp})")
            tl.setStyleSheet("font-weight:bold;color:#1f6feb;")
            bl.addWidget(tl)
            for k, v in info.items():
                bl.addWidget(QLabel(f"    {k}: {v}"))
            lay.addWidget(box)
        if not found:
            lay.addWidget(QLabel(f"⚠️ 未找到数据目录: {cands}"))
        # 切换激活按钮 (保留原双击切换能力)
        if not node["params"].get("active"):
            btn = QPushButton(f"🔀 切换为激活数据源")
            btn.setStyleSheet("background:#1f6feb;color:#fff;padding:6px 12px;border-radius:4px;")
            btn.clicked.connect(lambda: (self._toggle_source(node), dlg.close()))
            lay.addWidget(btn)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(dlg.close)
        lay.addWidget(close_btn)
        dlg.setMinimumWidth(520)
        self._show_nonmodal(dlg)

    def _active_source(self):
        """画布上激活的数据源节点 → 'orin' | 'metaworld' | None"""
        for n in self.nodes:
            p = n.get("params", {})
            if p.get("source") and p.get("active"):
                return p["source"]
        return None

    def _run_node_stage(self, node, fn, label):
        """双击环节节点 → 后台执行, 节点状态 running→success/error (复用 _start_worker 防重入)"""
        # 🆕 节点逻辑优先: node_logic.py ✏️ 可修改区 (用户改的参数/逻辑真生效)
        logic_res = node_logic.execute_node_logic(self, node, label)
        if logic_res is not None:
            fn = (lambda _r=logic_res: _r)
        cur = getattr(self, "_worker", None)
        if cur is not None:
            # 🐛 2026-08-06: worker 终止竞态 → wait(300) 等正常收尾放行
            if cur.isRunning() and not cur.wait(300):
                # 🔎 2026-08-06 老倪: 防重入提示显示详细信息
                self._log(self._busy_hint())
                return
        node["status"] = "running"
        it = self._items.get(node["id"])
        if it:
            it.update()
        self.canvas._scene.update()
        self._log(f"⏳ 运行 [{node['name']}] ({label}) — 后台执行, UI 可继续操作…")

        def _done(ok, summary):
            node["status"] = "success" if ok else "error"
            it2 = self._items.get(node["id"])
            if it2:
                it2.update()
            self.canvas._scene.update()
            if ok:
                self._log(f"✅ [{node['name']}] {summary}")
            else:
                self._log(f"❌ [{node['name']}] {summary}")
            # 2026-08-05 修复: finished_ok emit 时线程未完全结束 → 下一个环节被
            # _worker.isRunning() 误拦 (ACT完成后SmolVLA启动被拦截); wait(100) 等线程
            # 真正结束再置 None — 线程已死 GC 安全 (崩溃修复#10 保留引用不冲突)
            cur = getattr(self, "_worker", None)
            if cur is not None:
                try:
                    cur.wait(100)
                except Exception:
                    pass
                self._worker = None
            # 🗑 2026-10-09: CICDPanel 已删 → 原自动刷新钩子去掉
            self._flow_next()  # 全流程流转

        worker = CICDWorker(fn)
        worker.log.connect(self._log)
        worker.finished_ok.connect(_done)
        worker.finished.connect(lambda: None)
        self._worker = worker
        if not hasattr(self, "_workers"):
            self._workers = []
        self._workers.append(worker)  # 🐛 2026-08-19: QThread 永不 GC
        worker.start()


# ── 独立运行入口 (调试) ──
def main():
    from PyQt5.QtWidgets import QApplication
    app = QApplication(sys.argv)
    w = SimulinkModule()
    w.resize(1200, 760)
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()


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

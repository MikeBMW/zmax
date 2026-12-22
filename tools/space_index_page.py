#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space 清单页 — 汇总 8888 下所有三视图页面的链接 (端口 8888)

建站需求 (2026-12-06): 把 space 路径下的三视图汇总成一个清单页。

本文件是清单的唯一真源: 新增一个 space_*_page.py 时, 在这里 ITEMS 里加一行即可
(名称 / 路径 / 关键尺寸 / 几何结构 / 建立时间), 页面和 /space/list.json 同时生效。
"""

BASE = "http://127.0.0.1:8888"


def _cut(t, n=120):
    """长说明只显示首段, 全文放 title 悬浮 (否则 nowrap 会把整张表撑出屏)。"""
    t = (t or "").strip()
    return t if len(t) <= n else t[:n].rstrip(" ·,，、") + " …"

# (key, 名称, 关键尺寸, 几何结构(形状/构成 + 数据来源), 建立时间)
ITEMS = [
    ("tensor/MODELS", "★ SmolVLA vs INTACT · 模块拆解对比", "625.20M vs 20.98M · 每模型归一 1600 块 · 同外框",
     "仿 /space/tensor/RGB 小立方体: 每个模块一簇方块, 体积 ∝ 参数占比 (encoder/predictor/action/proj 等); 双模型同尺寸外框并排, 可切全局同尺度; 数据真源 zmax_data/ss_live/model_compare.json (权重 numel 实算, tools/model_compare_snapshot.py)",
     "2026-12-21 13:30"),
    ("state-space", "★ 状态空间整体工程服务 · 97 节点 / 251 连线 + 每节点 Hook",
     "97 节点 (含 10 行背景) · 251 连线 · 10690×7358 画布 · 默认全部挂起 · 可随时挂钩 /space 服务",
     "把状态空间工程作为整体服务: 页面 /space/state-space 可缩放/拖动/搜索节点, 每个节点带 hook 字段 (state=suspended|hooked, service=/space/...), "
     "默认 suspended 不接入主体逻辑; GET status/nodes.json/hooks.json/services.json, POST hook/unhook/suspend_all/layout; "
     "hook 状态持久化 zmax_data/state_space_hooks.json, 不改核心画布 JSON/连线 · 源 tools/space_state_space_service.py + flows/state_space_obs.json",
     "2026-12-16 22:40"),
    ("nav", "★ VEH.5.422 物理世界导航服务 · /space/nav (场景红/蓝车移动 + tray 上下车)",
     "GET /space/nav 状态 · POST {action:status|move|swap|load_blue|unload_red} · 红车/蓝车 fwd/st/aft 绕行避让 · 蓝车上车 2→4 盘 · 红车下车 6→5 层",
     "VEH.5.422 物理世界导航: hook 服务 /space/tray/scene/nav, 经 space_scene_cmd → /space/tray/scene 页面 80ms 轮询真实执行 Three.js 车体/料盘动画; "
     "move 支持 cart=red|blue + target=station|fwd|aft|park, 直线会撞另一台车时自动走右侧绕行车道 (x+760, 4070mm); swap 站台车与停车车对开不交叉; "
     "load_blue=蓝车 tray 上车, unload_red=红车 tray 下车; 场景页 ④⑤⑥ 按钮也改走本服务; 多标签页按 client 绑定最近心跳页, 旧页抢不到指令 · 源 tools/space_nav_service.py + space_scene_cmd.py + space_tray_scene_page.py",
     "2026-12-18 07:45"),
    ("model", "★ 模型总览 · 全系统 8 个模型台账 (INTACT 已服务化)",
     "625M 论文权重 · ckpt recovery_delta_full_cube_s3072 · 内部 unix socket · 不占端口 · 对外只有 8888",
     "把 external/INTACT-JEPA 包成常驻服务: 依赖(hydra/stable_worldmodel/paper_runtime)、显存、崩溃全隔离在那个进程; "
     "/space/model/api/{status,warmup,selftest,infer,reset} 经 unix socket 转给模型进程, space_server 不 import torch。"
     "页面 4 个按钮点了必出结果 (原文 JSON), 权重路径/时间/大小/显存/调用计数/最近错误全可查 · "
     "源 tools/space_model_page.py + tools/intact_model_service.py",
     "2026-12-13 10:20"),
    ("model/smolvla", "★ SmolVLA + LeWM 模型服务 (L3 · SmolVLM2-500M + SmolVLA expert + DiT action)",
     "625.2M 参数 · VLM SmolVLM2-500M · 动作 4 维 / chunk 7 · 39D 状态 · 64×64 图像 · 已加载 cuda (27.4s)",
     "页面 /space/model/smolvla · API /space/model/api/smolvla/{status, warmup, sample, stage/encode, stage/lew, stage/policy, pipeline, infer, reset}; "
     "真机量纲反归一化 (unnorm_out=false); scene head smolvla_scene_head_vit_left; "
     "源 tools/space_smolvla_page.py + space_smolvla_bridge.py",
     "2026-12-22 14:55"),
    ("model/intact", "★ INTACT 模型服务 (L4 · 论文策略 JEPA + recovery_delta)",
     "权重 weights_epoch_5.pt 80.9 MB · action_dim=25 · 内部 unix socket · 不占端口 · 当前未加载",
     "页面 /space/model/intact · API /space/model/api/intact/{status,warmup,selftest,infer,reset}; "
     "真源 /home/ubuntu/zmax/zmax_data/stable-wm-cache/checkpoints/recovery_delta_full_cube_s3072/weights_epoch_5.pt "
     "(含 config.json/config.yaml/multitask_metadata_epoch_5.json); 源 tools/space_model_page.py + tools/intact_model_service.py",
     "2026-12-17 07:50"),
    ("manifold", "★ 11D 流形引擎 · HTTP 微服务 (constraints / plan / correct / status)",
     "安全管道 203.8mm / 66 点 / 最小间隙 20.0mm / 解算 15~70ms · 修正 5.7mm 偏差 7 拍收敛到 0.1mm",
     "低频规划+高频微调: plan 把 6 航点(approach/pick/lift/over/place/retreat)沿 4mm 采样对 432 个模块盒做斥力松弛, "
     "每点带真实 radius; correct 用 e=target-current + 力柔顺 0.05mm/N, 只回 3 个数, rate_cap 2mm/拍, 力栅栏 ±18N; "
     "状态给 V 能量/是否注入/每管道调用数 · 源 tools/space_manifold_service.py (系统 python3 + numpy, 不占端口)", "2026-12-13 22:40"),
    ("skill", "★ Skill 技能服务 · 精准放置 precision (SE(3)+yaw · 与 11D 安全通道解耦)",
     "1 技能 · 落槽公差 xy±0.8 / z±0.4mm / yaw±0.5° · σ xy0.4/z0.3/yaw0.5° · 每拍 0.3mm · 无软斥力",
     "独立服务页 /space/skill + GET/POST /space/skill/precision (SE(3)+yaw 单拍修正/收敛仿真) + /space/skill.json + /health; "
     "精度层语义归 skill 层, task_plan 每步仅引用该技能策略; 旧 /space/plan/precision 保留为兼容别名; "
     "真源 tools/space_skill_service.py + tools/space_place_precision.py",
     "2026-12-16 22:30"),
 ("plan", "★ task_plan 摆盘轨迹规划服务 (task_plan / task_ik · YOLO 下游)",
 "每件 6 航点 · UP_MM=50 · TOOL_LEN=86.6 · 蛇形 30 槽 · 双臂并行 · 实测 48 件 45.3m 112s",
 "独立服务页 /space/plan: GET/POST /space/plan/task_plan + /space/plan/task_ik + /health; 复用 space_tray_scene_task.task_plan2/task_ik; "
 "输入 occ/n/src, 输出每件 approach/pick/lift/over/place/retreat 轨迹 + 6 轴关节关键帧 (按 occ|n|src 哈希缓存). "
 "场景页 ① 视觉引导: 真实 YOLO 检测 → /space/plan/task_plan → /space/plan/task_ik → ② 上料执行; 落槽精准层 SE(3)+yaw (xy±0.8/z±0.4mm/yaw±0.5°, 0.3mm 每拍, 禁软斥力) 与 11D 安全通道解耦 · 源 tools/space_plan_service.py + tools/space_place_precision.py",
 "2026-12-16 21:00"),
 ("plan/ik", "★ task_ik 关节关键帧求解服务 (task_plan 下游 · 6 轴 IK)",
 "每件 6 航点 → 144 关键帧/侧 (24 件) · errMax 实测 0.4mm · 按 occ|n|src 哈希缓存 · 冷解约 6s",
 "属于 /space/plan 服务的独立接口页 /space/plan/ik: GET/POST /space/plan/task_ik + /space/plan/ik.json; "
 "输入 occ/n/src, 先算 task_plan2 再调 space_tray_scene_ik.build() 解 6 轴关节角 q (含 err/tilt/clear); "
 "场景页 ① 视觉引导 → task_plan → task_ik → ② 上料播放 · 源 tools/space_plan_service.py + space_tray_scene_task.task_ik",
 "2026-12-16 21:20"),
 ("model/yolo", "YOLO 场景 3D 检测服务 (统一 YOLO3D · 2D peg 已退役)",
 "YOLO11n-Pose 2.65M 参数 · 4 顶面角点+已知水平面约束 · 768 输入 · val 3D 中心均值 2.29mm · 真页 48/48 检出",
 "唯一 YOLO = 场景 YOLO3D · 8888 进程内单例 (inproc_model_host 线程) · /space/model/yolo 与 /space/tray/scene/yolo_vision 共用同一权重 · 2D peg 已退役 · 源 tools/space_yolo_page.py",
 "2026-12-16 21:00"),
 ("tray/hmi", "★ Z100FD 摆盘工位 HMI · 按 Visio 规格的可点界面",
     "登录 → 总览(七画面: ①场景3D / ②前视 / ③俯视 / ④左腕 / ⑤右腕 / ⑥环前 / ⑦环后, 点谁放大谁; ②为圆柱顶唯一前视相机 (原顶视改名, 删原⑥后视窗口); ⑥⑦为顶视柱 φ200 安装环前后相机视角) · 控制面板(吸盘1-4·夹爪1-4·变距1-2·双臂各6轴) · 作业流程(上料/下料各5步 + UPH 节拍实时) · 配置选择(三配置 880·660·450 + 11 机种表)",
     "按 Downloads/Z100FD操作交互界面.vsdx 5 页规格做成可点 HTML: 真件=机械臂 12 轴点动(直接改 3D FK 关节角)+播放/倍速+工序跟随+事件报警; 预留=吸盘/夹爪/变距(本工位无执行机构, 标徽标不假装动作); 门禁为演示(不鉴权)。内嵌 /space/tray/scene?hmi=1, 数据同一份 plan.json · 源 tools/space_tray_hmi_page.py",
     "2026-12-11 11:40"),
    ("tray/scene", "★ 工位场景 · 桌+料盘+双箱体对向+双单臂+三台顶视相机 (相机均装在立柱边缘)",
     "桌 600×1600×30 台高 750 · 车 600×800×750 ×2(对向) · tray 545×380×10 ×6 层 · 方盘 315×230×40 ×36 · 三层架子车 ×2 · 光模块 432 个 · 双臂全流程 852 步 · 七步可反复(视觉引导/摆盘/换盘/补盘/上车/清空/下车)",
     "three.js 场景: 桌子(/space/table SPEC) + 箱体小车 ×2 (space/cart SPEC, 本侧 @[0,250] + 桌子对面 @[1300,250] 绕 Z 180° 对向, 各装顶视相机 space/topcam SPEC) + 三层小架子车 ×4 (/space/rack, 灰桌后 ×2 各带 16 盘绿色拉环方盘: x=-660 y=-825/+1325; 红色拉环 ×2 各带 16 盘红色拉环方盘: 已移到灰桌后面与绿车对齐 x=-660 y=-1325/+1825 (绿车外侧 50 缝, 以后从后面灰桌上料); 黄桌两端不再有架子车) + tray 盘 2 塔 ×6 层 (30 槽/只, 层距 10mm) + 方盘 ×72 (/space/pan 315×230×40, 黄桌桌面 4 + 灰桌桌面 4 [2绿+2红] + 四台架子车各 16) + 光模块 834 个 (8797 MOD30: 黄桌桌面4盘不满盘, 件数分别 3/4/5/6 共18个, 红绿随机混排 [红9/绿9]; 其余架子车/灰桌满盘12个: 红色 417 = 2台红架车384 + 灰桌2红盘24 + 黄桌9; 绿色 417 = 2台绿架车384 + 灰桌2绿盘24 + 黄桌9; 红拉环高 3mm 顶面与上表面平齐 /space/modred) + 两个单臂(urdf FK) + 双臂对称全流程 852 步: 各自上料 180 个 → 6 只 tray 满 → 反向倒盘 180 个回空方盘 (空盘从同一台架子车中层取, 满盘放回) · 服务端预算 IK (R 1.0mm / L 2.8mm, 5046 点) · 全程模块都挂在盘/料盘上, 无漂浮 · 黑色小车四周与两桌之间装 4 块填充平板 (前后: 车↔黄桌 50 / 车↔灰桌 60 缝; 左右: 两桌之间 +Y/−Y 缺口 710×400; 厚12 顶面齐平 → 连成 1910×1600 大台面; 每板 3 跨缝压板 60×36×5 + 2×M6, 3 个车侧 L托架 + 2×M8; 共 M6 24 + M8 24) · 三台顶视相机 (黑车/蓝车/红车) 的相机均按 /space/topcam 装在立柱 +X 边缘 (中心 x=+57.5, 外沿平齐柱边 70, 中座 18×36, 镜头 x≈74.9 越出柱边; 车转 180° 的镜头朝 −X) · 黑色机器人顶视相机立柱上方装 φ200 环形相机圈 (OD200/ID168/厚14, z433..447; 环前+后各 1 相机 90×25×25 俯35° 向前/向后看; 两侧钢条 22×4×L118 经立柱两侧抱箍 2×M5/侧 固定) · 🎮 关节 J1–J6 点动面板 (左右臂各 6 关节独立 ± 步进 1/5/10/30°, 按住连转, 实时显示关节角与 TCP; 💾 保存默认 把当前姿态落盘 zmax_data/space_tray_scene_home.json, 刷新/↺回待机都用它; 场景内 URDF FK 驱动非真机) · 🔄 翻转电机×2 (放在中间夹着的桌子: 黑色小车 ±Y 两侧 709×399 填充平板, 不是前后黄/灰桌; flipN +Y fork@(0,860,200) 叉朝 −Y / flipS −Y fork@(0,-360,200) 叉朝 +Y (叉子都朝向机器人; flipN yaw180, flipS yaw0); 底板 160×120×12 + 4×M8 固定平板; 140×86 低底块卧式平躺, 叉轴高 200 无高立柱; 长叉夹爪 100×34×22 双指; 光模块横夹两指间 gap24; 默认 θ=90° 平躺, 叉尖离板边 33.5mm; 工具栏 🔄 翻转电机 θ 0..180°)) + ⑦ 上料翻面按钮 (后灰桌绿色拉环方盘 → 各自翻转电机 θ 0→180° 绿环翻到上表面 → 前黄桌 tray 空槽; 右臂只走 -Y 半区 G_tab0/flipS/R_tray1, 左臂只走 +Y 半区 G_tab1/flipN/L_tray1; 叉轴水平 z=200, 夹持中心半径 136mm 半圆扫掠 θ0 z64→θ180 z336 不碰台面/电机, 现场真件替换夹爪示意件) · 数据 /space/tray/scene/scene.json + plan.json + ik.json",
     "2026-12-11 08:15"),
    ("camring", "环形前后相机 camring (φ200 安装环 + 前/后各 1 相机 · 立柱两侧钢条)", "环 OD200/ID168/厚14 @z440 · 相机 90×25×25 俯35° 前+X/后−X @x±86 z453 · 立柱φ140×328 + 法兰φ189×12 · 抱箍φ146 · 钢条 22×4×L118 ×2",
     "同 /space/tray/scene cam_ring (黑色机器人顶视相机立柱上方): φ200 环形圈装在立柱顶视相机上方 (z433..447), 环前(+X)/后(−X) 各 1 只相机 90×25×25 俯 35° 分别向前/向后看; 两侧细长钢条 22×4×L118 从立柱 φ140 两侧抱箍 φ146 (z306..326, 2×M5/侧) 斜上到环底, 环顶 2×M5/侧压紧 · 两滑块: 俯角 0..60°、环径 160..260 (内径/相机/钢条联动) · 主/侧/俯/轴测 四联 + 光轴箭头/镜头正投影 + 复制整图 · 页面 /space/camring",
     "2026-12-17 19:05"),
    ("tensor/YOLO/STRUCTURE", "YOLO 主干结构 · 1数字1方块", "27 个卷积层 · 1,267,632 个权重",
     "每层 nn.Conv2d.weight 直接摊开: 1 个数字 = 1 个 1mm 方块 (x=输入通道 y=输出通道 z=核位置) · 真源 zmax_data/ss_live/yolo_backbone_voxel.json",
     "2026-12-10 10:50"),
    ("tensor/YOLO/BACKBONE", "YOLO 主干网中间层", "10 层 · 320²→20² · 通道 16→256",
     "每层 forward hook 真实特征图 · 通道均值/峰值场 降采样 ≤64×64 · 真源 zmax_data/ss_live/yolo_backbone.json",
     "2026-12-10 10:45"),
    ("tensor/YOLO", "YOLO 输入张量",      "640 × 640 × 3 · 张量 (1,3,640,640)",
     "LetterBox(auto,stride32) → RGB → /255 → CHW · 真源 zmax_data/ss_live/yolo_input.json (yolo_input_snapshot.py 实跑落盘)",
     "2026-12-10 10:35"),
    ("tensor/RGB", "INTACT 输入体素 · 224×224×9", "224 × 224 × 9 · 3 帧 × RGB · 1 体素 = 1mm",
     "3 帧 RGB 平面逐体素铺开, 层按 1mm 紧贴堆叠 (形状取 contracts.py [T,C,H,W] + history_size=3) · 页面内按形状合成, 只示结构",
     "2026-12-09 12:40"),
    ("tensor/action", "action chunk · 5×10", "5 步 × 10 维 · 50 个值 (z = 数值, 厚向 ×8)",
     "策略一次真实前向输出 chunk [5,10] 去 batch (recovery_delta_full_pusht_s3072, 合成观测) · 正红负蓝零灰 · 1 值 1 方块",
     "2026-12-09 13:06"),
    ("tensor/patch", "ViT patch_embeddings · [192,16,16]", "16 × 16 patch · 192 通道 · 256 token",
     "ViTModel patch_embeddings 输出(切块+Conv 投影, 加 CLS/位置编码之前) · 真实前向 weights_epoch_5.pt (ViT-Tiny/14) 跑 pusht 帧 · 真源 zmax_data/ss_live/tensor_patch.json",
     "2026-12-09 13:33"),
    ("tensor/tokens", "ViT last_hidden_state · [257,192]", "257 token (1 CLS + 256) × 192 维",
     "12 层编码 + 末层 LayerNorm 后的 token 序列 · 权重/输入与前页同源 · 真源 zmax_data/ss_live/tensor_tokens.json",
     "2026-12-09 13:41"),
    ("tensor/layer", "ViT 第 5 层注意力 · [3,257,257]", "3 头 × 257 × 257 注意力",
     "逐层相对改写 0.96 最大的第 5 层 · Q/K/V + 注意力矩阵 · ViT-Tiny hidden192/12 层/3 头 · 真源 zmax_data/ss_live/tensor_layer.json",
     "2026-12-09 13:56"),
    ("tensor/projector", "projector 漏斗 · 192→2048→192", "192 → 2048 → 192 · 792,768 参数",
     "Linear192→2048 · BN · GELU · Linear2048→192 五段激活 · 同 ckpt projector.* 真实前向 · 真源 zmax_data/ss_live/tensor_projector.json",
     "2026-12-09 14:08"),
    ("tray",     "左盘 tray",            "545 × 380 × 10 · 30 模块 (3 排 × 10)",
     "盒体 545×380×10 · 3 排 × 10 槽 · 槽 36×42 · 节距 49/124 (取 8797 场景 MOD30)",
     "2026-12-06 17:40"),
    ("pan",      "4# 方盘 pan",          "315 × 230 × 40 · 12 竖放 + 4 横放",
     "盒体 315×230×40 · 内腔 305×220 · 底 4 · 竖放 12 + 横放 4 (8797 CARRY.JOBS.box.pan)",
     "2026-12-06 18:18"),
    ("gripper",  "电动夹爪",             "36 × 40 × 80 · 总高 110 · 开口 20",
     "本体 36×40×80 · 两平行指 · 总高 110 · 开口 20 (需求给的尺寸区间内取值)",
     "2026-12-06 17:51"),
    ("eeprom",   "EEPROM 设备",          "100 × 100 × 50 · OSFP 槽 23.0×13.6",
     "盒体 100×100×50 · 前端 OSFP 槽 23.0×13.6 (外形取自需求, 槽口按 OSFP 标准)",
     "2026-12-06 17:59"),
    ("table",    "实验桌",               "1600 × 600 × 30 · 台高 750",
     "台面 1600×600×30 · 台高 750 (8797 cell.structure.table / floor, 地面 z=-750)",
     "2026-12-06 18:12"),
    ("operator", "女操作工",             "身高 1600 · 腿占 43%",
     "身高 1600 · 头 1/8 身高 · 腿根 0.475H · 肩 0.83H (人体比例, 主/侧/背三视)",
     "2026-12-06 18:34"),
    ("rack",     "三层架子车",           "600 × 450 × 750 · 层板 120/435/750",
     "600×450×750 · 三层板 z=120/435/750 · 立柱 40×40 + 脚轮 (外形取自需求)",
     "2026-12-06 18:39"),
    ("switch",   "800G 交换机",          "438 × 850 × 177.8 (4U) · 72×OSFP",
     "机箱 438×850×177.8 (4U) · 72 个 OSFP 口 · 单口 23×13.6 (NVIDIA Q3400-RA 规格)",
     "2026-12-06 19:39"),
    ("bi",       "BI 老化机架",          "700 × 560 × 1600 · 21 层 × 2 排 × 4",
     "机架 700×560×1600 · 21 层 × 2 排 × 4 模块 = 168 · 层距 66 · 首层 160",
     "2026-12-06 20:23"),
    ("bipcb",    "BI 测试 PCB 载板",     "300 × 200 × 1.6 · 42 块 × 4 = 168",
     "载板 300×200×1.6 · 每板 4 个 Cage · 42 板 × 4 = 168 (与 bi 同一套层距/列距)",
     "2026-12-06 20:39"),
    ("chamber",  "老化箱",               "内腔 1000×860×1900 · 外形 1200×1060×2100",
     "内腔 1000×860×1900 · 保温 100 · 外形 1200×1060×2100 (按 BI 机架三向加余量外扩)",
     "2026-12-06 20:28"),
    ("arm",      "单臂机器人(当前姿态)", "XMS5-R800 · TCP 实时",
     "XMS5-R800 · 7 条 link 点云 + 9 关节链 · 姿态与 TCP 实时取 (8797 /api/urdf + /api/tcp)",
     "2026-12-06 21:22"),
    ("cart",     "箱体小车(移动底盘)",   "600 × 800 × 750 · 轮 φ150×4",
     "底盘 600×800 · 本体高 680 · 总高 750 · 轮 φ150×4 (8797 tcp-ar.html CHS 常量)",
     "2026-12-06 21:25"),
    ("topcam",   "顶视相机(具身智能第三视角)", "立柱 φ140 × h328 (=1轴高) · 相机 90×25×25 装在柱边 x=+57.5 · 俯角 35° · FOV 87°×58°",
     "立柱 φ140 立两臂原心中线 y=+250 · 法兰 φ189×12 · 中座 18×36 · D435 模板机身 90(Y)×25(Z)×25(X) 装在立柱 +X 边缘 (中心 x=+57.5 外沿平齐柱边 70, 镜头面 x≈74.9 越出柱边 → 陡角视线不被柱顶遮挡) 俯角 35° 朝 +X · FOV 87°×58° 打到台面覆盖 x≈239..3282 (8797 tcp-ar.html TCAM + axis1H, 结构件为本项目设计口径) · ②前后双视同页 (page ?mode=dual)",
     "2026-12-17 20:10"),

    ("topcamdual", "前后双视相机 (前视+后视 · 前后对称 · 装在立柱两侧边缘)", "立柱 φ140×h328 · 机身 90×25×25 ×2 中心 ±57.5 (外沿平齐柱边 ±70) · 各俯 35° · 中座 18×36 ×2 · 背净距 90",
     "① 单前视同页的 ② 模式: 前视朝 +X、后视朝 −X (绕 Z 转 180°), 关于 x=0 镜像 ⇒ 前后对称, 俯角同为 35°, 镜头面 x≈±74.9 越出柱边, 各骑在立柱两侧边缘 (中心 ±57.5, 背净距 90mm) 不遮挡下视视野 · FOV 87°×58°: 台面覆盖 前视 x≈239..3282 / 后视 x≈−3282..−239 mm · 主/左/俯/轴测 四联 (左视后视用虚线示意) · 亦可用 /space/topcam?mode=dual",
     "2026-12-17 20:10"),

    ("flipmotor", "长叉夹爪 (翻转电机驱动的双长指夹爪)", "长指 100×34×22 ×2 (2026-12-17 按老倪要求 420→100mm) · 开档 90 · 同步带 12(齿形) · 横梁厚 34 · 轴毂 φ84×26@PCD70",
     "由翻转电机输出端 (夹持板 40×68×8 + 轴毂 φ84×26 6×M6@PCD70) 驱动的长叉形夹爪: 横梁厚 34 两端越出 12 → 双长指 100×34×22 (每指=内银条 11 + 同步带 12 齿形 + 外银条 11, 外条 4×M4 螺钉; 指长 420→100mm) · 两滑块: 开档 40..150、翻转 θ 0..180° (绕 X) · 主/侧/俯/轴测 四联 · 现场照片 /home/ubuntu/Documents/翻转电机.jpg 无标注 → 尺寸按照片比例估算(示意) · 可点 📷 对照照片",
     "2026-12-17 18:10"),

    ("ee4", "4吸盘并列吸盘模组·一吸盘一光模块 (OVEH + 4×VAS-15 + 150 长槽歧管条)",
     "4×VAS-15 ⌀15 L20 沿Y并列, 每杯吸1个光模块 (共4×光模块149.7×22.58×10, 长轴沿X平行) · 间距 26–40 mm 可调 (默认 35) · 中心 ±p/2, ±3p/2 · 150(Y)×30(X)×14 长槽歧管条 + 4×(20(Y)×24(X)×18) 滑块 M4 锁紧 · 名义吸力 34 N (每杯8.5N/模块) · 总高 105.6 mm",
     "一吸盘一光模块: 4 个光模块沿 Y 并列各由一个 VAS-15 吸取, 间距 26–40 mm 可调; 最小 26 (模块净距 3.42、滑块隙 6), 最大 40 (模块外沿 ±71.29 < 条半长 75, 余量 3.71); 页面含滑块/按钮 26–40 实时调间距 + 底部最小/最大俯视对比 (各画 4 个模块) · 源 tools/space_ee4_page.py",
     "2026-12-18 07:55"),
    ("ee", "吸盘末端执行器 (Festo OVEH + VAS-15)",
     "OVEH 107.3×50×49.6 · 415 g · 真空度 92% · 抽气量 18 L/min · 接口 ISO 9409-1-50-4-M6 (PCD50 4×M6)",
     "吸盘 VAS-15 ⌀15 · L20 · G1/8 · 8.5 N @ -0.7 bar · 11 g ‖ 工件 光模块 149.7×22.58×10 ‖ 总高 91.6 mm",
     "2026-12-12 12:10"),
    ("modred", "光模块 (红拉环) 三视图",
     "MOD30 149.7×22.58×10 · 金属 77.8 / 塑料尾 29.9 / 红拉环 41.9 (高 3.0, 顶面与上表面平齐) · 拉环孔 32.9×10.8",
     "红色拉环光模块单独三视图 (主/俯/左/轴测): 红拉环高 3.0mm, 顶面与模块上表面平齐 (z 7.0–10.0), 底边与模块底边平行 · 与 /space/mod 同一份几何 · 源 tools/space_mod_page.py",
     "2026-12-17 19:12"),
    ("mod", "光模块 (绿拉环) 三视图",
     "MOD30 149.7×22.58×10 · 金属 77.8 / 塑料尾 29.9 / 绿拉环 41.9 (高 3.0, 底边与模块底边平行) / 红拉环 41.9 (高 3.0, 顶面与上表面平齐) · 拉环孔 32.9×10.8",
     "tray 场景里那 30 个绿色光模块的单独三视图 · 与 /space/tray 同一份几何",
     "2026-12-12 12:40"),
    ("coc",      "COC 料笼",             "280 × 54 × 148 · 10 层 × 4 位 = 40 块裸板",
     "外形 280×54×148 · 10 层 · 每层 4 位 · 位节距 66 (板 60 + 空 6) · 侧板+角柱+托条 (COC 工序常规)",
     "2026-12-06 21:49"),
    ("cy",       "卡拉比-丘流形切面",    "亏格 g=6 · 7200 顶点 / 13680 面",
     "x⁵+y⁵=1 五次 Fermat 切面 (复二维→实二维) · 5 分支 · 孔洞数=亏格 6 · 逐点残差 3.6e-15 (calabi_yau.py 现算, 鼠标可旋转)",
     "2026-12-08 10:40"),
]


def html(base: str = "") -> str:
    """base: 外部可达前缀 (如 http://10.163.149.123:8888)，用于「复制全部链接」。
    空串时退回本机默认 BASE —— 页面本身一律用相对路径 /space/xx，反代/改端口都不漂。"""
    full = (base or BASE).rstrip("/")
    rows = "\n".join(
        f"""  <tr{' class="pin"' if k.startswith('tray/') else ''}>
    <td class="n">{i+1:02d}</td>
    <td class="nm"><a href="/space/{k}" target="_blank">{nm}</a></td>
    <td class="dm">{_cut(dim, 120)}</td>
    <td class="src" title="{struct}"><div class="sm">{_cut(struct, 130)}</div></td>
    <td class="tm">{created}</td>
    <td class="op"><a class="b" href="/space/{k}" target="_blank">{'🖱 可旋转 ↗' if k == 'cy' else '打开 ↗'}</a>
        <a class="b g" href="/space/{k}.json" target="_blank">JSON</a></td>
  </tr>""" for i, (k, nm, dim, struct, created) in enumerate(ITEMS))

    links = "\\n".join(f"{full}/space/{k}" for k, *_ in ITEMS)
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space · 三视图清单 ({len(ITEMS)})</title>
<style>
 :root{{--ln:#e2e8f0;--tx:#111827;--dim:#64748b;--cy:#0b7f8b;--bg:#fff}}
 *{{box-sizing:border-box}}
 body{{margin:0;background:var(--bg);color:var(--tx);font:14px/1.65 system-ui,"Noto Sans CJK SC",sans-serif}}
 header{{display:flex;align-items:baseline;gap:14px;padding:16px 22px;border-bottom:1px solid var(--ln)}}
 h1{{font-size:17px;margin:0;font-weight:600}}
 .sub{{font-size:12px;color:var(--dim)}}
 main{{padding:10px 22px 40px;max-width:1280px}}
 table{{width:100%;border-collapse:collapse;margin-top:8px;table-layout:fixed}}
 th,td{{text-align:left;padding:9px 8px;border-bottom:1px solid var(--ln);vertical-align:middle}}
 th{{font-size:12px;color:var(--dim);font-weight:500;border-bottom:1px solid #cbd5e1}}
 td.n{{color:#94a3b8;font-variant-numeric:tabular-nums;width:44px;font-size:12px}}
 td.nm{{line-height:1.5}}
 td.nm a{{color:var(--tx);font-weight:600;text-decoration:none;border-bottom:1px dashed transparent}}
 td.nm a:hover{{border-bottom-color:var(--cy);color:var(--cy)}}
 td.dm{{font-family:ui-monospace,monospace;font-size:12px;color:#0f172a;line-height:1.55;word-break:break-word}}
 td.src{{font-size:12px;color:var(--dim);line-height:1.55;word-break:break-word}}
 td.src .sm{{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}}
 tr.pin td{{background:#f7fbfc}}
 tr.pin td.nm a{{color:var(--cy)}}
 td.tm{{font-size:12px;color:var(--dim);white-space:nowrap;font-variant-numeric:tabular-nums;width:128px}}
 td.op{{width:180px;white-space:nowrap;text-align:right}}
 .b{{display:inline-block;font-size:12px;padding:3px 9px;border:1px solid var(--ln);border-radius:6px;
     color:var(--cy);text-decoration:none;background:#fff;margin-left:6px}}
 .b:hover{{background:#f1f7f9;border-color:#b9d8de}}
 .b.g{{color:var(--dim)}}
 .btn{{font:12px system-ui;padding:6px 12px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer;margin-left:auto}}
 .btn:hover{{background:#f2f6f8}}
 #lbx{{display:none;position:fixed;left:0;right:0;bottom:0;background:#0f172a;color:#e8eef5;padding:14px 22px;
      box-shadow:0 -6px 24px rgba(15,23,42,.25);z-index:9}}
 #lbx h3{{margin:0 0 8px;font-size:13px;font-weight:600}}
 #ltx{{width:100%;height:150px;font:12.5px/1.7 ui-monospace,monospace;background:#111c2b;color:#dbe7f3;
       border:1px solid #334155;border-radius:6px;padding:8px;resize:vertical}}
 #lx{{margin-top:8px;font:12px system-ui;padding:4px 12px;border:1px solid #334155;background:#1e293b;color:#e8eef5;
      border-radius:6px;cursor:pointer}}
 code{{background:#f6f8fa;padding:1px 5px;border-radius:4px;font-size:12px}}
</style></head><body>
<header>
  <h1>space · 三视图清单</h1>
  <span class="sub">{len(ITEMS)} 个页面 · 全部在 <code>{full}/space/…</code> · 每页右键可复制图片，JSON 为参数接口</span>
  <button class="btn" id="bc">📋 复制全部链接</button>
</header>
<main>
<table>
  <colgroup><col style="width:46px"><col style="width:25%"><col style="width:23%"><col><col style="width:96px"><col style="width:126px"></colgroup>
  <thead><tr><th>#</th><th>名称</th><th>关键尺寸 (mm)</th><th>几何结构</th><th>建立时间</th><th style="text-align:right">打开</th></tr></thead>
  <tbody>
{rows}
  </tbody>
</table>
<p class="sub" style="margin-top:18px">
  说明：页面由 <code>tools/space_server.py</code> 现算（同一份代码两端都跑；550C 走 systemd
  <code>zmax-space-8817</code> + nginx 8888 反代，Windows 裸进程直占 8888）；每页地址可带参数覆盖尺寸，例如
  <code>/space/bi?layers=24&amp;pitch=62</code>、<code>/space/switch?cols=36&amp;rows=2</code>。
</p>
</main>
<script>
const LINKS = `{links}`;
function showBox(){{
  var b=document.getElementById('lbx');
  b.style.display='block';
  var t=document.getElementById('ltx');
  t.value=LINKS; t.focus(); t.select();
}}
document.getElementById('bc').onclick = function(){{
  const el=document.getElementById('bc');
  const done=(ok)=>{{ el.textContent = ok ? `✅ 已复制 {len(ITEMS)} 条` : '⚠️ 已展开，Ctrl+C 复制';
                    setTimeout(()=>el.textContent='📋 复制全部链接', 2600); }};
  if(navigator.clipboard && navigator.clipboard.writeText){{
    navigator.clipboard.writeText(LINKS).then(()=>done(true)).catch(()=>{{ showBox(); done(false); }});
  }} else {{ showBox(); done(false); }}
}};
document.getElementById('lx').onclick = function(){{ document.getElementById('lbx').style.display='none'; }};
</script>
<div id="lbx">
  <h3>{len(ITEMS)} 条链接（已全选，Ctrl+C 复制；或右键复制）</h3>
  <textarea id="ltx" readonly></textarea>
  <button id="lx">关闭</button>
</div>
</body></html>"""

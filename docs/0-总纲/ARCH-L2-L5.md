# Z-MAX 系统架构 · L2→L5 分层映射（2026-11-27 夜 · 实测定稿）

> 这份文件回答一个问题：**系统层面的每一层，落在哪个真实进程/端口/符号上。**
> 所有条目都是今夜实测（`/stats`、`/health`、`ss -ltn`、进程表）能核对的，不写"计划中"。
> 与 `CODE-MAP.md` 的分工：CODE-MAP 管"概念→代码行"，这里管"**层→服务→数据流**"。

---

## 一、一句话

> 用**一个状态空间**表示世界，用**一个流形**承载动力学，用**势场与度规**把约束表达成几何，
> 上层只给条件，最下层收口执行。

四个视角（状态 / 流形 / 势场 / 动作）不是四个模块，是同一件事的四个切面。
**度规即约束** —— 约束不写在 if 里，编码进 `config/calib/zmax_manifold.json#metric`。

---

## 二、L2 → L5 分层（实测）

| 层 | 职责 | 真实载体（端口/进程） | 关键符号 / 真源 | 实测状态 |
|---|---|---|---|---|
| **L2 执行** | 技能原子、运动闸门、证据留痕 | `8797 tcp_ar_server`（move_rel / move_abs / rot_rel）、`l2_daemon`（Unix FIFO，**Windows 缺失**）、`7193 ctl_auth` | `tcp_ar_server.py: /api/arm/*`、`sdk_ctl.py: cmd_move_abs` | 8797 活（200）；l2_daemon 在 Windows 不可用 → 已改为直连迁移 |
| **L3 感知/状态** | 43D 观测组装、SU(2) 映射、多源融合 | `8793 cam_live_stream`（视觉入口 + 手动控制）、`10082/10083` AOI、`8792` 手臂相机 | `shared_runtime._ss_ensure_obs43`、`su2.encode_obs43`、`_gold_region()` | 8793 活；AOI 两路 200 |
| **L4 世界模型/流形** | 潜空间预测、接触/性能流形、3DGS 重建 | `550C 8816`（3DGS 渲染）、`550C 8806`（自动采集）、`8814`（训练队列） | `manifold_engine.project/gradient_flow`、`LatentPredictor`、`ContactManifold` | 8816/8806/8814 全活；今夜新增 2 个训练 job |
| **L5 规划/认知** | 任务编排、动作调制、安全否决、大模型层 | `TaskPlanner`、`ActionModulator`、`safety.saturate`、`Qwen2.5-VL-3B`（**未部署**） | `config/tasks/tasks.json`（配置实时跟随） | 规划/调制在位；Qwen-VL 缺模型与依赖（见 §五） |

**洋葱顺序**：L5 只给"条件和偏好"，L4 把它变成流形上的目标点，L3 把它变成状态增量，L2 把它变成一次真实位移并留下证据 JSON。
反向也成立：L2 的每次位移 → L3 的状态帧 → L4 的潜空间轨迹 → L5 的记忆。

---

## 三、服务拓扑（今夜实测的端口表）

**本机（Windows 工位机）**

| 端口 | 进程 | 作用 | 状态 |
|---|---|---|---|
| 8793 | cam_live_stream | 6 路同屏 + 手动控制 + AOI 转发 + `/aoi_big` 大图页 | 200 |
| 8797 | tcp_ar_server | 执行通道：`move_rel`/`move_abs`/`rot_rel`/`guide` | 200 |
| 8799 | dashboard_server | 服务汇总（91 项，含 550C 的 24 个端口/67 个 unit） | 200 |
| 8802 / 8810 | 渲染 | 3DGS 场景 / 实时视图 | 200 |

**550C（Intel 550C · 192.168.23.70）**

| 端口 | 服务 | 作用 | 状态 |
|---|---|---|---|
| 8806 | zmax-gs-autocap | 自动采集（120 帧 + 0.10m 跨度 → 自动打包提交） | 活 |
| 8814 | zmax-training-api | 训练队列 | 活 |
| 8816 | zmax-gs-render-stream | 3DGS 实时渲染（today: out_merged_3k / PSNR 20.88） | 200 |
| 8818 | zmax-svcstatus | systemd 单元状态 | 200 |
| 8888 | nginx | 服务站导航 | 200 |

**工控机（192.168.23.23）**：`10082` 金手指 AOI（`/region` `/picture` `/param` `/capture_detect`）、`10083` 表面检测。

---

## 四、今夜打通/修好的闭环（可复盘）

### 4.1 视觉 → 执行 的手动闭环
`8993/station` 的六个平动 + 四个旋转按钮 → `8793 /ctl/move` → Windows 直连分支 → `8797 /api/arm/move_rel | rot_rel` → `sdk_ctl.py` → 珞石 SDK → 真实位移 → `sdk/logs/*.json` 证据。
**设计纪律**：取数（视觉）与动臂（轨迹）分两个通道，一个按钮绝不干两件事。

### 4.2 规整图的还原链（今晚最长的一条调试）
工控机的 `kind=crop` 是**原图 1455×70 纵向拉伸 3.7 倍**的产品，把它当"真值"再加工就会越修越歪。
最终口径：**直接从 `kind=origin(2448×2048)` 按 `/region` 的四边形透视裁切**，输出 1455×70 原像素；
再按现场要求外扩（横向 0.95 / 纵向 1.55 / 只收左边 / 只收上边沿）、纵向 ×2、自动摆正（实测残留 0.019°）。
**这条链的意义**：证明"显示口径"和"送检口径"必须分开治理，否则两边都在改同一张图。

### 4.3 AOI 缺陷检测（新增，段级）
`原图 → /region → 19 根等分 → 量化特征（亮度/斑驳/暗斑/上下比/横纹）→ 初标 → 数据增强 190 张 → YOLOv8n 训练`。
数据落在 `D:\ZMAX\data\datasets\gold_defect`（同类副本在 `550C:~/datasets/gold_defect`）。
类别：`0=gold_ok`、`1=gold_defect`。
**限制如实标注**：单工件 19 个真实样本，增强不产生新缺陷形态，模型只用于**跑通闭环**。

---

## 五、已知边界（不粉饰）

| 事项 | 现状 | 为什么 |
|---|---|---|
| `l2_daemon` | Windows 无法启动 | 命令通道是 Unix FIFO（`os.mkfifo` 不存在）；已用直连迁移绕开 |
| `Qwen2.5-VL-3B` | 不可用 | `models/qwen2.5-vl-3b` 不存在；本机与 550C 都没有 torch/transformers（550C 只有 XPU 版 torch，已装 ultralytics） |
| 金手指成像分辨率 | 每根 ≈76×70 px | 相机固定、靠近不改变放大率（实测 5mm 位移后跨度不变）；要检测 1–2px 划痕需 ≥150px/根 |
| 缺陷标签真值 | 启发式初标 | 用"异常分 + 现场约一半"先验，尚未经人工逐根复核 |
| 550C train_venv 的 pandas | 装不上（C extension not built） | 试过 `--force-reinstall --only-binary :all:` 与 `pandas<3` 均失败；**不影响** YOLO 训练与 8821 推理（已实测跑通），只在 ultralytics 结果表格统计时才 import |

---

## 六、护城河（三条，能落到代码）

1. **度规即约束**：约束编码在 `zmax_manifold.json#metric` 与 `#inject`，而不是散落的 if 判断 —— 让"能不能走"和"该往哪走"是同一个几何对象。专利 ZMP-2026-013 的立足点。
2. **一空间一流形**：状态（`x`）、度规（`g`）、势场（`Φ`）、动作（`ξ`）是同一套数学的四个投影，跨 L2–L5 不换语言，因此**上层改条件不需要改下层接口**。
3. **双通道 + 证据链**：取数通道与执行通道物理分离；每一次真实位移都在 `sdk/logs/` 留一份 JSON（含 rc/位移/耗时/报警增量），使"机器动了多少"是可审计的，不靠自述。

---

## 七、维护纪律

- 改服务端口 / 改名 / 增删层内职责 → **回来改这张表**（和 CODE-MAP 一样是纪律，不是文档工作）。
- 这张表里每个"实测状态"都能用一条命令复现：
  `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:<port>/`、`ss -ltn`、`systemctl is-active`。
- 不确定的项一律写"未验证"，不写"应该"。

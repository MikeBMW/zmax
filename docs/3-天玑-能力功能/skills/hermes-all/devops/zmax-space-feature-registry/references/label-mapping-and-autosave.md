# Label ↔ 第二层功能映射与自动保存口径

## 1. Label 清单（10 条）语义落点

| Label ID | 名称 | 第二层功能落点 | 状态口径 |
|---|---|---|---|
| `sOBJ-02-04` | 光模块位姿估计(图像) | `FN-SYS0-PERC-SRC-01`（改名：光模块位姿估计（图像，方盘源件）） | YOLO 3D 位姿 + 归槽已实现；条码/拉环正反面未实现，必须写部分实现 |
| `MANI-05-02` | 光模块柔性抓取 | `FN-SYS0-EXEC-GRASP-01`（新）、`FN-SYS0-EXEC-TOOLCH-01`；用户若已绑 `MOTION-01` 则保留 | 场景仿真：单吸盘/4吸盘/薄片夹；IHS 定制夹爪/真机真空未接 |
| `MANI-03` | 位置微调 | `FN-SYS0-EXEC-FINEPOS-01`（新） | `/space/skill/precision` 接口/仿真在役；真机与 ≤1mm 待实测 |
| `MANI-04` | 姿态微调 | `FN-SYS0-EXEC-FINEORI-01`（新） | 同上，SE(3)+yaw 精度收敛 |
| `MANI-08` | 双臂协同 | `FN-SYS0-EXEC-DUALARM-01`（新） | 场景 R/L 双臂仿真（`runAltPiece`/教师循环）；真机未接 |
| `MANI-09` | 多机动作协同 | `FN-SYS1-PLAN-MULTI-01`（新）、`FN-SYS0-EXEC-CART-01` | 仅红蓝车 `/space/nav` + 单机编排；辅助机械臂联合调度未接 |
| `MANI-10` | 自动翻转放料 | `FN-SYS0-EXEC-FLIP-01`、`FN-SYS0-EXEC-PLACE-01` | FLIP 是翻转电机执行，PLACE `load_green` 完成翻面放料；两条共同承载 label |
| `MANI-11` | 盘搬运与调度（桌面） | `FN-SYS1-PLAN-ORCH-01`、`FN-SYS0-EXEC-TRAYSWAP-01`、`FN-SYS0-EXEC-CHANGE-01`、`FN-SYS0-EXEC-CART-01` | 按用户最终绑定为准；场景内满盘/换盘/小车动作已仿真 |
| `COM-07` | 上位业务系统接口 | `FN-SYS2-INTERACT-MES-01`（新） | 未实现，仅接口定义；MES/WMS/MCS 与扫码硬件预留 |
| `SAF-01-A01` | 碰撞检测与避障 | `FN-SYS0-SAFE-CORRIDOR-01`（改名：碰撞检测与避障 / 安全通道纠偏） | 20mm 安全通道/否决+纠偏仿真；头部 4 相机 BEV/真机碰撞未接 |

判定顺序：先看 label 的动词/对象是否已有同名或近义功能；没有就新增第二层功能并写清输入/输出/判据/真实状态；已有但名字不对就改名并保留原 ID（ID 是外部引用锚点）。不要把 label 只挂在宽泛的总控功能上。

## 2. 自动保存实现要点

- 服务端真源：`zmax_data/space_function_labels.json`，格式 `{"assignments": {fn_id: [label_id, ...]}}`。
- 写接口：`POST /space/structure/labels`，body `{fn_id, label_id, op:'add'|'remove'}`；也支持 `{fn_id, labels:[...]}` 整条替换。批量替用户补绑时优先逐条 `add`/`remove`，避免覆盖用户并发手工改过的其他 fn；操作前先读出当前 `assignments` 快照。
- 前端 `saveLabel(fn,lid,op,prev)`：
  1. 先乐观改 `DATA.function_labels` 并 `render()`，状态切 `自动保存中…`。
  2. POST 成功后用返回的 `assignments` 覆盖、写 `localStorage['zmax_structure_labels_v1']`、状态 `✓ 已自动保存`、`toastMsg`、`render()`。
  3. 失败回滚 `prev` 并显示 `自动保存失败`；用 `_lblBusy` 防重入。
- 本地草稿只在服务端 `assignments` 为空时恢复，避免旧草稿覆盖服务端已保存状态。
- 验收：临时给未绑定功能加 label → `curl /space/structure/labels` 有值 → 刷新页面 label 仍在 → 移除 → 服务端恢复原快照（`equal=true`）。

## 3. 功能 → 服务映射审计补充

- `CART-01` 的页面 4/5/6 按钮由 `navServiceCall` 调 `/space/nav`（`space_nav_service.py`，VEH.5.422），服务为 `SVC-API-NAV-01`，同时供 `MULTI-01`。
- `FINEPOS-01/FINEORI-01` 调 `/space/skill/precision`（旧别名 `/space/plan/precision` 兼容），服务为 `SVC-ALG-PRECISION-01`，`space_place_precision.py` / `space_skill_service.py`；`GET /space/skill/precision?simulate=1` 可只读探活。
- `VIEW-01` 输入清单要包含 `🎯 轨迹航点` 面板及 `bWps/wpBack/wpPrev/wpNext/wpPause/wpCopy`，别漏可见控件。
- 每次改服后 probe 相关 GET 端点 200（如 `/space/nav`、`/space/skill/precision`、`/space/manifold`、`/space/tray/scene/scene.json`），并回读 `/space/features.json` 的 `summary` 计数。

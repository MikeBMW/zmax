---
name: zmax-feature-taxonomy
description: Use when 按三层工艺/功能/服务分类、分平台/场景或改 /space 功能清单服务.
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [zmax, feature-list, system-design, taxonomy]
    related_skills: [zmax-scene-marvin-900-system, zmax-service-architecture]
---

# Z-MAX 功能清单分类与 /space 功能清单服务

## When to Use
- 要按「第一层 工艺 → 第二层 功能 → 第三层 服务」组织功能清单，或把功能挂到 System 2 / System 1 / System 0。
- 要给具体摆盘/工位场景定义原子功能，区分平台能力与场景功能，或给功能挂算法/数据/接口服务。
- 要改 8888 的 `/space/features` 页面/JSON 或加分类折叠、搜索、导出。

## 分类铁律

1. **主层级是三层，不是双轴**：第一层**工艺**（任务链/流程，`FLOW-*`）→ 第二层**功能**（可独立验证的原子能力，`FN-*`）→ 第三层**服务**（`SVC-*`：算法服务/数据服务/接口服务）。`scope=platform|scene` 只是功能层的标签；`System 2|1|0|平台支撑` 只是功能的运行层级。页面默认按三层展示，System/scope 只作为功能层的备用视图。
2. **编号必须一套口径**：所有原子功能统一 `FN-`：平台 `FN-SYS2-01/FN-SYS1-31/FN-SYS0-35/FN-PLAT-74`，场景 `FN-I01–FN-I04`；流程 `FLOW-S900-01/02`；服务 `SVC-ALG/DATA/API-xx`。禁止场景用 `F-Ixx` 而平台用 `FN-*`；改前缀要同步场景 md、`space_feature_service.py` 解析前缀（`startswith("| FN-I")`）和 `space_index_page.py` 文案。
3. **先判 scope**：换场景/换物体还能复用 ⇒ 平台；绑定具体场景的物体、槽位、盘序、几何 ⇒ 场景。
4. **再判 system**：System 2 = L4/L5 认知、监督、世界模型、记忆、学习；System 1 = L3 调度、任务/序列规划、VLA；System 0 = L2 检测、安全、运动学、原子技能、执行控制。
5. **原子功能 vs 工艺/流程**：教师多盘循环、换盘、UPH 观测是 `FLOW-*` 工艺，不混进原子功能表。
6. **平台基线不改写**：旧 `state_space_feature_list.md` 的 `F-A–F-H` 保留为平台能力；场景功能新增独立场景章节/文件，用 `FN-Ixx` 编号，并写 `depends_on` 复用平台能力（如 `FN-I01/FN-I02` 复用 `F-C01 YOLO`）。
7. **具体物体定义**：不要用泛泛“视觉感知”。至少写清：光模块（带拉环，`149.7×22.58×10mm`）、方盘/4#周转盘（`315×230×40mm`，`1×12` 槽，源件容器）、目标托盘/左盘 MOD30（`545×380×10mm`，`3×10=30` 槽，目标容器）。方盘里的光模块=源件；托盘里的光模块=占位件；架子车/备用盘不算源件。
8. **摆盘场景功能示例**：`FN-I01 方盘光模块源件检测`（System 0，`src`）、`FN-I02 托盘光模块槽位占用检测`（System 0，`occ`）、`FN-I03 摆盘本轮任务规划`（System 1）、`FN-I04 摆盘运动执行控制`（System 0，simulation-only）。
9. **服务层字段齐全**：每条服务至少写 `svc_id/name/svc_type(algorithm|data|api)/svc_type_label/endpoint/source/used_by/status/note`；服务映射必须指向真实端点或数据源（例：YOLO 检测 → `POST /space/tray/scene/yolo_vision`；规划 → `/space/plan/scene900/*`；工程库 → `zmax_engineering.db::functions`），不能只写类型名。
10. **全集真源是工程库 `functions` 表**，不是旧文档：查 `data/database/zmax/zmax_engineering.db`；`docs/.../功能清单_Z-MAX_20261012.md` 的 74 条是历史快照。场景 `FN-Ixx` 未进 `functions` 前，由 `/space/features` 合并展示。

## 在 8888 `/space` 加功能清单服务

- 不新开端口：`GET /space/features` 页面 + `GET /space/features.json` JSON；实现模块 `tools/space_feature_service.py`，在 `tools/space_server.py` 的 `do_GET` 分发，入口挂到 `space_index_page.py` 的 `ITEMS` 与 `space_state_space_service.services_payload()` 的 `features` 字段。
- 数据只读：SQLite `file:<db>?mode=ro` + `uri=True`；场景功能从 `docs/3-天玑-能力功能/scene_marvin_900_feature_list.md` 每次请求解析——`| FN-I` 行进 `functions`，`| FLOW-S900` 行进 `scene_flows`；服务放在模块常量 `SERVICES`（`hierarchy_layer="第三层 服务"`），不要在页面里手写死行。
- **三层嵌套折叠**：页面 `GROUP='layer'` 默认渲染 3 个顶层 section：`L1 工艺`、`L2 功能`（内部再按 System 2/1/0/平台支撑分 4 个 `.subcat`）、`L3 服务`（内部按算法/数据/接口分 3 个 `.subcat`）。每个 `.cat`/`.subcat` 用 `data-cat` 键（`L1/L2/L3`、`L2:sys2…`、`L3:algorithm|data|api`），点 header 切换 `.collapsed` 并维护 `COLLAPSED` set；`全部折叠/展开` 遍历/填充 `ALL_KEYS`。备用视图 `sys`/`scope` 仍保留。旧选择器 `#f_all/#f_plat/#f_scene` 已废弃，浏览器验收改用 `.cat` / `.subcat`。
- JSON 字段：`hierarchy`、`layers{process,function,service}`、`functions`、`scene_flows`、`services`、`systems`；`summary{total,platform,scene,process,service,total_all,by_layer,by_system,filter}`。服务行带 `svc_id/name/svc_type/svc_type_label/endpoint/source/used_by/status/note`。支持 `?scope=scene|platform&system=sys0&q=...`。
- 页面支持搜索、三层视图、System/scope 视图、折叠展开、复制 JSON、导出 JSON；内嵌数据用 `__DATA__` 占位 + `.replace()`，JSON 中 `</` 转成 `<\/`。
- 文档同步：`scene_marvin_900_feature_list.md` 写明三层定义和 SVC 服务表；`space_index_page.py` 入口描述写 `工艺 N + 功能 N + 服务 N = 总条数`。
- 验收：`py_compile` 模块和路由；`zmax-space-8888` 重启后用 `is-active` 轮询；`/space/features` 200（内嵌全量 JSON 约 300–400KB）、`/space/features.json` 200 且 `by_layer` 为 `{第一层 工艺:2, 第二层 功能:91, 第三层 服务:10}`；浏览器 console 验 `.cat` 3 个、`.subcat` 7 个、点击 L3 header 后 `.cat.collapsed` 存在、`全部折叠` 后 collapsed 数=10、`全部展开` 后=0。

## 功能清单全集在哪里看
- 桌面控制台左侧 `📋 功能清单`（或 `Z-MAX 平台/System 2/System 1/System 0` 卡）。
- 只读工程库服务 `http://127.0.0.1:8798/functions`、`/summary`、`/systems`。
- SQLite：`data/database/zmax/zmax_engineering.db` 的 `functions` 表。
- 8888：`/space/features`（页面）与 `/space/features.json`（合并平台 + 场景清单）。

---
name: ss86-node-canvas-runtime
description: Use when 86 节点要逐节点跑且画布/左臂跟随，或单步在 INTACT 卡死。
trigger: 86 节点 / 画布跟随 / ss_hl / 单步调试 INTACT 卡死
---

# 86 节点顺序运行 + 画布跟随 + 单步调试

## 入口与命令

- 后端顺序跑：`gui-venv311/bin/python tools/ss_backend_run.py`（读画布 `exec.order`，默认跳过运动节点）
- 每节点停留：`ZMAX_BE_PACE_MS`（默认 1000）
- 单节点超时：`ZMAX_NODE_TIMEOUT_S`（默认 20；**调试器在场时自动禁用**，见坑 3）
- 画布跟随：后端每节点写 `ss_hl <节点id>` 到 `/tmp/zmax_nav_cmd`；`studio.py::_ss_hl_cmd` 高亮并滚动
- 视野复位：`echo ss_fit > /tmp/zmax_nav_cmd`

## 坑（按踩到顺序）

1. **画布不从 JSON 读节点**：控制台从 `data/database/zmax/zmax_engineering.db` 的 `canvas_nodes` 表同步，节点 id 加载时临时生成。改显示编号必须同时改 DB 的 `params.code` 与画布 JSON 的 `params.code`，只改一个会出现「编号跳号 / 高亮错节点」。校验两者 86/86 一致。
2. **VSCode 文件断点存在 sqlite**：`~/.config/Code/User/workspaceStorage/*/state.vscdb` 的 `debug.breakpoint`；删代码里的 `breakpoint()` 不管用，必须清 DB 并重启 VSCode（多个 workspace 都要清）。
3. **debugpy + torch = abort**：`Fatal Python error: Aborted`，栈全在 pydevd。三级防护：`ZMAX_DEBUG_SESSION=1` + `ZMAX_INTACT_UNDER_DBG=skip`，在 `service.ensure_ready`、`service.run_once`、`nodes/impl/intact.py` 三处 early-return；同时 `PYDEVD_USE_CYTHON=NO`、`OMP/MKL=1`、`KMP_DUPLICATE_LIB_OK=TRUE`。**不要**用 `sys.gettrace()` 判断（VSCode 下可能为 None），要用 env。
4. **`sw_intact` 干等 300s**：它轮询 `model_calls`，无头跑没人产就卡死 → `ZMAX_SW_WAIT_S` 限上限（8s）。
5. **`subProcess: false`**：VSCode 默认 attach 子进程，会把会话带崩。
6. 崩溃取证：`faulthandler.enable(/tmp/ss_fatal.log)`，未捕获异常也写同一文件。

## 左臂联动（AR 仿真 8797，不动真机）

- `tools/ss_mani11_larm.py::step_once()` 一拍：11D 流形梯度 → `POST /api/larm/cmd {"tipz": mm}`
- **只在「执行器」节点调用**（`ss_backend_run.py` 的 motion-skip 分支判断 `"执行器" in name`），否则从 1 号节点就开始动，与画布不同步
- 参数：`ZMAX_LARM_STEPS_NODE`、`ZMAX_LARM_TICK_S`、`ZMAX_LARM_MM`

## 验收口径

- 整轮必须打印 `第 1 轮完成: N 节点执行成功, Xs` 且 exit 0
- 实测：无调试 86/86 全跑 117–149s；`ZMAX_DEBUG_SESSION=1` 下 80 成功 63.5s
- 状态存档：`reports/ss86_state/<ts>/{state.json,README.md}`

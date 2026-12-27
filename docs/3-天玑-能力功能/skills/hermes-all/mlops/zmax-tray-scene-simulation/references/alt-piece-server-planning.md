# 7盘 alt_piece 服务端规划与 YOLO 观测交接

## 触发
- 改/排查 `scene_marvin_900_state` 的 7 盘 `alt_piece` 规划、YOLO→plan 数据流、`no-target` / “规划在哪里”。

## 三层边界
- YOLO 推理层仍是 `tools/tray_yolo_3d_batch.py:run_frames()`（由 `/space/tray/scene/yolo_vision` → `yolo_model_service.scene_vision` 调用）；它只产出 `boxes_3d`，不调用规划。
- 任务/航点规划层是 `POST /space/plan/task_plan` `mode=alt_piece` → `space_plan_service.task_plan` → `space_tray_scene_task.alt_plan`；返回 `sides[].batches/pieces/waypoints`。
- **关节轨迹层**是 `POST /space/plan/task_ik` `mode="arm_traj"` → `space_plan_service.task_ik` → `space_tray_scene_traj.arm_traj()`；输入 `{side,q0,target,Z,dir,tag,mouth,ee4,thin,keep_clear,maxdq,colliders}`，返回连续 `qs`、`n/maxDq/minClr/maxErr/dir/dur_ms/stats/ik_ms`。页面 `_flipArmTo` 默认只把服务端 `qs` 交给动画回放；IK/路径插值/碰撞检查已不在页面主链。只有 `window.__SERVER_TRAJ===false` 才走页面旧 `_flipTargetCandidates/_flipPlanPath/_flipSmoothPlan` 兜底（本地 `_flipClear` 也只在兜底时执行）。
- `space_tray_scene_traj.py` 是**轨迹实现模块，不是独立服务/新端口**；对外服务仍是 8888 的 `space_server.py:819-820 → space_plan_service.py:164/165 → space_tray_scene_traj.py:283 arm_traj`。
- 说“检测之后是 IK 服务吗”时必须区分：YOLO → 页面观测 → `task_plan(mode=alt_piece)` → 页面逐步调用 `task_ik(mode=arm_traj)`（服务端算轨迹）→ 页面回放；不能再说轨迹还在页面。

## 每拍链路
```text
alt_piece(kind)
  → visionYoloScan() POST /space/tray/scene/yolo_vision
  → run_frames() 产出 boxes_3d
  → visionFromYolo(j): 按 3D 位置最近槽归槽 (±14mm 半径, pan z±8 / tray z±7)
      VISION_RESULT.dets: {side,kind:'pan'|'tray',slot,xyz,yaw,conf}
      VISION_RESULT.occ[side].mask (tray 占位)
  → _visionPanDets → _visionPanSrc: pan 命中找实体 mesh g, xyz=wpos(g)
  → _redSrcSlots/_flipSrcSlots: infoR/infoL={src,slots,cfg,trayId,...}
  → _altSrvPlan: body={mode:'alt_piece',kind,single_tray,cup,sides,free_slots}
  → POST /space/plan/task_plan
  → alt_plan: 分配 tray 槽位 + 4件分批 + 单件选择 + 取放航点
  → 页面 _srvBatches/_srvPieces 按 mid/xyz 映射回 mesh
  → 每段 _flipArmTo: POST /space/plan/task_ik {mode:'arm_traj',side,q0,target,Z,dir,mouth,ee4,thin,colliders}
  → space_tray_scene_traj.arm_traj(): FK + 加权 IK + 插值 + 桌面/刚体避障
  → 页面只按返回 qs 回放（附带吸件/放件/夹爪翻转动作）
```

## 请求 body 关键字段
```json
{
  "mode":"alt_piece",
  "kind":"red",
  "single_tray":true,
  "cup":{"R":86.6,"L":100.6},
  "sides":{
    "R":{"tool":"single","src":[{"mid":"...","pan_id":"GR_tab0","k":3,"xyz":[0,0,0]}],"slots":[{"rc":[0,1],"xyz":[0,0,0],"id":"R_tray1"}]},
    "L":{"tool":"ee4","src":[],"slots":[]}
  },
  "free_slots":[{"rc":[0,0],"xyz":[0,0,0],"id":"R_tray1"}]
}
```
- `src.xyz` 是 `wpos(g)` 的实体世界坐标；YOLO 只决定“哪只件命中”，不直接用粗检测中心。
- `cup`: 页面 `_altSrvPlan.cupOf` 按工具算：ee4/single=`MOUTH+H/2`，thin=`MOUTH-H/2`；服务端航点 z 和页面执行器必须同口径。
- 返回源件带 `mid`，页面 `_srvMapItem` 按 `mid` 或 `xyz` 回指 mesh，不能假设下标顺序稳定。

## 口径坑
- `sides.*.slots` 来自 `VISION_RESULT.occ[side].mask`；但 `free_slots` 来自 `_singleTrayFreeSlots()` → `trayOccupancy()`（场景 mesh 占用），不是 YOLO occ mask。`alt_plan` 在 `single_tray` 下只消费 `free_slots` 做左右臂分槽，因此当前“源件”是 YOLO 驱动、“单 tray 空槽分配”是场景占用驱动；要求全 YOLO 需改 `_singleTrayFreeSlots()` 优先 `VISION_RESULT.occ`，并回归其它调用方。
- 完整 body 与完整响应不落盘；页面 `window.__LAST_ALT_PLAN` / action `plan_srv` 只存摘要（service、plan_ms、n_mod、每侧 n/batches/pieces 数）。要原文看 DevTools Network `/space/plan/task_plan`，或在页面 `_altSrvPlan` 的 fetch 行断。
- 页面必须校验 `j.mode==='alt_piece'`；旧 8888 进程返回旧 plan JSON 时应直接报“8888 仍是旧规划代码，请重启调试会话”，不能当空规划静默继续。

## 调试断点
- VSCode Python：
  - 任务规划：`space_server.py` `_PL.task_plan(body)`（条件 `body.get('mode')=='alt_piece'`）→ `space_plan_service.py` 的 alt 分支 `out=_TK.alt_plan(payload)` → `space_tray_scene_task.py:548`（`alt_plan` 第一行可执行）；step into `:455 _alt_alloc_single_tray`、`:483 _alt_red4_batches`；看 `payload["sides"]["R/L"]["src"/"slots"]`、`payload["free_slots"]`、`out_sides`、`n_mod`。
  - 轨迹：`space_server.py` 的 `/space/plan/task_ik` handler（:819-820，条件可看 `body.get('mode')`）→ `space_plan_service.py:164 task_ik` 的 `:165 mode=='arm_traj'` → `space_tray_scene_traj.py:283 arm_traj`；看 `q0/target/Z/colliders`、`plan["qs"]`、`stats`、`minClr/maxErr`。细断点：`:333 solve_at`、`:420 plan_points`、`:389 smooth`、`:127 _clear`、`:219 _ikw`、`:590 target_cands`、`:619 try_keys`；只停某一步可在 `:283` 用条件 `payload.get('side')=='R' and 'over' in str(payload.get('tag'))`。`space_tray_scene_traj.py` 是模块，不是独立服务；没有另一个端口。
- 浏览器 DevTools（页面 JS，Python 断点打不到）：`_altSrvPlan` 的 body/fetch、`_redSideRun4L` 消费 `srvSide`、`_flipArmTo` 的 `_srvPlan`/fetch、`window.VISION_RESULT`、`window.__LAST_ALT_PLAN`、`window.__SRV_TRAJ_LAST`/`__SRV_TRAJ_HIST`。
- YOLO 断点仍在 `tray_yolo_3d_batch.py` 的 `model.predict` / `out_frames.append`；它每拍在规划之前运行。

## 验真
```bash
curl -s -X POST http://127.0.0.1:8888/space/plan/task_plan \
  -H 'Content-Type: application/json' \
  --data '{"mode":"alt_piece","kind":"red","single_tray":true,"cup":{"R":86.6,"L":100.6},"sides":{"R":{"tool":"single","src":[{"mid":"a","pan_id":"GR_tab0","k":0,"xyz":[-370,50,20]}],"slots":[]},"L":{"tool":"ee4","src":[],"slots":[]}},"free_slots":[{"rc":[0,0],"xyz":[530,250,5]}]}'
```
应返回 `ok=true, mode=alt_piece, service_path=/space/plan/task_plan, n_mod=1, plan_ms>0`；再查 `/space/plan/health` 的 `calls` 增长、`last_kind=alt_plan`。若旧进程返回旧结构，重启 VSCode 调试会话后强刷场景页。

轨迹服务单段验真（可直接 import 调，不依赖 8888 在线）：
```bash
cd /home/ubuntu/zmax && python3 - <<'PY'
import sys; sys.path.insert(0,'tools')
import space_plan_service as P
r=P.task_ik({'mode':'arm_traj','side':'R','q0':[-0.366519,0.500909,-2.06996,-2.270673,1.380555,-0.111701],
  'target':[-370,50,106.6],'Z':380,'tag':'pick','mouth':86.6,'ee4':False,'colliders':[]})
print({k:r.get(k) for k in ('ok','mode','service_path','n','maxErr','minClr','dir','ik_ms','stats')})
PY
```
应返回 `ok=true, mode=arm_traj, n>=2, maxErr<=1.2, minClr>=3.0`；服务端 `STATE["last_kind"]=="arm_traj"`。页面集成还要抽 `<script>` 跑 `node --check`，并在页面看 `window.__SRV_TRAJ_HIST` 每段 `ok=true`。

## 性能与超时坑（页面“不动/取消”先看这里）
- **禁止逐 10/18mm 笛卡尔点解 IK**: 页面实际 `colliders` 快照含桌子/料盘/模块/翻转电机/机器人本体，逐点 IK+碰撞在 Python 里一段可 45s+ 超时；`/space/plan/health` 会出现 `last_kind=arm_traj, ok=false, ms≈45168`，页面 fetch 失败后 `REDLOAD.on=false`，另一臂抛 `{"cancel":true}`，runtime 错误看起来像取消。
- **正确做法**: 沿每个笛卡尔 A→B/圆弧段按 **约 60mm** 采样求 IK（不是只解 route 起终点，也不逐 10/18mm 点），之后在关节空间按 0.035rad 插值并逐样本做桌面/刚体碰撞和关节累计转角检查；圆弧被挡就按 R430→R500→R580/反向短弧重试，再走高位桥接。只解起终点时 IK 虽落点正确，但 q 直线插值会扫到台面（`stats.smooth_clr` 增加），route 全拒后进入 `target_cands` 50 候选扫描，页面会卡几十秒使 `runtime job phase=pick steps=0` 不动；典型是 `R approachRed [-370,-86.19,167.6]` 从 home 到源盘高位。60mm 采样后该段实测 27ms，离线 R/L 各 5 段总耗时约 1s；实际页面仍须看 `__SRV_TRAJ_HIST` 的 `ms/n/minClr` 与 `stats.cands/ik_calls/route_fail/smooth_clr/smooth_trv/last_fail`。
- **卡住定位（health 未更新时）**: 页面不动、`/space/plan/health.last` 还是上一段成功值（例如 `L pick4`）并不代表当前段成功；用 `sudo -n env PATH="$PATH" py-spy dump --pid <8888 pid> --locals` 抓活跃 HTTP 处理线程，能直接看到 `space_tray_scene_traj.py` 的 `target_cands/try_keys/plan_points` 栈及 `payload` 的 `side/tag/target/colliders`。`sys.gettrace()` 调试放宽到 1800s 后回退扫描会拖很久；先修路线/减少候选，不要等超时。
- **VSCode 断点暂停会耗规划超时**: `arm_traj` 默认 deadline 45s；在 `arm_traj:283` 暂停超过 45s，继续后 `_deadline_ok` 全部 false → 返回失败（且旧失败返回缺 side/tag，health 里为 null）。实现用 `sys.gettrace() is not None` 时把 deadline 放宽到 1800s；断点期间整个 8888 HTTP 线程冻结、页面等待是正常现象，按 F5 继续；不要误判成机械臂/浏览器坏了。
- **失败返回必须带诊断**: `{ok:false, mode:'arm_traj', side, tag, err, stats, colliders, ms}`，`/space/plan/health.last` 记录 `side/tag/err/colliders`；否则只能看到 `ms=45168, side=null, tag=null` 无法定位哪一段。

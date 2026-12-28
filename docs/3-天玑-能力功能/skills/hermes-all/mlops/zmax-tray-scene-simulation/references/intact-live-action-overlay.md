# 场景页 INTACT 预测 action 可视化

## 需求口径
- 用户点「🧠 INTACT 学习」后必须同时看到两件事：模型真加载（`intact_scene_vit_r` / `intent_actor`），以及**模型预测的 action 直接渲染在画面上**——不是只在状态栏写一行数字。
- 渲染分两层，都要：
  1. **3D 画面**：橙色箭头从当前 TCP 指向预测 TCP（`q0+Δq` 经 `tcpOf(q,arm.base)` 正解），橙色球+环标预测 TCP 点；随每拍刷新。
  2. **左上角预测面板**（`#intactHud`）：6 关节 Δq 条形图（青=正/红=负，±0.45rad 限幅标尺，被限幅显示 `raw` 橙色备注）、预测 TCP 坐标与 ΔTCP、模型 `q_target_pred` 及其 TCP、参考 k/wp/phase、总耗时与 flow_ms、是否 OOD、模型名。
- 主界面/主相机/PIP 小窗不能被覆盖；面板 `pointer-events:none`，停止只隐藏 3D 箭头并保留最后预测面板。

## 实现挂点 (tools/space_tray_scene_page.py)
- `_intactVizStep(side,{r,q0,dq6,raw,tcp0})`：在 `_intactStep` 解析出 `rows` 后、执行前调用；算 `qPred=clamp(q0+dq6,±6.5)`，`tcpPred=tcpOf(qPred,arm.base)`，存 `window.__INTACT_VIZ_STATE.last/pred` 并刷新 `#intactHud` innerHTML。
- `_intactVizFrame()`：在 `draw()` 的 `renderer.render(scene,cam)` 之前调用（`typeof _intactVizFrame==='function'` 守卫）；每帧读 `ARMS[side]` 实时 TCP 更新 ArrowHelper 起点/方向/长度与球/环位置。
- 3D 对象惰性创建：`THREE.ArrowHelper` + sphere + torus 放进独立 `Group`，材质 `depthTest:false, transparent:true, renderOrder=999`，保证不被工件/桌面遮住。
- `_intactStopNow()` 先调 `_intactVizStop('stop')`：设 `active=false`、隐藏 3D 组、面板标题加「已停止（保留最后预测）」；再次运行新一拍会重新 `active=true`。
- 状态用 `window.__INTACT_VIZ_STATE` 懒建，不要在 `_intactStep` 之外用 `const` 顶层变量：函数声明会提升但 `const` 有 TDZ，页面初始化早期调用 `draw()` 会炸。
- 取机械臂用 `(typeof ARMS!=='undefined' && ARMS[side])`，不要假设 `window.ARMS` 一定挂在 window 上。

## 陷阱
- 箭头/球坐标是**世界 mm**：`tcpOf` 已把 `arm.base` 加进去，别再重复加基座偏移。
- 显示的是**页面实际将执行的 Δq（限幅后）**；raw 与 clamped 必须分开标（`dq6_clamped`、`dq6_ref_clamped`），否则用户以为模型原始输出就是限幅值。
- 预测 TCP 用 q0+applied dq6 算，模型另有 `q_target_pred`（可能 6 维）时单独显示其 TCP；不要混为一个数。
- 改页面模板只需 `py_compile` + 抽 `<script>` 跑 `node --check` + `curl` 看页面字节数/`intactHud` 关键字；热加载后让用户 Ctrl+Shift+R，不要另开第二个标签（会 passive/抢 teacher）。

---
name: scene-teacher-student-loop
description: Use when 场景页教师→学生分臂在线学习与闭环验收 (双机同步)
version: 1.0.0
author: hermes
license: MIT
metadata:
  hermes:
    tags: [zmax, scene, teacher-student, bc, smolvla, intact]
    related_skills: [zmax-scene-engineering]
---

# 场景页教师-学生在线学习闭环

适用于 Z-MAX 工位场景页 `/space/tray/scene` 的示范采集、分臂 BC、模型在环执行与验收。

## When to Use
- 在场景页录教师示范、触发学生分臂学习、或排查训练/在环演示不动
- 要验收学生是否学会完整多阶段操作（成功率/终点误差），而非只看 loss
- 改场景页/模型权重后，要确认 4060 与 550C 哪一套页面生效、文字标注/航点语义解释

## 流程 (按序)
1. **教师示范**: 页面 `__TEACHER_REC` 采顶视 224 真帧 + 双臂 `q/tcp/grip`，POST `/space/tray/scene/teacher_record` 落 `zmax_data/scene_student/{teacher.jsonl,images/,status.json,train.log}`；教师录制用 `localStorage` `zmax_teacher_limit_v1` / `zmax_teacher_flip_side_v1` 控制段数与侧别。
2. **分臂训练**: 学生触发 `student_learn_scene.py` 后台训练；左臂 SmolVLA 场景头、右臂 INTACT 场景头 (LoRA 需 merge)，左右数据不混。
3. **在环执行**: 演示必须走完整多阶段闭环 `runStudentFullCycle` (`red_L/red_R/flip_L/flip_R`) 而不是 2 步/1 段片段；验收看**成功率 + 终点误差(mm)**，写 `scene_student/full_cycle_eval.json`，不看 loss。
4. **晋级**: 只有「跨 episode 验证提升 + 任务级成功率/终点误差不回退」才覆盖线上权重；否则保留旧权重。
5. **自动策略搜索**: `tools/intact_scene_policy_search.py` 搜 `lr × epochs`，按 episode 留出 val MAE + grip_acc 打分，**只写台账不覆盖线上**；最佳候选仍须过完整闭环任务级验收。

## 无人值守通宵自主学习闭环
- 控制器按轮执行：启动/复用唯一 CDP Chromium → 打开只读源代理的 state 场景页（必须确认 `window.__S`、`window.__START_TEACHER_LOCAL`、窗口 `__TEACHER_REC` 就绪）→ 点「INTACT 学习」→ 等教师 7 盘 `on=true` 跑到 `phase=done/on=false` → 调 `/space/tray/scene/student_learn` 训练（右臂 INTACT + 安全通道轨迹预测头）→ 模型 reload → 每小时用模型预测 action 渲染到图像 → 模型在环操作机器人并检查安全通道 → 不通过则重新加载新页进入下一轮。
- 教师样本必须包含 `corr`（安全通道预测轨迹点/总长/是否截断/进度）、`safety`/`operator` 快照和 `action` 对齐字段；训练脚本支持 `skip_left`（夜间只练右臂）、`train_corridor`（安全通道预测头），但请求体字段对旧 8888 进程必须向后兼容（旧进程会忽略新字段，不会报错）。
- 🔴 **CDP eval 必须使用 `window.*` 句柄**：页面在 module/IIFE 里，`scene/tcpOf/ARMS/resetScene` 直接写会 `ReferenceError`，外层 catch 后看起来像“按钮没反应”；用 `window.__TSC.scene/THREE/renderer/cam`、`window.__DBG.tcpOf/ARMS`、`window.__S`、`window.__ZMAX_CAM_PRESET__`、`window.__VISION_SCAN()`，并用 `window.__S` 是否存在判断页面初始化完成。
- 🔴 **只保留一套控制器 CDP Chromium**：多个 headless 实例（截图/调试复用）会把 CPU/内存打到 load≫1、可用内存低于 3GB，8888 请求超时、源代理 502、页面 scene.json 失败；每轮失败先查 `ss -ltnp` 的 92xx 端口与 `free`，按端口 pid 显式 kill 多余实例，不要 `pkill -f`（会匹配当前命令行）。
- 源代理必须透传 HTTPError；若 `scene.json` 返回 502，页面永远拿不到 `window.__S`，不要把“teacher on=false”误判成教师逻辑坏了。
- 进度以 `loop.log`/`state.json` 的 `[teacher] on=True ...`、`teacher done`、`train done`、`eval ok` 为准；只看到 `page loaded` 或“点击成功”不能算训练完成，必须在 `zmax_data/autolearn/rounds.jsonl` 与 `hourly_eval/` 落盘后才算。
- 截图/PPT live 资产由控制器保存到 `reports/ppt_assets/live/`（现场图、感知框、轨迹规划、实际轨迹、安全通道、女工截断），由独立 watcher 检测到新文件后重建；不要用伪造图或旧快照冒充本轮证据。
- 具体钩子、代理与进程清单见 `references/autonomous-overnight-controller.md`。

## 训练输入与数据口径
- 去泄漏: 左 `state_39` 只用当前 `tcp_a/tcp_a`；右 `z_g=z_t.clone()`，`q_goal=q0`、`grip` 用当前值；未来量只作标签，验证按 episode 留出。
- `_split_rows` 的 val episode 只从 `counts >= 20` 的 episode 选 —— 2 帧片段当验证集会噪声假优。
- 数据量放开: 页面 `max_samples 1500`，训练器 `max_rows = min(2000, max_samples)`，别用旧的 96 硬截断。
- 教师数据要覆盖完整阶段: 完整上料 ep 333 帧 + 完整翻面 ep 387 帧（8 ep 量级）；只录零散片段学不会多阶段。

## 完整闭环执行坑
- 🔴 INTACT 每步必须 `reset_goal:true`；否则 6 关键帧参考周期提前耗尽，报“参考周期已执行完”。
- 🔴 右臂在环每步用 `_studentIkFor` 多初值 (12 seeds) + 迭代，IK 残差阈值 12mm；模型 dq 只有让 TCP 更近才采纳，否则 IK 修正，否则会“已抓取但距槽 31mm 判失败”。
- 左臂 `smolvla_action` 偶发失败加一次重试（等 900ms 后重跑 `runModelLoad`）。
- 删除会覆盖 `red_R` 结果的旧 `runIntactLoad` 冗余分支；完整闭环一次约 411s (4/4 成功, 平均终点误差 ~1.3mm)。

## 模型服务 reload 坑
- `/reset` 在 XPU 上可卡 ~50s，看起来像机器人不动/死机；保存 INTACT 新权重后 `_reload_model` 直接 `sudo -n systemctl restart zmax-intel-intact-model.service`，轮询 unix socket `/status` 等 `loaded && trained`，不要等 `/reset`。
- 模型服务卡死的先兆: `/status` 可能仍报 loaded=true 但 CPU 高且不再响应；重启服务并确认 `loaded=true` 后，再查场景页 `/space/tray/scene/arm_state` 的 `page.ts/busy/action/client` 看 loop 是否推进。
- 550C 上 `systemctl restart + sleep + curl` 复合 SSH 命令易超过工具 timeout；用 `systemctl restart --no-block` 后另一条短命令轮询，或短命令 `ssh -o ConnectTimeout=5`。

## 双机页面不同步 (4060 vs 550C)
- `127.0.0.1:8888` = 4060 本机；`192.168.23.70:8888` = 550C (nginx→8817)。两套各自有页面进程、`scene_student` 数据、权重、模型，不是同一份。
- 改 `tools/space_tray_scene_page.py` 后，运行中的 `zmax-space-8888` 不会自动加载新页面（模块 import 缓存），必须重启本机服务再刷新。
- 验证生效要 `curl .../space/tray/scene | grep` **唯一新代码标记**（如 `labelSprite('右臂 R'` 或 `学生完整闭环`），别用旧页也有的 `右臂 R`（J1–J6 按钮里本来就有）→ 会假绿。

## 计划航点与模块命名 (回答用户“轨迹是谁规划的”)
- 全局 waypoint 由视觉引导给，不是学生模型；执行层再用 IK/模型闭环逼近，所以画面轨迹显得曲折（航点切换/JK 多初值换构型/避障抬高/模型步限幅 + IK 分小步）。
- 6 航点含义（TCP，mm，rpy 固定 `[180,0,0]` 吸盘朝下）: `approach` 源槽上方 +50 → `pick` 下降吸住 → `lift` 抬起 +50 → `over` 目标槽上方 +50 → `place` 下降释放 → `retreat` 抬回安全高度。
- 数值关系: 源模块 z=31 + 吸盘长 86.6 ⇒ pick 117.6，+50 ⇒ approach/lift 167.6；目标槽 z=5 + 86.6 ⇒ place 91.6，+50 ⇒ over/retreat 141.6。
- `mod/load r_R_tab1_11`: `r_` 是 side.lower()（R 侧），**不是**红环；颜色由 `ring` 字段决定；`R_tab1` = 右侧黄色桌面第 1 号方盘，`_11` = 该盘第 11 槽；`mod/load` = 直入上料（不翻转）。相邻 `_10` 是同一盘下一槽，计划按行一件一件执行。

## 场景文字标注 (字体与坐标轴一致)
- 用 CanvasTexture + THREE.Sprite 画臂标签，字体参数照坐标轴: 86px bold、canvas 高 128、`sizeAttenuation:false`、sprite 高 0.020、宽度按画布比例；`depthTest:false`、高 renderOrder 防遮挡。
- 推荐位置: `右臂 R` 蓝 `#1d4ed8` 放在 R base `y-150, z+120`；`左臂 L` 红 `#b91c1c` 放在 L base `y+150, z+120`；先确认 `ARMS.R/L` 已 build 再加 sprite。

# /space/skill 技能服务与 precision 归位

## 何时用
- 用户问「space 路径下的 skill 呢」或要求把落槽精准层 precision 从 plan 移成独立技能服务。
- 新建 `/space/skill/*` 技能服务，或给 task_plan 每步的 precision 块补 skill 口径。

## 分层口径（先定，再写代码）
- `space/tray/scene` 场景执行链管动作播放；`/space/manifold` 11D 只做安全通道 (approach/over/retreat)。
- `precision` 是 skill 层（落槽精准 SE(3)+yaw），不是 plan；plan 只拆任务/生成航点并引用技能策略。
- 路由：`/space/skill` 页面，`GET/POST /space/skill/precision` 为规范接口；旧 `/space/plan/precision` 保留为兼容别名；`/space/skill.json` 技能清单，`/space/skill/health` 健康。

## 落地文件
- 新服务：`tools/space_skill_service.py`（页面 PAGE + `skills_payload()/health()/precision_api()/from_qs()`）。
- 路由挂 `tools/space_server.py`：GET 页面/清单/health/precision、POST precision；都放在 `/space/plan` 路由前，避免被前缀吃掉。
- 清单登记 `tools/space_index_page.py::ITEMS` 新增 key `skill`；`/space/skill.json` 是资源巡检要检查的 JSON。
- **不要复制 precision 算法**：`space_skill_service.precision_api(payload)` 调 `space_plan_service.precision_api(payload)`，仅覆写 `service_path="/space/skill/precision"`、`legacy_path`、`skill="precision"`、`skill_layer="skill"`，并把嵌套 precision 块补 `skill/service_path`。
- `tools/space_place_precision.py::precision_block()` 同时写 `skill:"precision"` 与 `service_path:"/space/skill/precision"`；`space_plan_service.health()` 增加 `skill_precision` 指针。

## 验证清单
1. `py_compile` 所有改动模块 + `node --check` 页面 JS；`systemctl restart zmax-space-8888`。
2. `GET /space/skill` 200、`GET /space/skill.json` 返回 n=1 且含 `service_path=/space/skill/precision`、`GET /space/skill/health` 200。
3. `GET /space/skill/precision?simulate=1` 返回 `ok=true, converged=true, service_path=/space/skill/precision, skill=precision`（实测 7 拍）；POST `{"simulate":1}` 同样收敛。
4. 旧 `GET /space/plan/precision?simulate=1` 仍 200 且收敛（兼容别名）。
5. `GET /space/plan/task_plan?...` 的结构是 `sides[0].steps[0].precision`（不是顶层 `steps`），确认其中 `skill=precision, service_path=/space/skill/precision`。
6. 浏览器打开 `/space/skill`，点「运行 precision 收敛测试」看到 JSON；console 无错误。
7. `python3 tools/space_resource_scan.py` 看 pages_ok、issues=0；新服务模块名若是 `*_service.py` 不算进 `*_page.py` 的 page_modules 统计，但页面巡检 pages_ok 会覆盖它。

## Pitfalls
- 不要在 `/space/plan/precision` 继续加新 skill 功能；新能力只加 `/space/skill/*`，旧路径只做转发/兼容。
- 返回里的 `service_path` 必须是新 skill 路径；否则页面上仍显示旧 plan 口径，用户会追问「怎么还是 plan」。
- 页面文案不要出现「说人话版」这类元词；技能卡片直接列公差/σ/每拍限幅/硬闸/调用与真源即可。
- 新路由的 `/space/{key}.json` 必须通；`space_index_page.ITEMS` 与 `space_server` 路由要同时改，否则资源巡检 404/缺项。
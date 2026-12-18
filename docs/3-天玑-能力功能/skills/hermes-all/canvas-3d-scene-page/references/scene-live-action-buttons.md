# 工位场景页的在线动作按钮（自动调度 / 换盘 / 命令归属）

适用：像 `/space/tray/scene` 这种浏览器内 Three.js 工位场景，页面按钮要调后端服务或搬盘，且有多个标签页同时开着。

## 1. 「自动调度」按钮：调整任务服务，不开新页

用户说「把状态空间按钮改成自动调度，用于调用整个任务自动调度的服务，而不是打开状态空间」时：

- **不要 `window.open('/space/state-space')`**。按钮直接 `POST /space/skill/orchestrate`：
  ```js
  fetch('/space/skill/orchestrate',{method:'POST',headers:{'content-type':'application/json'},
    body:JSON.stringify({task:'auto',limit:1})})
  ```
  由状态空间 VEH.5.522 总调度经 VEH.5.271 动作执行器下发 `cmd` 给**当前场景页**执行 视觉引导→上料→上料翻面。场景页必须保持在线，否则没有执行端。
- 点击后轮询 `GET /space/skill/orchestrate`（`running:false` 才结束），按钮显示 `调度中 n/3`，底部状态显示当前阶段；结束显示 `run_id / ms / 各 stage ok+ms+done`，恢复按钮。
- 阶段对象在运行中 `ok` 是 `null`（不是 `false`）：进度文案要写 `ok===true?' ✓':ok===false?' ✗':' …'`，否则运行中的阶段会被误显示成失败。
- 监听器在页面初始化后段才绑定：`browser_navigate` 刚返回的快照已经有按钮，但立刻点可能还没绑 `onclick`，点了没反应。测试前先 `browser_console` 确认 `typeof btn.onclick==='function'` 或等一拍再点。

## 2. 多标签页：只有可见页能拥有场景指令

场景命令走轮询，服务端用「最近心跳的 `client`」作为唯一指令归属。问题：旧的/后台的工位页标签会继续心跳（而且可能停在 `busy=true` 的旧状态），把新指令抢走，导致新页面收到 `scene busy: 动作进行中` 或干脆收不到命令。

- 页面心跳 body 必须加 `visible: document.visibilityState !== 'hidden'`。
- 服务端 `set_page_state()` 在 `client` 校验之后丢弃 `payload.get('visible') is not True` 的心跳（旧版页面没有该字段也丢弃）：不更新 `_STATE['client']/page/page_t`，也不覆盖 `page_connected` 判定。
- 还要处理服务重启后 `since` 大于新 `seq`：`cmd.json` 响应带 `seq`，页面发现 `j.seq < LAST.id` 时把 `LAST.id` 归零重新接收；否则重启后页面永远收不到新指令。
- 验证：新页面 `visible:'visible'` 时 `GET /space/tray/scene/cmd.json` 的 `page_connected` 为真；点击按钮后 `GET /space/tray/scene`/orchestrate 的 stage 能推进，不被旧标签的 `action`/`busy` 污染。

## 3. 换盘（后灰桌 ←→ 三层架子车）：只飞入飞出

用户口径：后灰桌某只红/绿拉环方盘空了 → 从两边对应颜色的三层架子车顶层取一只同色满盘飞到灰桌原盘位；空盘飞到该架子车中层；只飞入飞出，不用机械臂，不考虑碰撞。

### 3.1 盘/件模型与判定

- 灰桌盘位真源是 `D.pan.stack_pos` 里 `on==='table_gray'` 的 4 个固定槽位：红 `GR_tab0/1`（y=50/450）、绿 `G_tab0/1`（y=-297.5/797.5）。槽位不变，**不要把 `id` 当位置或颜色真源**：换过一次后槽位上的盘 id 可能是从架子车飞来的 `YL_rack0l7`。
- 找槽位上「当前是什么盘」按 `PANBY_ID` 里盘组的当前世界坐标就近匹配（容差约 50mm）。颜色由槽位 `stack_pos.ring`（或 `GR_` 前缀）决定。
- 空盘判据：盘周围 `|dx|<=165, |dy|<=165, |z-(pan.z+11)|<=6` 内**可见**模块组数为 0；满盘为 12。已经上料的件被 `scene.attach` 到别处，不再计入；模拟空盘测试可把该足迹内模块组 `visible=false`。
- 模块是 pan 的子物体（`mountTo`）；移动 pan group 即可连件带走；`flyMoves` 对已经是盘内子物体的件会跳过二次搬；`dz:11`、`hw:[128,140]`、`tol:6` 是盘内件的匹配参数（盘叠层 z 每 40mm 一层，别把上下层一起匹配走）。

### 3.2 左右侧与架子车对应

- 红色车：`D.racks_front['YR']`（近端 y=-1325，对应灰桌右侧 y<250 的红盘）、`D.racks_front['YL']`（远端 y=+1825，对应灰桌左侧 y>=250 的红盘）。
- 绿色车：`D.racks['R']`（y=-825）、`D.racks['L']`（y=+1325），同侧对应。
- 每台架子车顶层：`z>=-5` 范围内的盘，同 y 行 `|y-ry|<=140`，x 在 `|x-rx|<=320`；只取盘上可见件数 >=12 的满盘；按 z 降序选最高一摞的顶盘。
- 中层空盘垛：`levels_z[1]`（=-315）作层板面，盘中心 `MIDZ = levels_z[1]+40/2 = -295`，再按同列已有 `z<0` 盘数 `nMid` 叠 `+40*nMid`，上限 7 层；空盘放到被取满盘**同一 x 列**的中层。
- 动作用两次 `flyMoves`：先所有空盘→中层（约 1.1s），再所有满盘→灰桌槽位（约 1.3s）；`reindexMods()`，`PANS_MOVED=true; PLAN_RUN=null`，`refreshCnt()`。

### 3.3 换盘后上料找不到新满盘（必踩）

- `② 上料` 的 `_redSrcSlots()` / `⑦ 上料翻面` 的 `_flipSrcSlots()` 不能再按 `D.pan.mods` 里静态 `m.pan_xyz` 或 `m.k` 过滤：换来的满盘 id 变了（如 `YL_rack0l7`），其模块元数据还写着架子车原坐标，会得到 0 个源件或把旧顺序当槽序。
- 正确：只按 `m.ring` 取同色模块记录，查 `MODBY_ID[m.id]` 后**按实际世界位置**判断：`|x+660|<=25`、`|y-cfg.y0|<=175`、`12<=z<=75`、可见；再按实际 `xyz[1]` 排序。这样刚换来的满盘能被后续 ②/⑦ 当班识别。
- 换盘测试：先 `window.__GRAYHM()` / `graySwapPlan()` 检查 `empty/full`（空盘目标中层坐标、满盘目标槽位）；点击 ③ 后读 `window.__P()`（pans 位置）和 `window.__GRAYHM()` 再确认不再有空盘；随后 `__runRedLoad({limit:1})`（应 R1/L4 或按当前配置）与 `__runFlipLoad({limit:1})`（应 R1/L1）验证新盘能被上料。

### 3.4 刷新与状态

- 场景页 JS 是服务端 Python 字符串生成的，改前后要 `py_compile` → `systemctl restart zmax-space-8888` → `?swap=N` 强刷；直接 F5 可以加载新 JS，但**会复位浏览器内场景**（满盘恢复），刚演示出来的空盘状态会丢。交付时要说明：先 ② 上料取空再点 ③ 换盘，或用户当前页不刷新就还是旧按钮逻辑。

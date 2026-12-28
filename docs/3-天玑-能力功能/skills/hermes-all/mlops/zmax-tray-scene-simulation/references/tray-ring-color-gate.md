# tray 拉环混色门 (trayActiveRing) 与 7 盘混合流程排障

## 门在哪
- `trayActiveRing()`：对 tray 槽位逐槽命中 (`|dx|<9 & |dy|<9 & |dz|<7`)，用 `moduleRingOf(m)` 取 `userData.ring`（缺省扫子 mesh 色 hex `e5484d/2ee05f/f2c31a`），超过 1 色即返 `'mixed'`。
- `runAltPiece(kind)` 开头预检 `_tr==='mixed'` → 直接 `statEl` 报「当前 tray 混有不同拉环件 → 先清零或换盘, 再上料」并 `return false`。融合流程第 7 盘 (yellow) 卡死点就在这里。

## 根因/必查三处
1. **取件不按颜色过滤** → `_visionPanSrc(side, ring, cfg)` 原来只按「YOLO 检测槽位 → 22mm 内最近 modMesh」匹配，不检查该 mesh 的 ring。异色件只要落在灰桌盘位附近就会被当黄件夹进盘里，tray 变 mixed。修法：候选 mesh 必须 `moduleRingOf(m)===ring`，不匹配就 `continue`（别改用另一个槽位的件）。
2. **空槽只看视觉占用** → `_redSrcSlots` 用 `VISION_RESULT.occ[side].mask` 选空槽；前视 ringF 排间遮挡会漏检后排（几何 18 件时 YOLO 只报 12 件），会往已占槽位叠放。修法：`_maskOcc = visionMask | trayOccupancy()[side].mask`（几何兜底），只认两边都空的槽。
3. **runtime 归因错** → `space_scene_runtime.py` 里 `alt_piece` 返回 false 一律按「无可取件」走 `prepare_yellow` 重试（最多 4 次，白倒腾 4 盘黄料）。修法：错误文本含「混有不同拉环」直接 raise，不再重试；把 snapshot 的 `tray_ring_counts / tray_ring_off / mixed_eject` 打进 fusion_records。

## mixed 自救（自我修复）
- `runAltPiece` 预检 mixed 时调用 `_ejectWrongRing(kind)`：把 tray 槽里 `ring!==kind` 的件退回 `userData.home`（原件位，不丢件；无 home 则 `visible=false`），`window.__MIXED_EJECT` 记录，再重算 `trayActiveRing()`；仍 mixed 才 return false。
- 防循环：`_visionPanSrc` 的同色过滤天然防止退回源盘的异色件被再次当成本色件取走。

## 现场取证（只读）
- `GET /space/state-space/runtime` → `job{job_id,phase,error,trays_done,steps,kind,log[],fusion_records[],fusion_stats}`、`last_cmd.result{action:'scene_state'}`。
- `zmax_data/state_space_fusion.jsonl` 是完整历史（含 `yolo{busyR,busyL,occMaskR,nBox,nPan,nTray,srcR,srcL}`、`tray_after`、`rule_ok`、`elapsed_ms`）；`zmax_data/ss_live/yolo_last_boxes.json` 是最近一次 YOLO 3D 框。
- `POST /space/state-space/runtime/action {action:'scene_state'}` 只读取当前 tray_busy/tray_ring（用户 teacher 页会执行，不刷新页面、不抢角色）。
- 场景真源分两套：`/space/tray/scene_marvin/scene.json`（marvin_robot：3×10 tray、灰桌中间两盘 GR_tab0/1、黄摞 = R 车 group0 8 盘×12 黄环+散热片）vs `/space/tray/scene/scene.json`（标准场景，无黄件）。查黄色源盘要用 marvin 版。
- 用户 Chromium 没开调试端口、浏览器工具是另一个 about:blank 浏览器 → 读不到他页面里活的 JS 状态；不要为此导航/刷新他的标签页。

## 改完后的生效口径
- 页面改动只对新加载的页面生效（模板热加载 = 下次 reload）。**修 JS 必须让用户 Ctrl+Shift+R 刷新场景页**；刷新会重置场景，7 盘流程要从头重跑（不要在运行中途改页面）。
- runtime `.py` 改动要重启 `zmax-space-8888` 才生效；不自重启（用户点名才重启），靠页面侧自救先绕开失败分支。
- JS 语法自检：从 `tools/space_tray_scene_page.py` 用正则抽 `<script>...</script>` 写 .mjs 后 `node --check`（两段：1213/728960 字符），再 `python3 -m py_compile tools/space_scene_runtime.py`。
- 改完 commit 到 main（`git add tools/space_tray_scene_page.py tools/space_scene_runtime.py`）。

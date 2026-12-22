# `/space/tray/scene` 双臂缺失 / 跨机部署

- 前端只有在 `scene.json` 的 `arms.ok` 为 true 且 `arms.arms` 含 `R/L` 时才创建双臂。
  `space_tray_scene_page.arm_joints()` 默认读 `zmax_data/ss_live/ar_mj_q.json`（8797 场景推的关节角）。
- 新主机（如 550C）只同步代码、没同步 `zmax_data/ss_live` 时该文件不存在 ⇒ `scene.json.arms.ok=false`，
  `ik.json` 也因缺 `arms` 报 KeyError，页面表现就是“没有机器人手臂”。代码同步不会带 `zmax_data`，别只对比 tools/src 的 checksum。
- 修法：`arm_joints()` 读不到 `ar_mj_q.json` 时退避到 `zmax_data/space_tray_scene_home.json` 的已保存 R/L 待机位，
  再退 `HOME_Q_DEG`，返回 `ok:true, fallback:true, src:"home_pose_fallback"` 并填好 `arms.R/L`（标注为待机位，不伪装成实时关节角）；
  同时把 `space_tray_scene_home.json` 同步到新主机。
- 验收：`/space/tray/scene/scene.json` 中 `arms.ok=true` 且 `arms.arms.R/L` 有 `q_deg`、`/space/tray/scene/ik.json` 的 `ok=true`、
  浏览器确实看见双臂。别只看 HTTP 200。

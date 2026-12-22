# 8797 AR 场景：实时右臂、跨机访问与 /tray 双臂回退

## 1. 判断 `/ar` 显示的右臂是不是真机实时

- `/api/tcp` 的 `joints` 是右臂关节角（弧度），源头是 `zmax_data/rokae_sdk/tcp_out/latest.json`，`src=rokae_xcoresdk/endInRef (direct, no DDS)`；活跃时约 50Hz 落盘，页面跟随循环约 100ms 拉一次。
- 判活命令：
  ```bash
  curl -s http://127.0.0.1:8797/api/tcp | python3 -m json.tool | head -40
  # 看 ok=true, stale=false, age_s<1, src=rokae_xcoresdk/endInRef, joints 6 项
  ```
- 页面有三层臂：`🦾 右臂_真机`（来自 `/api/tcp`，真实反馈）、`🦾 右臂_仿真`（紫色，来自仿真段表/规划，只有点「跟随真机」或仿真回放才跟）、`🤖 左臂`（仿真）。要让操作员只看到真机姿态，保留 `右臂_真机` 开启，把仿真/左臂按钮关掉，避免两层重叠误判。
- `/api/sim_bones` 来自 `127.0.0.1:8802/bones.json`（仿真骨骼），和 `/api/tcp` 的机器人真值不是同一条路；别拿它证明真机同步。

## 2. 550C 怎么访问 AR 场景（实时同步机器人）

- 从 550C/Intel 浏览器直接打开工位机的实时页：`http://<工位机guestIP>:8797/ar`（本网络实测为 `10.163.148.97:8797/ar`）。
  - 内网 curl 验证：`/ar` 200（约 635KB）、`/api/tcp` 200、`/snap/arm.jpg` 200、`http://<工位机IP>:8802/bones.json` 200；页面用 `location.hostname` 拼 8802 的请求，所以远端浏览器会自动访问工位机的 8802，不会打 127.0.0.1。
  - 这样访问不需要把数据搬到 550C：8797 服务在工位机上直读 Orin 位姿和臂上相机，页面天然实时同步机器人。
- 🔴 **别用 550C 自己的 8797**：550C 上也有 `zmax-traj-ar.service` 跑 `tcp_ar_server.py`，但它可能读的是旧的 local `latest.json`、连不到 Orin 桥（`/api/tcp` 可能 `stale=true, age_s` 六位数）、`/api/ar/mode` 还可能因 `exec_switches.json` 缺失报错；它的页面能打开不等于实时。先看 `/api/tcp` 的 `stale/age_s/src` 再决定入口。
- 若用户坚持要 Intel IP 入口，可另开反代/专用端口指向工位机 8797；不要直接停掉 550C 现有 8797 unit（可能被 3DGS/轨迹功能依赖），也不要把 550C 旧副本当成实时副本。

## 3. 550C `/space/tray/scene` 没有双臂：ar_mj_q.json 缺文件回退

- 症状：550C `scene.json` 里 `arms.ok=false`，`/space/tray/scene/ik.json` 报 `'arms'` KeyError，前端不画双臂；本机有旧 `zmax_data/ss_live/ar_mj_q.json` 所以页面正常。
- 修复：在 `tools/space_tray_scene_page.py` 的 `arm_joints()` 读 `ar_mj_q.json` 失败时回退到已存待机位 `space_tray_scene_home.json` / `HOME_Q_DEG`，返回 `{"ok": true, "fallback": true, "src": "home_pose_fallback", "arms": {"R":..., "L":...}}`（必须带 `arms` 键，ik 路由依赖它）；这是显示回退，要明确标 `fallback`，不要伪装成实时关节角。
- 同时把工位机的 `zmax_data/space_tray_scene_home.json` 同步到 550C 的 `zmax_550c/zmax_data/`，这样左右臂是不同待机姿态而不是两份 HOME_Q_DEG。
- 验收：`curl -s http://<550C>:8817/space/tray/scene/scene.json` 看 `arms.ok=true`、`arms.arms.R/L` 齐全；`ik.json` 看 `ok=true, sides=2`；浏览器打开 550C 8888 场景页看到双臂。若只改数据文件，注意 550C 8817 服务要读到新文件；若给代码加回退，要同步 `space_tray_scene_page.py` 并重启 8817。

# 把本机模型服务卸到 Intel XPU 主机（保留原机页面与编排）

适用：需要把 YOLO/SmolVLA/INTACT 等模型从原机（如 4060 CUDA）迁到另一台 Intel XPU 主机，同时原机页面、状态空间 hook 与产线不动；或把 `/space/tray/scene` 这类页面服务做成双机互不干扰的独立副本。

## 1. 目标机进程与网关

- 目标机建独立代码/权重根（如 `/home/intel/zmax_models/`），每个模型一个 HTTP 服务：YOLO 8891、SmolVLA 8892、INTACT 8893；再加一个聚合网关 8890（`/health` 汇总三服务状态，按路径转发）。
- 原机只改入口开关：`ZMAX_INPROC_MODELS=0` + `ZMAX_MODEL_REMOTE=http://<xpuhost>:8890`。模型状态接口路径保持不变，后端改远端。
- 🔴 `ZMAX_MODEL_REMOTE` 必须写目标机的**固定有线 IP**，不要写 WiFi DHCP 地址：本机网段一变 `10.163.x` 会超时，表现为 `/space/model/yolo.json` 返回 `ok=false ... TimeoutError`，而 `/space/dataspace` 的 `ds.scene.perception` 跟着变空/陈旧（`yolo_last_boxes.json n=0`），很容易误判成感知服务坏了。原机该配置在 systemd drop-in（如 `zz-models-intel.conf`）：备份 → 改 `ZMAX_MODEL_REMOTE=http://192.168.23.70:8890` → `daemon-reload` + restart 承载服务 → 回读目标网关 `/health` 与 `/space/model/yolo.json` 的 `ok=true, device=xpu`。感知 topic 的回填与验收见 `space-blueprint-pages` 的 `references/unified-dataspace-bus.md`。
- 目标机装 systemd 四单元（三模型 + 网关），`Restart=always`；验收必须看网关 `/health` 三服务全部 `loaded=true, device=xpu`，并用真实推理输入验证一次，不能只看端口 200。原机再用 `nvidia-smi` 确认模型显存已释放，并回读 hooks 全部 ok。

## 2. Python / XPU 环境坑

- 目标机可能有多个 venv，先分别跑 `torch.xpu.is_available()` 和一次 `conv2d` 冒烟；只验证 `is_available=True` 不够。
- 实测某 Intel 主机 `venv550c` 的 `torch 2.14.1+xpu` 在 `conv2d` 报 `RuntimeError level_zero backend failed with error: 44 (UR_RESULT_ERROR_UNSUPPORTED_FEATURE)`（CPU 正常），而 `gsxpu-venv` 的 `torch 2.10.0+xpu` 正常。遇到 XPU 模型启动或首帧失败，先换已验证能跑 `conv2d` 的 venv，再查模型代码。
- XPU 适配：模型预处理均值/统计张量显式 `.to(device)`；`torch.isfinite` 检查先 `.detach().to('cpu')` 再归约（XPU 不支持该算子直接用）；缺 matplotlib/scipy/imageio 等包时先 `pip install --target <pylibs> --no-deps` 再补齐轻量依赖。
- HuggingFace 权重用 `HF_HUB_OFFLINE=1` + `TRANSFORMERS_OFFLINE=1`。rsync HF snapshot 目录常只搬了软链接（0 字节）——要搬 `blobs/` 真文件，并校验字节数。

## 3. 页面/场景服务独立副本

要满足“原机地址看原机、另一台地址看另一台、互不干扰”：
- 目标机跑完整 `space_server.py`（如 8817）并自带同版本索引；nginx 的 `/space/*` 全部指向本机后端，删掉指向原机的反代 location。
- 原机上模型 hook 改远端时，目标机场景服务用本机网关（`ZMAX_MODEL_REMOTE=http://127.0.0.1:8890`）并设置 `ZMAX_INTEL_HOST`。
- 验收做同路径对拍（状态码 + 字节数）、浏览器检查资源 host 仅为目标机、无跨机请求、无 JS 报错；模型路由实测返回 `boxes_3d`/action。

## 4. 场景页“没有机器人手臂”排查

先查数据产物而不是先改渲染：
- `GET /space/tray/scene/scene.json` 看 `arms.ok` 与 R/L 关节；`GET /space/tray/scene/ik.json` 报 `'arms'` 通常同源。
- 常见根因：新主机缺 `zmax_data/ss_live/ar_mj_q.json`（以及保存的 `zmax_data/space_tray_scene_home.json`），`arm_joints()` 返回 `ok:false`，前端就不创建臂模型。
- 修法两层：① 数据侧同步保存的待机位配置；② 代码侧缺文件时用 `load_home_pose()`/`HOME_Q_DEG` 生成 R/L 几何，响应明确 `ok:true, fallback:true, src/pose`，不伪装成实时关节数据。
- 验收：`scene.json` `arms.ok=true`、`ik.json` `ok=true` 且 sides 齐全；浏览器点击视图按钮后查看 `window.__EE4L.ee4=true` 并截图确认双臂真的画出。WebGL 截图可能空白，先点一次轴/透视按钮或等 rAF 再截。

## 5. 版本与同步收尾

- 版本号以仓库 `VERSION.md` 为准；部署完成后同步目标机 `VERSION.md`/`VERSION.txt` 并回读 commit 摘要一致。
- 后续修一文件也要同步到目标机对应目录、重启目标机 unit，再回读业务证据（scene/ik/health），并在目标机 `VERSION.txt` 更新 commit。

# 单 PID 托管多个模型服务（8888）

已验证形态：一个 `space_server.py` PID 同时监听 TCP `8888` 与三个 unix socket（YOLO / SmolVLA / INTACT）。

## 结构

- `inproc_model_host.py`：用 importlib 以唯一模块名 import 三个 `*_model_service.py`，各自 `_UnixHTTPServer(sock, H)` 起 daemon 线程；接口路径不改。
- `space_server.py`：`ZMAX_INPROC_MODELS=1` 时调用 host；`SVC` 映射支持 `ZMAX_MODEL_SOCK_DIR` 便于旁路测试。
- warmup 后台串行（YOLO→SmolVLA→INTACT）；进程先 bind，页面先可用；状态轮询到 loaded=true。
- 参考量级：三模型全加载 RSS≈2GB、GPU≈1.45GB（YOLO CPU），warmup 20–30s；`run_hooked` 18 节点≈5s。

## 切换命令

```bash
# 备份
sudo cp /etc/systemd/system/zmax-space-8888.service zmax_data/zmax-space-8888.service.bak_<stamp>
# 旧模型 unit 成对 stop+disable
sudo systemctl stop zmax-yolo-model zmax-smolvla-model zmax-intact-model
sudo systemctl disable zmax-yolo-model zmax-smolvla-model zmax-intact-model
# daemon-reload 后重启统一进程（ExecStart 用 gui-venv311/bin/python）
sudo systemctl daemon-reload && sudo systemctl restart zmax-space-8888
```

unit 必须补的 env：`ZMAX_INPROC_MODELS=1`、`HF_HOME=.../zmax_data/hf`、`STABLEWM_HOME=.../stable-wm-cache`、`INTACT_POLICY=intact_l4_current`、`INTACT_TASK=optical_insert`、`INTACT_RUNTIME=root`、`INTACT_DEVICE=cuda`、`SMOLVLA_DEVICE=cuda`、`YOLO_DEVICE=cpu`、`PYTHONPATH=.../src:.../tools`。

## 验收

```bash
systemctl show -p MainPID -p MemoryCurrent zmax-space-8888
ss -ltnp | grep ':8888'
ss -xlpn | grep -E 'intact_model.sock|smolvla_model.sock|yolo_model.sock'
curl -s http://127.0.0.1:8888/space/model/api/yolo/status
curl -s http://127.0.0.1:8888/space/model/api/smolvla/status
curl -s http://127.0.0.1:8888/space/model/api/intact/status
curl -s -X POST http://127.0.0.1:8888/space/state-space/run_hooked -H 'Content-Type: application/json' -d '{}'
```

同 PID 判据：`ss -ltnp` 的 8888 属主 PID 与 `ss -xlpn` 三个 socket 的 users PID 相同。

## 坑

1. 旧进程占着 unix socket 时新进程 bind 失败/怪象 → 先停旧，启动时 unlink 残留 socket。
2. INTACT 加载改 cwd → warmup 后恢复 cwd，再测一次 `/chain/flow`。
3. 只 kill 外层 shell 可能留子进程占备用端口 → 按 `ss -ltnp` 的 listener PID 清理。
4. 只写「同进程」不够：如实说明模型调用仍走 localhost/unix socket loopback；任一模型 OOM/segfault 会带走主服务。
5. 回滚顺序：`systemctl stop <统一unit>` → 恢复旧 unit/daemon-reload → `enable --now` 旧模型 unit → `start <旧主服务>`；先启用旧服务会和统一进程抢 socket。

## 同一个模型只留一个实例（单进程内合并重复权重）

用户要求“YOLO2D/YOLO3D 都进同一个进程，就是一个 YOLO”时，同进程还不够：要确认没有两个模型服务/两份权重各自加载。

- 在一个 `*_model_service.py` 里若存在旧旁路权重（如 `yolo_peg_live.pt`）与场景专用权重（如 `yolo_tray_mod3d_pose.pt`），只保留场景真正在用的那份，写成模块级惰性单例 `scene_vision()`，供 `/space/model/yolo` 和 `/space/tray/scene/yolo_vision` 共同调用。
- 场景路由禁止再探测 `127.0.0.1:8899/infer` 或 `subprocess` 起批处理脚本；同进程直调，响应带 `engine=inproc-yolo3d`。
- 验收三样：`ss -xlpn` 三个 socket 属于同一 MainPID；两路由读同一模型（同组 box 数量/类别/conf）；单位请求耗时从“每请求起进程重载”的数秒降到数百毫秒。
- 旧权重文件可留在仓库给未迁独立脚本，但不得被 8888 进程 import；汇报里说清“8888 场景链只剩一个 YOLO”。

## 回调型 /infer 队列 vs fresh encode

把模型接进页面/场景时，服务里常有两种调用口径：

- `/infer`：吃动作队列，队列里可能是上一帧残留或空的；不会强制用当前图重跑 VLM/ViT。
- `_stage_encode` + `_stage_policy`：同一次请求里 image → VLM 编码 → 动作头，响应带 `used_queue:false`、`embeds_shape`、`encode_ms/head_ms`。

要求“模型看到这一帧/这帧图像”时必须走 fresh encode，不能拿 `/infer` 的队列结果冒充当帧证据；页面驱动动作后再从页面状态回读 TCP/关节作为下游证据。场景代理状态（如 `scene_proxy_39d`）与权重域（metaworld_sawyer）要在桥 docstring 与汇报里写明，不能宣称任务精度。

## warmup 竞态、显式 float32 与 BrokenPipe 噪声

- 进程内 warmup 由后台线程串行跑（`_ST['loading']=True`）。HTTP 请求线程见 `loaded=false` 时若直接调 `_warmup()` 会并发双载，可能让首个请求失败。调用方固定等待：`loading=true` 时每 0.5s 轮询到 `loaded`；只有 `loading=false && loaded=false` 才启动一次 `_warmup()`。
- `smolvla_model_service._warmup()` 加载后执行 `pol.model.action_model.float()`：动作头 ckpt 张量（safetensors）是 F32，而加载路径的 dtype/autocast 可能把它留在 bf16，`predict_action` 喂 float32 actions 时 `layer1` 报 `mat1/mat2 dtype mismatch`。转回 F32 不改权重数值，也避免“偶发成功、重启后失败”的假象。
- **GoalDiT / DiT 采样同样必须显式 float32**：`SceneDiTHead.sample()` 里 `torch.randn`/`torch.full` 不写 dtype 会继承全局默认 dtype；若前面某模型把默认 dtype 改成 bf16，权重是 F32 而 `x`/`t` 是 BF16，就会报 `mat1 and mat2 must have the same dtype, but got BFloat16 and Float`。修法：权重加载后 `m.float()`；`c_t = ...to(device, dtype=torch.float32)`；`sample` 的 `x`/`t` 显式 `dtype=torch.float32`。回归测试把 `torch.set_default_dtype(torch.bfloat16)` 设上再跑 `sample()`，能返回 `torch.float32` 且不报错。
- **统一服务里单轮模型失败不能让循环退出**：`--loop`/自动循环应记录失败、sleep 后继续下一轮；页面暂时离线等待重连，只有 Ctrl-C/Shift+F5 才停止，否则一次 `dit_flow_veh_5_348` 失败会把内嵌 8888 一起带走。
- **BrokenPipeError 堆栈是客户端先断**：页面刷新/轮询取消时 `http.server` 的 `parse_request → send_error` 写已关闭 socket 会抛 `BrokenPipeError`。服务器类覆写 `handle_error()`，过滤 `BrokenPipeError` / `ConnectionResetError` / `ConnectionAbortedError`，保留其它异常；这是连接层噪声，不是模型失败。
- 验收：`GET /space/model/api/smolvla/status` 为 `loaded=true`；fresh 请求响应带 `used_queue:false`、`embeds_shape`、`encode_ms/head_ms`、`action`，且 `action_model` 参数 dtype 为 float32。

## 自动调度把所有模型并入同一条链

- `auto` 序列顺序：`vision(YOLO) → models → red → green`。`vision` 先把本帧写入缓存（如 `scene_vision_frames.json`），`models` 紧跟其后消费该帧；模型阶段放到 `vision` 之前会拿到旧帧。
- `models` 阶段通过本机 loopback 调模型 API：先 `POST /space/model/api/intact/warmup`，再按序调 INTACT `/chain/encode|latent|intent|lora|manifold`、DiT `/chain/flow`、SmolVLA fresh 桥；记录每个调用的 ms/形状/输出到 `reports/models_stage_last.json`。任一模型失败让 `models` 阶段 `ok=false` 并中止 auto，不能静默跳过。
- 回归口径：新增模型阶段后必须同时回读原有 red/green 结果的件数（单吸盘 R1、4 吸盘 L4、翻转 R1/L1），实测预热后模型 phase 约 1.6s、整轮 21.6s（旧 19.9s）。模型输出是证据与目标 TCP，自动摆盘仍由 YOLO→规划→IK 执行；汇报要说明 DiT/SmolVLA 用本帧图而部分 INTACT 链节点仍读既有输入 npz，不能笼统宣称所有模型实时驱动。

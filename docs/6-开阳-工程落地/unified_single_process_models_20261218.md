# 单进程统一模型 + 状态空间 (8888) — 2026-12-18

## 结论
YOLO / SmolVLA / INTACT(+流形/DiT) 与状态空间页面/hook 现都在 **同一个进程 `zmax-space-8888`** 内运行。
实测 PID 2009940 同时监听:
- TCP `0.0.0.0:8888` (页面 + `/space/state-space/*` + `/space/model/api/*`)
- unix `/home/ubuntu/zmax/zmax_data/run/{yolo,smolvla,intact}_model.sock`

## 架构
- 进程入口仍是 `tools/space_server.py`，由 systemd 用 `gui-venv311/bin/python` 启动，环境变量 `ZMAX_INPROC_MODELS=1`。
- `tools/inproc_model_host.py` 在当进程内加载并启动三个模型服务的 `_UnixHTTPServer` 线程（复用各自原有 handler，不改接口），后台顺序 warmup: YOLO(CPU) → SmolVLA(CUDA) → INTACT(CUDA)，warmup 后恢复 cwd 防止 INTACT `os.chdir(external/INTACT-JEPA)` 影响页面。
- 状态空间 hook 仍通过本地 unix socket/HTTP 访问模型服务，但物理上都在同一个 PID 中；`POST /space/state-space/run_hooked` 实测 18 节点全 ok，~5.0s。
- 旧的独立模型服务已停止并 disable：`zmax-yolo-model`、`zmax-smolvla-model`、`zmax-intact-model`；socket 文件由 8888 进程重新绑定。

## 实测资源 (单进程运行中)
- PID 2009940: `MemoryCurrent ≈ 1.98 GB` RSS；GPU `1458 MiB` (含 INTACT + SmolVLA；YOLO 在 CPU)
- warmup: YOLO 0.08s，SmolVLA ~19–29s，INTACT ~1.1s；启动后模型状态全部 loaded=true
- 状态：`yolo loaded=true params=3.01M cpu`；`smolvla loaded=true params=625.2M cuda`；`intact loaded=true trained=true cuda`
- 加载顺序/依赖冲突已实测：三个模块同进程 import/warm 成功；INTACT 的 `intact_inproc_libs`/lancedb 桩不影响 YOLO/SmolVLA。

## 保留的边界/风险
- 同进程隔离性下降：任一模型 OOM/segfault 会带走 8888 页面与状态空间；已停旧独立模型进程，回滚见下。
- GPU 8GB 余量：当前统一进程 1.46GB，另有一个 1.55GB 进程（studio/GUI）在跑；大训练或并发高负载仍可能 OOM。
- 状态空间 hook 调用仍是本地 HTTP(loopback unix socket)，不是直接 Python 函数调用（但同 PID）；如需进一步去 socket 可后续在 `inproc_model_host` 增加直接 callable 路由。
- 服务仍无鉴权，不要映射 8888 到公网。

## 回滚
```bash
sudo cp /home/ubuntu/zmax/zmax_data/zmax-space-8888.service.bak_20261218 /etc/systemd/system/zmax-space-8888.service
sudo systemctl daemon-reload
sudo systemctl enable --now zmax-yolo-model zmax-smolvla-model zmax-intact-model
sudo systemctl restart zmax-space-8888
```
（回滚前注意旧服务会重新抢占 8888 进程已绑定的 unix socket；正确顺序是先停 8888 → 启旧模型服务 → 恢复旧 unit 并启 8888 旧模式。实际执行前先 `sudo systemctl stop zmax-space-8888`。）

## 验证命令
```bash
systemctl show -p MainPID -p MemoryCurrent zmax-space-8888
ss -ltnp | grep ':8888'
ss -xlpn | grep -E 'intact_model.sock|smolvla_model.sock|yolo_model.sock'
curl -s http://127.0.0.1:8888/space/model/api/yolo/status
curl -s http://127.0.0.1:8888/space/model/api/smolvla/status
curl -s http://127.0.0.1:8888/space/model/api/intact/status
curl -s -X POST http://127.0.0.1:8888/space/state-space/run_hooked -H 'Content-Type: application/json' -d '{}'
```

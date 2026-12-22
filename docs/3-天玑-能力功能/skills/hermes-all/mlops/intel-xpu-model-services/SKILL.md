---
name: intel-xpu-model-services
description: Use when PyTorch 模型服务要迁移到 Intel XPU 上.
version: 1.0.0
author: hermes-agent
license: proprietary
metadata:
  hermes:
    tags: [intel, xpu, pytorch, model-service, gateway, zmax]
    related_skills: [intel-edge-npu-deployment, service-migration-triage, live-service-change-discipline]
---

# PyTorch 模型服务部署到 Intel XPU（独立进程 + 统一网关）

## 触发
要把 YOLO / SmolVLA / INTACT 这类**原样 PyTorch 权重**的实时推理从工位机迁到 Intel 550C/XPU，或排查“端口活着但模型不对/没走 XPU/调用方没生效”。

## 结构（已验证）
- 每个模型一个独立 systemd unit（独立端口）+ 前置统一网关（聚合 `/health`、按 `/yolo/*`、`/smolvla/*`、`/intact/*` 转发）。
- 调用方只保留一个远端开关（如 `ZMAX_MODEL_REMOTE=http://<intel>:8890`）并可关闭 inproc 模型加载；保留原 inproc 路径作为一键回退。
- 若要求对外只留 8888、去掉 8890/8891/8892/8893 TCP：三个模型 unit 的 ExecStart 去掉 `--port`（默认 0 不监听 TCP，仅 `--unix`），调用方 `space_server` 设 `ZMAX_MODEL_SOCK_DIR=<模型仓库>/zmax_data/run` 且 `ZMAX_MODEL_REMOTE` 为空；停用禁用网关 8890。`/space/tray/scene/yolo_vision` 在无 inproc 模块时必须走 `_model_api("/infer", svc="yolo")` 经 unix socket，不能直接 import 模型模块。
- 不要把三个模型塞进同一个页面进程；单进程退出不会拖死其他模型，网关可以单独重启。

## 步骤
1. **盘点端口和 unit**：在目标机 `ss -ltnp` 查模型服务端口（如 8891/8892/8893/8890）是否被旧进程/旧 unit 占用；`grep -rl '<脚本名>' /etc/systemd/system/*.service` 找对 unit 名，不要凭名字猜。
2. **先用探针选 venv**（关键）。把通过探针的 python 绝对路径写进各 unit 的 `ExecStart`，同时设置 `WorkingDirectory`、`PYTHONPATH`（含模型根下 pylibs/tools/src）、`HF_HOME` 和离线变量。
3. **准备权重**：HF snapshot 下文件常是软链，`rsync` 软链只会得到 0 字节，必须拷真实 blob（大文件后台/分块续传并核对字节数）；设置 `HF_HUB_OFFLINE=1`、`TRANSFORMERS_OFFLINE=1`。
4. **设备适配代码**：device 从 env 传（如 `INTACT_DEVICE=xpu`、`YOLO_DEVICE=xpu`）；把 `torch.isfinite(x).all()`、图像 min/max 统计等 XPU 不支持/跨 device 的算子移到 CPU 或明确同 device；YOLO 批量推理把 device 传给 `predict`/`run_frames`。
5. **启动并逐端点验活**（缺一不算通）：
   - 网关 `/health` 返回每个模型 `up/loaded/loading/device/reason`；
   - 各模型 `/status` 显示 `loaded=true, device=xpu, load_s`；
   - 用真实输入跑通（编码、sample→infer、YOLO 框数），不仅看 200；
   - 调用方 hooks 实测 `ok=true`，并确认工位机旧进程不再占对应模型显存；
   - systemd `is-active` 全部 active 且 `enable` 已设置。
6. **切换调用方**：给调用服务的 drop-in 加 `ZMAX_INPROC_MODELS=0` 与 `ZMAX_MODEL_REMOTE=<网关>`，备份后 `daemon-reload` + restart；回滚前验证 `ZMAX_INPROC_MODELS=1` 路径仍可用。

## XPU 探针（必须实际跑算子）
```bash
/home/intel/<venv>/bin/python - <<'PY'
import torch
print('xpu_available', torch.xpu.is_available())
x = torch.randn(1, 8, 16, 16).to('xpu')
w = torch.randn(16, 8, 3, 3).to('xpu')
print('conv2d', torch.nn.functional.conv2d(x, w, padding=1).shape)
PY
```
🔴 同一台机不同 venv 的 torch XPU 后端可能不同：只看 `torch.xpu.is_available()` 不够。实测某些 venv 的 conv2d 报 `level_zero backend failed ... UR_RESULT_ERROR_UNSUPPORTED_FEATURE (44)`，换另一 venv（如 `gsxpu-venv`）正常；选通过探针的解释器并把结果写进 unit，不要只看 torch 版本号或照抄别的 venv。

## 验收命令模板
```bash
curl -s http://<intel>:8890/health | python3 -m json.tool
curl -s http://<intel>:8891/status; curl -s http://<intel>:8892/status; curl -s http://<intel>:8893/status
curl -s -X POST http://<caller>:8888/space/model/api/intact/chain/encode -d '{}' -H 'Content-Type: application/json'
# 对比模型服务日志和 /status 的 path/device；确认 caller 没有本地模型进程占显存
```

## 常见坑
- **页面复制不等于服务复制**：复制 `space_server`/场景页后，要验接口依赖的真实数据：`scene.json` 的 `arms.ok`、`ik.json` 的 `sides`、`/api/tcp` 的 `age_s/stale/src`；缺 runtime 数据文件（如 `zmax_data/ss_live/ar_mj_q.json`）会让页面 200 但内容缺失/报 KeyError。显示回退必须明确标 `fallback`，不要伪装实时。
- **硬编码路径**：对端代码/数据可能读 `/home/intel/zmax/...`（可能是指向 `/home/intel/zmax_550c` 的软链）或 `/home/ubuntu/...`；复制后先 grep 路径并检查 runtime 目录是否真的存在。
- **不要整包覆盖目标机 fork**：只同步改动文件，unit/nginx 改前 `sudo cp` 备份，`nginx -t` 后再 reload；启动的进程用绝对路径和显式环境，避免 `pkill` 后 systemd 用默认配置重启。
- **模型设备适配别只改 service 层**：底层 worker/batch 函数里的 `cuda`/`cpu` 选择、图像统计张量、`isfinite` 都可能把 XPU 卡死或抛错；要一路传到最底层并实际跑真实输入。
- **验证时区分数据源**：真实模型/位姿/相机链路与仿真/缓存链路分开验；页面/端口 200 不等于用户看到的是实时真值。

---
name: zmax-torch-xpu-model-services
description: Use when 在 Intel XPU 主机(550C)用 torch 部署模型服务并网关转发.
version: 1.0.0
author: hermes-agent
license: proprietary
metadata:
  hermes:
    tags: [zmax, intel, xpu, torch, model-serving]
    related_skills: [intel-edge-npu-deployment, zmax-service-framework]
---

# 在 Intel XPU 主机部署 Z-MAX 模型服务（不走 OpenVINO）

## When to Use

- 要把 4060 上的状态空间 hook 模型（YOLO / SmolVLA / INTACT）迁到 Intel 550C。
- 要在 550C 用 PyTorch XPU 起独立模型进程，或排查 XPU 算子在 venv 中的兼容性差异。
- 要保留 4060 回退路径，并通过远端模型网关/环境变量切换推理位置。

适用：把 4060 上的状态空间 hook 模型（YOLO / SmolVLA / INTACT）迁到 550C，但仍运行 PyTorch XPU。

## 架构
- 三个独立进程：YOLO `:8891`、SmolVLA `:8892`、INTACT `:8893`；统一网关 `:8890`（`tools/model_gateway_intel.py`）。
- 550C 根目录 `/home/intel/zmax_models/{tools,src,models,external,zmax_data,pylibs,reports,logs}`；每个服务独立 systemd unit，
  `Restart=always`，`PYTHONPATH` 包含 `pylibs:tools:src`。
- 4060 的 `space_server.py` 在 service hook 调用路径读 `ZMAX_MODEL_REMOTE=http://<550C>:8890`，
  并用 `ZMAX_INPROC_MODELS=0` 关闭 inproc 模型；保留 `ZMAX_INPROC_MODELS=1` 一键回退。

## 步骤（先查环境再装 unit）
1. 在 550C 验证 `torch.xpu.is_available()` 和最小 `conv2d`，再选 venv；不要按 torch 版本号选新环境。
2. 同步代码/权重/缓存到 `/home/intel/zmax_models`，HF 离线缓存设 `HF_HOME=.../zmax_data/hf`、
   `HF_HUB_OFFLINE=1`、`TRANSFORMERS_OFFLINE=1`。
3. 起三个 model service + 网关 unit；`curl :8890/health` 必须三服务 `up/loaded/device=xpu`。
4. 在 4060 加 drop-in 指向网关，重启 `zmax-space-8888`；验证 hook 调用和真实模型请求返回。
5. 版本同步时把 unit/drop-in 归档进仓库 `deploy/systemd/`，并更新 550C `VERSION.txt` 的 commit。

## 坑（实测）
- 🔴 **`venv550c` 的 torch 2.14.1+xpu 不可用于模型**：`conv2d` 报
  `RuntimeError: level_zero backend failed with error: 44 (UR_RESULT_ERROR_UNSUPPORTED_FEATURE)`；
  改用 `/home/intel/gsxpu-venv`（torch 2.10.0+xpu），同机 conv2d 正常。
- INTACT：`torch.isfinite(action).all()` 在 XPU 上不支持，改 `action.detach().to("cpu")` 再判；
  `intact_worker.py` 的图像 mean/std 张量显式 `.to(device)`；`intact_model_service.py` 支持 `INTACT_DEVICE=xpu`。
- YOLO：`tray_yolo_3d_batch.run_frames(..., device=...)` 不要假设 CUDA；`predict` 显式传 device（`YOLO_DEVICE=xpu`）。
- **HF 权重不能只 rsync snapshot 软链**：会得到 0 字节链接；要复制 `blobs/<sha>` 实际文件并核对大小
  （SmolVLM2-500M 的 `model.safetensors` 约 2.03GB）。
- 远端 INTACT 需要输入文件 `reports/intact_last_input.npz` 等，随 `zmax_models/reports/` 一起同步。
- 判活看 `/status` 的 `loaded/device/reason` 和真实请求返回，不只看 `systemctl is-active`。

## 验收
```bash
curl -s http://127.0.0.1:8890/health          # 三服务 up/loaded/device=xpu
curl -s http://127.0.0.1:8892/status          # smolvla loaded=true device=xpu
curl -s http://127.0.0.1:8893/status          # intact loaded=true device=xpu
POST /space/state-space/bus/call {"node_id":"VEH.5.347"}
POST /space/model/api/intact/chain/encode {}
POST /space/model/api/smolvla/sample {"episode":0,"frame":40}  # 生成本机 /dev/shm bag 后 /infer
```

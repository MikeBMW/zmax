# Z-MAX 仓内 SmolVLA(L3, ±LeWM) 本机实测口径

## 位置
- 代码: `src/lerobot/policies/smolvla_lew/`(`vlm_encoder.py` · `action_head.py` ·
  `state_space_action_head.py` · `modeling_smolvla_lew.py` · `processor_smolvla_lew.py` · `mamba_ssm.py`)
- 左右脑: `src/lerobot/policies/left_right/`(`modeling_left_right.py` + `state_space/`)
- 外部同源仓(含训练数据): `external/lerobot-smolvla-lew/`
- 权重: `outputs/train/smolvla_lew_v10_1h/checkpoints/004000/pretrained_model`(1.4G) · `smolvla_lew_fake7d`(1.3G)
- 同域冒烟数据: `external/lerobot-smolvla-lew/data/smolvla_peg_v8_d1`
  (parquet `observation.state` 39D + `action` 4D; 视频 `videos/observation.image/**/*.mp4` 正好 480×480)

## 实测(RTX 4060 Laptop 8G)
```
load   18s   625.2M 参数   显存 1315 MB (峰值 1764 MB)
LeWorldModel initialized: hidden_dim=192, layers=6, attn_mode=adaln
输入   image (1,1,3,480,480) float[0,1] + state (1,1,39)  →  输出 action 4D
推理   首帧 1.28 s(VLM 刷新) → 之后 3.3 ms/次(动作队列)
历史训练日志: batch=1 约 2.3 s/step, mem_gb 1.79 (zmax_data/reports/l3_smolvla_train_*.log)
```

## 调试入口
- 脚本: `tools/smolvla_debug_run.py`(5 段函数), 工作区配置名 `🧠 SmolVLA(L3) 推理 · 可断点`
- 断点锚点(以当前文件为准，行号会漂): `build_policy` / `load_case` / `build_obs` / `run_infer` / `report` + `main` 里的调用行

## 在役证据口径
`zmax_data/ss_live/l3_live_status.json`:
- `layer_calls.L3` = L3 被调用次数 · `nodes.ss_vlm.last_log` 指向 `vlm_encoder.py` 的"真实实现"
- `struct_only` 列表里的节点(如 `action_head` / `ss_lora_l3`)是**只画结构、未接真权重** ⇒ 汇报不许算成在跑

## 服务化页面/API 入口
- 页面：`/space/model/smolvla`（`tools/space_smolvla_page.py`）；状态别名：`/space/model/smolvla.json`（转发 `_model_api('/status','GET',svc='smolvla')`）。页内 JS 调 `/space/model/api/smolvla/*`，另拉 `/space/model/api/l3intent`。
- API base：`/space/model/api/smolvla`；`GET /status`、`GET /stage/graph`、`POST /warmup`（幂等）、`POST /sample {episode,frame}`、`POST /infer|/pipeline|/stage/{encode,lew,policy} {bag}`、`POST /reset`。
- 跨机门户：550C `http://<550c>:8888/space/model/smolvla` = nginx 精确/前缀反代到工位机 `10.163.148.97:8888`（页面/.json/API/`l3intent` 都代理），推理仍在工位机 4060 CUDA；`bag` 路径必须是工位机 `/dev/shm` 上的文件，或在工位机侧调 `/sample` 生成。通用反代做法见 `cross-host-update-sync` 的「5b. 跨机门户反代」节。

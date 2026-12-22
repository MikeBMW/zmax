# 模型模块拆解对比立方体页 (/space/tensor/MODELS)

## 适用

把两个模型按模块拆开，用与 `/space/tensor/RGB` 同风格的小立方体并排对比结构占比，并用箭头标出模块间传递方向。
当前页面：`/space/tensor/MODELS`，别名 `/space/model/compare`、`/space/tensor/models`。

## 数据真源

- 生成脚本：`tools/model_compare_snapshot.py` → `zmax_data/ss_live/model_compare.json`。
- 参数量必须从 checkpoint 张量 `numel` 实算：
  - SmolVLA：`outputs/train/smolvla_lew_v10_1h/checkpoints/004000/pretrained_model/model.safetensors`（`safetensors.safe_open` 按前缀求和）。
  - SmolVLA 当前部署人：`zmax_data/stable-wm-cache/checkpoints/smolvla_scene_head_vit_left/action_model.pt` 的 `state_dict`（包含叠加的 `l4_cond_proj`）。
  - INTACT：`zmax_data/stable-wm-cache/checkpoints/intact_scene_vit_r/weights.pt`（LoRA 已合并）。
- 共享模块只计一次：SmolVLA 的 SigLIP vision encoder 由 `smolvlm` 与 `le_world_model.vision_encoder` 共用，按 `model.le_world_model.vision_encoder.*` 求一份，不再加到 VLM 里。
- 换 ckpt 后重跑 `./gui-venv311/bin/python tools/model_compare_snapshot.py`，页面只读 JSON，不在前端估算。
- **模块顺序与传递边也写进 JSON**：每个模型带 `edges: [{from,to,kind:'main'|'aux',bend}]`，页面只消费 `MODELS[i].edges`，不要在 JS 里另写一份流表。

当前口径（用于对照检查）：

- SmolVLA + LeWM 625.20M：Vision Encoder 86.43M / VLM Text 361.94M / VLM Connector 11.80M / LM Head 47.31M / SmolVLA Expert 98.34M / Action DiT 13.61M / LeWM Predictor 5.48M / LeWM Action+Projector 0.30M。
- INTACT-JEPA 20.98M：Encoder 5.50M / Predictor 10.79M / Projector 0.80M / Pred Projector 0.80M / Intent Action Actor 2.94M / Action Encoder 0.15M。
- 结构串写进 JSON 的 `structure` / `detail`，底部卡片和悬停详情直接显示，避免页面自己写死数字。

## 页面结构

- 页面模块：`tools/space_model_compare_page.py`，导出 `page_bytes()` 与 `data_bytes()`；数据文件 `zmax_data/ss_live/model_compare.json`。
- `base href="/space/tensor/"`，`import * as THREE from './three.module.js'`。
- **双面板必须用两个独立 `THREE.Scene`**：两个模型各自居中、同尺寸外框（54×15×30），同一正交相机，用 `renderer.setScissorTest(true)` + 两次 `setViewport/setScissor` 渲染左/右面板。
  - 不要在一个场景里把两模型放到 world `x=±30` 再用 yaw+pitch 相机看：俯视+yaw 时 world-x 会投影出屏幕垂直分量，左右面板一上一下对不齐。
- 相机：正交，`target=(0,7.2,0)`、基准 `halfH=17.4`、按单面板宽高比适配；给顶部标签留出余量，`zoom` 只缩放相机不改方块。
- 方块：每个模型内按模块参数量占比分配方块（默认 1600 块；最少 1 块，最大余数法凑整）；每个模块方块数决定长方体尺寸 `nx=ceil(cbrt(count)), ny=同, nz=ceil(count/(nx*ny))`，沿 y 从 0 堆起。
  - 相对比例：每个模型各自归一同样块数，比结构占比。
  - 全局同尺度：总块数按 `budget * model.total / max_total` 缩小（INTACT 只剩约 54 块），展示真实体量差；极小/同尺度模式隐藏非 active 标签，悬停卡片或方块再显示。
  - 方块数选项只保留 800 / 1600；2400 时 3D 标签与箭头会挤成一团，直接不给这个选项。
- 模块色按功能组而不是按模型：encoder 蓝、language/VLM 深靛、predictor 紫红、action 橙、projection 青绿；同功能跨模型同色，便于读。
- 标题/模型总参数放在 canvas **上方的正常流行**（grid 两列），不要 absolute 浮在 canvas 里；否则与最上排模块标签重叠。
- 底部两张模块卡片：名称/参数量/占比/方块数 + 一行 `structure`；悬停/点击卡片或方块高亮该模块并显示 `detail`；`Esc` 清选择；支持拖拽旋转（双模型同步）、滚轮缩放、导出 PNG。

## 传递方向箭头（SVG 覆盖层）

- 在 `#stage` 内加 `<svg id="arrows">`：`position:absolute; inset:0; width/height:100%; pointer-events:none; z-index:2`；`#labels` 用 `z-index:3`。**箭头保持在标签下方**（放标签上面会用白描边切断标签文字）。
- `buildArrows()` 只建一次 DOM：每条边建三个元素——白描边 `path.flow-casing`、彩色 `path.flow-edge.main|aux`、三角 `polygon.flow-head`；`updateArrows()` 在每帧 `draw()` 的 `updateLabels()` 之后重算坐标，因此旋转/缩放/切换视角会自动跟随。
- 颜色语义固定并写到图例：**蓝色实线 = 动作主路径；灰色虚线 = 辅助/世界模型/语言支路**。
- **箭头锚点必须用投影后的「基座中心」之间的线段，不要用 3D 方块在 2D 里的外接矩形边求交**：
  - 斜视时相邻大块的投影 bbox 会互相重叠，bbox 求交会得到 `start > end`、长度 <12px 被判隐藏，或箭头反指；实测 SmolVLA 四条主路径全部 `d=null`。
  - 定式：`pa=projScreen(r.x, 0.15, r.z, ...)`、`pb=...`；`vx=pb.x-pa.x, vy=pb.y-pa.y`；`dist<16` 才隐藏；起点 `pa + v*0.20`、终点 `pa + v*0.82`，箭头永远有可见长度。
  - SVG 坐标必须带面板偏移 `mi * pw`（与标签、拾取坐标同一套）；右面板漏偏移会画到左面板/中线。
  - 箭头路径与箭头头部用白色 casing/halo（`stroke:#fff`），压在彩色方块上也看得清。
  - 边文件里的 `bend` 是垂直偏移像素；默认 0，斜向绕过用 ±12 左右，别太大。
- 高亮联动：`active = state.hover || state.selected`；与 active 模块相连的边加 `hot`（加粗），其它边加 `dim`（opacity .16，casing 也隐藏）；没有 active 时全部正常。
- 当前流表（校验用，边数 SmolVLA 7 / INTACT 6 = 13）：
  - SmolVLA 主路径：`vision → connector → text → action`。
  - SmolVLA 辅助：`text → lm_head`、`text → expert`（旁路）、`vision → lew_enc → lew_pred`。
  - INTACT 主路径：`encoder → projector → actor`、`action_encoder → actor`。
  - INTACT 辅助：`projector → predictor`、`action_encoder → predictor`、`predictor → pred_proj`。
- **SmolVLA Expert 诚实口径**：当前 `_get_multimodal_embeds` 直接调 `self.smolvlm.vlm(...).hidden_states[-1]`，没有走 `lm_expert` 前向；专家权重仍在总参数/部署权重里，因此 `text → expert` 用虚线并写清“旁路（当前未进入动作前向）”，不要画成主路径。

## 3D 标签避让与精简

- 3D 标签**只显示短名**（单行，约 9.5px）；参数量/占比/方块数放在底部卡片与 `el.title`，不再塞进标签第二行——否则列间距只有 ~66px 时必叠字。
- 标签投影后做**同一面板内竖直错位**：按投影 y 排序，候选 `dy = 0, ±19, ±38, …` 向上/向下找第一个不与已放标签矩形相交且仍在 stage 内的位置；隐藏标签 `offsetWidth=0` 时跳过。
- 🔴 **面板夹取必须用面板局部坐标**：标签 x 已是 `mi*pw + lx`，夹取时先 `lx = x - mi*pw`，clamp 到 `[lw/2+4, pw-lw/2-4]`，再加回 `off = mi*pw`。直接对 `x` clamp 会把右面板标签全部压到中线/左面板（实测右面板六个标签挤到左面板右缘）。
- 模块顺序按流向重排，让箭头尽量短而直：SmolVLA 上排 `vision, connector, text, lm_head`，下排 `lew_enc, lew_pred, action, expert`；INTACT 上排 `encoder, projector, predictor, pred_proj`，下排 `actor（projector 正下方）, action_encoder（predictor 正下方）`。
- 标签列偏移 `LABEL_DX = [-4, 0, 0, +4]` 只做轻微避让；不要用标签位置来硬凑箭头。

## 路由与验收

- `space_server.py`：页面路由（`/space/tensor/models`、`/space/model/compare`）+ 数据路由（`/space/tensor/model_compare.json`）。
- `space_index_page.py::ITEMS` 会自动给条目生成 `tensor/MODELS.json` 链接，所以数据端点同时注册 `/space/tensor/models.json`（或对应 key 的 `.json`）别名。
- **新条目必须放在 `ITEMS` 第一行（#01，名称带 ★）**：放在同类页旁边（如 #16）用户翻清单找不到，会再次要求“放到 space list 清单里”；`/space/` 页面、`/space/list.json` 和 `/agent/catalog.json` 都从 `ITEMS` 现取，放第一行后三处同步回读。
- 🔴 用户问「`/space/` 里怎么没有某模型页」先分清**路由存在 ≠ 进了清单**：`/space/model/smolvla` 页面 200 只说明 `space_server.py` 的页面分支在；`/space/` 列表只由 `tools/space_index_page.py::ITEMS` 生成。判据：`curl /space/ | grep -c '/space/model/<key>'` 为 0 而页面 200 ⇒ 漏登记，不是页面坏。补 `ITEMS` 条目（置顶 `ITEMS[0]+★`）+ 在 `space_server.py` 挂 `/space/model/<key>.json`：清单每行都带 `.json`，model 页的 `.json` 转发 `_model_api('/status','GET',svc='<svc>')`，漏挂即 404。重启 8888 后回读清单条数 +1、页面 200、`.json` 200。
- 🔴 断外网/Corp-Guest 下重启 `zmax-space-8888`，SmolVLA 加载会卡在 `huggingface_hub` 对每个文件 HEAD 重试 5 次（日志 `Network is unreachable ... Retrying in 8s`），`status` 长时间 `loading:true`。确认 `HF_HOME`（该 unit 里是 `/home/ubuntu/zmax/zmax_data/hf`）已有 `models--.../snapshots/...` 缓存后，加 drop-in `zmax-space-8888.service.d/zz-hf-offline.conf`：`Environment=HF_HUB_OFFLINE=1` + `Environment=TRANSFORMERS_OFFLINE=1`，`daemon-reload && restart` ⇒ 加载 ~10s（实测 9.53s）。重启同时清空进程内单表总线并重新加载模型，用户正在看数据空间时别无谓重启。
- **`/agent/catalog.json` 的 `space` 清单不能优先读升级包 `manifest.json` 快照**：`catalog()` 里若先取 `man["space"]`，manifest 是发版时点的旧列表，新增页永远缺；必须直接取 `space_index_page.ITEMS`（import 失败才 fallback manifest）。改完 `curl /agent/catalog.json` 核 `counts.space` 与首项 key，并跑 `space_resource_scan.py` 确认 0 告警。
- 改完 `space_server.py` 或页面模块后必须 `systemctl restart zmax-space-8888`；服务已 active 时 `systemctl start` 不加载新代码（新路由仍 404）。
- 验收：curl 页面/JSON/别名都 200；浏览器看默认 1600、800、全局同尺度、悬停高亮、拖拽/自动旋转/重置/导出；console 无异常；检查顶部标签不裁切、左右面板齐平。
- **箭头验收读 DOM 与几何，不靠目测**：
  - `document.querySelectorAll('#arrows path.flow-edge')` 应 13 条且每条 `d` 非空；`polygon` 12? 实际每边一个 head，共 13 个；检查右面板 `d` 的 x 坐标 > 面板中线。
  - 悬停某卡片后等 150~200ms 再读：相连边应有 `hot`，其它应有 `dim`；例如悬停 `smolvla:text` 得到 hot=4、dim=9。
  - 点「自动旋转」等 1s 截图：箭头跟随模块且标签不互相压；再点停止并「重置视角」。
  - 800 模式要回读 `drawn=13`、`#err` 为空；`browser_console` 最终 `js_errors=[]`。

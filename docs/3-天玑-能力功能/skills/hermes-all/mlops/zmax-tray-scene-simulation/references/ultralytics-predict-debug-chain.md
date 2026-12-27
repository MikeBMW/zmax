# Ultralytics predict 单步进入源码的调用链与解释口径

用于用户在 VSCode `justMyCode:false` 下逐层贴源码问「怎么到这了 / 开始了么 / 解释」时，快速给当前层定性、当前模型走的分支和下一步断点。

## 调用链（YOLO11n-Pose, `.pt`, CPU, 页面 `model.predict(im, ...)`）

| 顺序 | 位置 | 角色 | 本模型实际走法 |
|---|---|---|---|
| 1 | `ultralytics/engine/model.py::Model.predict` | 合并参数、创建/复用 predictor | `source=im` 非 None；`is_cli=False`；`stream=False` |
| 2 | `predictor.py::BasePredictor.__call__` | stream/dispatch | `list(self.stream_inference(...))` 消费生成器 |
| 3 | `predictor.py::stream_inference` | 主流程：setup_source → preprocess → inference → postprocess → yield Results | 首帧先 `model.warmup(im=im)`；`save/verbose/show=False` 跳过写盘打印；`yield from self.results` |
| 4 | `predictor.py::BasePredictor.inference` | 判断 `visualize` / `skip`，再调模型 | `visualize=False`、`augment=False`、`embed=None` ⇒ 直接 `return self.model(im, ...)` |
| 5 | `nn/autobackend.py::AutoBackend.forward` | 后端分发/输入适配 | `.pt` 下 `self.backend` 是 `PyTorchBackend`；`nhwc/fp16=False` 跳过；`y = self.backend.forward(im, **forward_kwargs)` |
| 6 | `nn/backends/pytorch.py::PyTorchBackend.forward` | 模型合约适配 | `self.base_model=True`（PoseModel 是 BaseModel 子类）⇒ `self.model(im, augment=False, embed=None)` |
| 7 | `torch/nn/module.py::_wrapped_call_impl` | torch.compile 包装 | `_compiled_call_impl is None` ⇒ 转 `_call_impl` |
| 8 | `torch/nn/module.py::_call_impl` | tracing/hooks 包装 | 非 tracing ⇒ `forward_call=self.forward`；无 hooks ⇒ 直接 `return forward_call(*args, **kwargs)` |
| 9 | `ultralytics/nn/tasks.py::PoseModel.forward` | **真正网络前向开始** | 主干/颈部/姿态头计算，输出 raw `preds` |
| 10 | `stream_inference` 后处理 | `postprocess(preds, im, im0s)` | NMS、boxes/keypoints、坐标缩回原图，生成 `Results`；外层 `[0]` 取单帧 |

## 逐层解释要点

- 停在 `stream_inference`：还没进模型，只是主流程准备；关键行是 `preprocess`、`inference`、`postprocess`、`yield from self.results`。`self._lock` 为同 predictor 串行锁；`self.dataset` 来自 `setup_source`，输入 ndarray 会被包装成单 batch。
- 停在 `BasePredictor.inference`：这是真正调网络前的最后一跳；`class_activation_map` 分支只有 `visualize=True` 且非 skip 才走，本模型不走。
- 停在 `AutoBackend.forward`：还没开始推理，只是按 backend 适配输入并准备 `forward_kwargs`；`y=self.backend.forward(...)` 才继续。
- 停在 `PyTorchBackend.forward`：`if not self.base_model: return self.model(im, **kwargs)` 是为不认 `augment/embed` 的外来 nn.Module 兜底；Ultralytics `PoseModel` 的 `base_model=True` 走带 `augment=.../embed=...` 的分支。
- 停在 `_wrapped_call_impl` / `_call_impl`：是 PyTorch `nn.Module.__call__` 固定管线，不是业务代码。`_compiled_call_impl` 只有 `torch.compile` 后非空；`_slow_forward` 只在 `torch._C._get_tracing_state()` 时使用；没有任何 forward/backward hooks 时直接进 `self.forward`。
- 想最快看结果：不要一直陷在 wrapper 里；在 `predictor.py` 的 `preprocess/inference/postprocess` 或 `ultralytics/nn/tasks.py` 的 `PoseModel.forward` 下断点，或者回项目 `tools/tray_yolo_3d_batch.py` 的 `model.predict(...)[0]` 后看 `res.boxes` / `res.keypoints`。

## 调试注意

- `_wrap_generator` 只是给生成器每次 resume 套 `inference_mode/no_grad` 上下文，不是网络推理；`list(stream_inference(...))` 是把 yield 的 `Results` 收成列表。
- 首次 `model.predict` 可能包含 `model.warmup`；计时/hook 要区分 warmup 与真实帧。
- 用户问「怎么到这了」时先给一句人话结论（例如「还没开始，这里是输入适配」「马上进网络，下一行 F11 进入 PoseModel.forward」），再给短表/链，不要只贴源码复述。

## 网络内部逐层（PoseModel.forward 之后）

- `PoseModel.forward` → `BaseModel._predict_once(x, profile=False, embed=None)`：`for m in self.model` 逐层取子模块；`m.f != -1` 用 `y[m.f]` 取跨层输入，否则沿用上一层 `x`；`x = m(x)` 调当前层；`y.append(x if m.i in self.save else None)` 只为 skip connection 缓存；`embed=None` 时 embedding 早退分支永不执行；循环结束 `return x`（最后一层即 Pose 头原始预测）。
- `x = m(x)` 不是递归：`m` 是 `self.model` 当前子模块（第一层是 Ultralytics `Conv`，之后是各 `C3k2/SPPF/C2PSA/Pose` 头），每轮是不同对象；Debug Console 看 `type(m).__name__, m.i, id(m)`。`nn.Module.__call__` 的 `_wrapped_call_impl → _call_impl` 会对每个子模块重复出现，同一模板不同 `self`，不是死循环；`self` 第一次 `AutoBackend`、第二次 `PoseModel`、之后是各层。
- `nn.Module.__getattr__`：只在普通属性查找失败时调用，用于从 `_parameters/_buffers/_modules` 取权重/buffer/子模块；`for m in self.model` 中的 `self.model` 就来自 `_modules`，命中就返回，找不到才 `AttributeError`。
- Ultralytics `Conv.forward_fuse`：`model.fuse()` 把 eval 模式下 Conv-BN 折进 `conv.weight/bias`，并把 forward 换成仅 `self.act(self.conv(x))`；推理时看不到 BN 正常。`self.act` 默认 `nn.SiLU`（`F.silu(x, inplace=True)`，公式 `x*sigmoid(x)`，无参数）。
- `nn.Conv2d._conv_forward`：默认 `padding_mode=='zeros'`，直接 `F.conv2d(input, weight, bias, stride, padding, dilation, groups)`；非 zeros 才先 `F.pad(..., mode=padding_mode)`。核对当前层看 `self.weight.shape`、`input.shape`、`stride/padding`；这是从 Ultralytics 包装走到 PyTorch 原生层的入口。
- `F.conv2d(...)` 是 **Python 调试器可见的最底层入口**，但不是最终实现：下面经 ATen/dispatcher 到 CPU（oneDNN/ATen 原生/向量化 im2col+GEMM）或 GPU（cuDNN）的 C++/kernel；在 `F.conv2d` 行按 `F10` 步过拿输出 Tensor，按 `F11` 通常进入 C++ 层、无法继续 Python 级逐行。

## Pose 头原始输出与回到 `stream_inference`

- `_predict_once` 最后一层 `Pose` 返回 **tuple `(y, preds)`**（`Detect.forward` 的 `return y if self.export else (y, preds)`；`Pose` 继承它）。我们的模型是普通非 end2end（dict 是扁平 `boxes/scores/kpts/feats`，不是 `one2many/one2one`），`Pose._inference` 把 `super()._inference` 的 4 框 + 1 sigmoid 分数再拼 `kpts_decode(x['kpts'])`。
- `y` 形状 `[1, 4+nc+nk, anchors]`：单类 `nc=1`、`kpt_shape=[4,3]` ⇒ `nk=12` ⇒ **17 行**（行 0~3 是 `decode_bboxes` 输出的 **`cx,cy,w,h`** 网络输入尺度坐标——非 end2end 默认 `xywh=True`，到 NMS 里才 `xywh2xyxy`；行 4 分数 0~1，行 5~16 为 4 个关键点的 `x,y,visibility`）。448×768 输入anchor数 `56*96 + 28*48 + 14*24 = 7056`；`y` 含全部 anchor，**未做 NMS**。
- `preds` dict：`boxes [1, 4*reg_max=64, A]` 原始 DFL logits（可负）；`scores [1, nc=1, A]` 原始分类 logits（负值正常，后处理才 sigmoid）；`kpts [1, nk=12, A]` 原始偏移，`kpts_decode` 用 anchor/stride 还原；`feats` 是 P3/P4/P5 三个特征图，只用于 anchor/stride 解码，不是最终输出。
- `AutoBackend.forward` 末尾处理 `isinstance(y, (list, tuple))`：`len(self.names)==999` 只在类别名缺失的旧模型推 `nc = y[0].shape[1]-y[1].shape[1]-4`（仅 segment 或 len==2）；我们的 names 是 `{0:'module'}` 跳过。final 是 `[self.from_numpy(y[0]), self.from_numpy(y[1])]`；`from_numpy` 只把 ndarray/tensor 搬到 device，**dict 原样返回**。
- 回到 `stream_inference`：`preds = self.inference(...)` 已返回 `[tensor, dict]`，`profilers[1]` 只是计时；`if self.args.embed` 为 `None` 跳过 `yield from`；下一步 `self.postprocess(preds, im, im0s)` → `non_max_suppression` 开头 `if isinstance(prediction,(list,tuple)): prediction = prediction[0]`（**只取 tensor，dict 丢掉**）→ NMS 得到每图 `[N, 6+nk]` → `PosePredictor.construct_result` 生成带 `boxes/keypoints` 的 `Results`。

## NMS / Results / 调试口径（单类 pose）

- 实际参数：`DetectionPredictor.postprocess` 调 `non_max_suppression(preds, conf=0.25, iou=0.45, classes=None, max_det=300, nc=1, end2end=False)`。
- 流程：`[1,17,7056]` → `transpose(-1,-2)` 成 `[1,7056,17]` → `xywh2xyxy` → `xc` 置信度粗筛 → `split((4, nc, extra), 1)`（`extra=17-1-4=12`，这里是 4 个关键点×3，不是掩码）→ `multi_label=False` 取 `cls.max` 并二次过滤 → `cat(box,conf,cls,mask)` 成 `[N,18]` → 非 agnostic 时 `x[:,:4] + cls*max_wh` 做类间偏移 → CPU 且 `torchvision` 已加载用 `torchvision.ops.nms(boxes, scores, 0.45)`（否则 `TorchNMS.nms` 兜底）→ `i[:max_det]` → `output[xi] = x[i]`。
- `if prediction.shape[-1] == 6 or end2end:` 是端到端/无 NMS 的快速分支（只做阈值/top-k）；本模型 `end2end=False` 且最后一维 7056，**不会走**，不要把它当成“NMS 已拆掉”。
- NMS 前打印 `x[:, :4]` 会看到大量几乎重叠的候选框（同一目标 IoU 经常 >0.45）；那是 anchor 候选，未去重。最终检测框看 `res.boxes`（`xyxy/xywh/conf/cls`），单排光模块 NMS 后典型只剩 21 个，`res.boxes.xywh` 就是 `[cx,cy,w,h]` 原图坐标。
- `Results`：`boxes`、`keypoints`（`kpt_shape=[4,3]`，`xy/conf/data`）、`orig_img`（450×800 BGR）、`orig_shape`、`names={0:'module'}`、`path='image0.jpg'`（内存数组占位名）；`masks/probs/obb/speed` 等非本任务字段为 None。
- `Results.speed` 在 `stream_inference` 逐图循环里才赋值；单步调试时 `speed` 的 `preprocess/inference/postprocess` 是墙钟时间，包含断点暂停（可出现 `inference` 822375ms、`preprocess` 20567ms），**不能当性能**；无断点实测 CPU 约 558ms/次。要测真实耗时按无断点或看 `yolo_last.ms`。

## 2D→3D 反投影（run_frames → lift_3d_box）
- `unproject_to_plane(u, v, z0, K, Rwc, twc)`：`ray = K⁻¹ [u,v,1]`；`d = Rwc · S_FLIP · ray`（`S_FLIP=diag(1,-1,-1)` 把 Three.js 相机坐标转 OpenCV 约定）；`t = (z0 − twc_z) / d_z`；`P = twc + t·d`。前提是已知平面 `z0` 且 `d_z≠0`，代码没有 `t<0` 保护。
- 单类 `run_frames` 按相机侧选已知平面：`ringB`（后灰桌方盘）`ztop=36`，`ringF`（前 tray）`ztop=10`，调 `lift_3d_box(kxy[i], 0, K, Rwc, twc, plane_override=_ztop)`；不再用类别 id 决定平面。
- `lift_3d_box`：4 个顶面关键点反投影 → 均值 `top_c` → 长轴 `pts[0]-pts[3]`（训练时 k0/k3 约定）→ `yaw=atan2`；模块尺寸 `L=149.7/W=22.58/H=10`，`HX=74.85/HY=11.29/HZ=5`；中心 z=`ztop−HZ`，绕 Z 旋 `Rz` 得 8 角点。关键点编号顺序与训练不一致会静默算错 yaw/box。
- 过滤收口：单类分支在 `boxes.append` 前调 `_in_target_zone(side, center)`，`ringF` 前黄桌 `x∈[230,830]`、`ringB` 后灰桌 `x∈[-670,-70]`、`y∈[-550,1050]`，红车 `x≈1180` 被丢弃；`frames.n`、`yolo_last`、HUD 都只计目标区。

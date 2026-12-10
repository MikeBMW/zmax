---
name: detector-io-contract
description: Use when 要回答/核验检测器的输入输出口径（张量形状·letterbox·训练 vs 推理·相机分辨率真源）。
---

# 检测器输入输出口径（YOLO 一类）

被问「模型的输入是什么 / 640×480 是模型输入吗 / 为什么和别的模型不一样」，或要把输入张量画成页面、
或要判「真机上检出掉了是不是口径问题」时走这里。**先给张量，再给实测三例，最后才谈相机。**

## 1. 口径（先背这一段）

```
网络本体 forward 的输入 = float32 张量
  形状 (B, 3, H, W)   B=1 · C=3 · H/W 必须是 32 的倍数
  数值 0~1            只 ÷255，不套 ImageNet mean/std
  颜色 RGB
imgsz=640 指**长边**；短边按原图比例算，再补齐到 32 的倍数
LetterBox(auto=True, stride=32) = 最少补边(rect)，不强制正方形
```

两层入口必须分清（这是「到底哪个才算输入」的答案）：

```
model.predict(图片/numpy/路径)   吃 HWC 的 BGR 或 PIL —— 内部自动 letterbox → RGB → /255 → CHW → GPU
model.model(x)                   只吃上面那个张量；自己调就得自己做全套前处理
```

## 2. 实测三例（同一权重 imgsz=640）

| 文件 | 模型收到 | 说明 |
|---|---|---|
| 640×480（真机 4:3） | (1,3,480,640) | 长边已 640、480=32×15 ⇒ 缩放 1.0、补边 0 |
| 480×480（训练帧） | (1,3,640,640) | 放大 1.333× |
| 736×288（诊断拼图 2.56:1） | (1,3,256,640) | 缩 0.87 + 补 6 行 → 256 |

进网后再降三层出框：stride `[8,16,32]` ⇒ 640×480 时特征图 80×60 / 40×30 / 20×15。

## 3. 怎么量（别背，hook 首层；同时拿"与 predict 完全一致"的输入图）

```python
from ultralytics import YOLO
m = YOLO(weights)
seen = {}
def h(mod, inp, out):
    if "x" not in seen:
        seen["x"] = tuple(inp[0].shape)     # 钩子必须无返回值
m.model.model[0].register_forward_hook(h)   # 钩子 return 值会顶掉该层输出, 下一个 conv 直接崩
m.predict(bgr[:, :, ::-1], imgsz=640, device=0, verbose=False)

from ultralytics.data.augment import LetterBox
lb = LetterBox((imgsz, imgsz), auto=True, stride=32)
out = lb(image=bgr.copy())["img"]           # 落 PNG 就是模型看到的像素
chw = out[:, :, ::-1].transpose(2, 0, 1).astype("float32") / 255.0
```

测延迟要**先 warmup 再计时**：首次 `predict` 含 CUDA 初始化，实测 1007ms vs 稳态 7.9ms，
把首次值写进交付会被当成结论。

## 4. 训练口径 vs 推理口径（口径差就是"真机掉点"的第一嫌疑）

- 训练 `imgsz` 从 run 的 `args.yaml` 读（实测 30 个 run 全是 640，`rect=False` ⇒ 训练每张都补成 640×640 方图）。
- 推理是 rect 最少补边 ⇒ 4:3 相机得到 480×640。**训练见方图、推理见宽图**，目标像素占比变小 ⇒
  「真机检出变差」先量这个差（在同一帧上跑 conf 分布），不要先去调阈值或换权重。
- 训练集是 480×480 方图、相机是 640×480 时，这个口径差是结构性的，只能靠同口径采样验证或补数据。

## 5. 相机分辨率/内参取真源，不在文档里

`config/calib/zmax_calib.json` → `camera.image_size = [640, 480]`、`fx≈394.06 fy≈393.47 cx≈318.44 cy≈238.66`
⇒ `2·atan(320/394) ≈ 78°` 正是 D435 彩色 640×480 的视场，可用它交叉验证「这份 calib 是哪台相机的」。
中央相机是另一份 `models/central_cam_calib.json`（fx≈1098.7，fov≈32°，长焦）。
取不到实时画面时（`/snapshot/*.jpg` 回 503 / MJPEG 200 但 0 字节）就用 calib 报口径，并说明画面链路断在哪。

## 6. 三个反复踩的回答错误

1. 把**相机帧**叫模型输入 —— 相机 640×480 是采集口径，模型口径是 letterbox 之后的张量；两者只在 4:3 且 imgsz=640 时数值碰巧相等。
2. 说模型**写死** 640×480 —— imgsz 只是长边约束，换方图就变 640×640。
3. 用 `PIL.Image.size` / `CAP_PROP_FRAME_WIDTH` 的 (宽,高) 去解释 numpy `shape` —— numpy 是 (H,W,C)，
   `img.shape[0]` 是高。写反一次（例如把 736×288 写成 736 高）会被当场指出。

## 7. 要把输入张量画成页

真数据落盘（`snapshot` 脚本用上面 `LetterBox` 出 PNG + JSON）→ 页面 fetch 渲染，
步骤、四格视图与坑见 `space-blueprint-pages`（`/space/tensor/YOLO` 即这一页）。

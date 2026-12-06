# 把「只打日志的空壳节点」改成真推理节点

触发：用户说「模型一个都没跑到 / 这个节点没进 policies」。症状统一是：节点耗时 0.00s、返回 `bool` 或结构体里
只有日志字段，而日志写着“已接入/微调中”。

## 一、先定性（三个信号，不需要读全部代码）

| 信号 | 空壳 | 真推理 |
|---|---|---|
| 耗时 | 0.00~0.01s | 与模型规模同量级（编码器 1.4s / 1.29GB 策略 12s / INTACT 冷启 9s 热态 2~8s） |
| 返回 | `True` / `bool` | 业务 dict（action/ckpt/ms/z_dim…） |
| 函数体 | `glob` 找产物目录 + `log(...)` | `build_obs*` + `infer(...)` / `model(x)` / 权重加载 |

真推理节点只要拿到**真实观测**就行；缺帧时用零帧/快照帧也要真跑前向，并在日志里注明帧来源，
不要为了让日志好看而伪造输出。

## 二、接线顺序

1. **找现成入口**，别自写加载器。典型签名：`infer(img, obs_vec, repo) -> (act, meta)`；
   VLM 编码器是 `encode_stage(img, stage, cache, seed) -> {status, dim, tokens, z_norm, ms}`。
2. **观测向量只构造一次**，缓存进模块级 dict（`_CACHE["obs39"]`）；构造失败才用固定种子噪声占位，并打印原因
   —— 噪声占位是为了把代码跑通，不是为了“看起来有值”。
3. **帧归一化**：帧源可能返回路径字符串，`np.asarray(path)` 会得到 `<U61` 并报
   `Cannot handle this data type: (1,1), <U61`。统一入口：
   ```python
   im = img if isinstance(img, PILImage.Image) else PILImage.open(img) if isinstance(img, (str, bytes)) \
        else PILImage.fromarray(np.asarray(img).astype("uint8"))
   w, h = im.size          # 日志里用 im.size，不要用 np.shape(img)
   ```
4. **默认权重钉进入口脚本**：`os.environ.setdefault("INTACT_POLICY", <存在的目录>)`、
   `os.environ.setdefault("SS_L3_CK", <7 维 ckpt 目录>)`。权重目录先 `os.path.isdir` 验；
   不存在的默认名会静默空跑（`Cannot resolve '<name>'` 后继续下一节点）。
5. **首次调用只触发后台加载的模型跑两轮**：第一次 `status=loading`，第二次才出 `z∈R960`/动作。
   验收命令带 `--loop 2`，或在同一进程里连调两次再断言。

## 三、验收口径（三行以内）

```
[46/86] SmolVLA · 12.59s · ['kind','ran','ms','action','ckpt']
✅ SmolVLA 真推理 12579ms · 动作 [0.206, -0.152, 0.039, 0.358, …] · 权重 …fake7d/pretrained_model
✅ VLM 真实编码: SmolVLM2-500M · 帧 960x720 → 862 token → z∈R960 · |z|=26.0 · 1451ms
```

要同时给“权重路径 + 动作/维度”两个数；只报耗时不能证明是这版权重。

## 四、推理 + 训练闭环（自进化循环）

- 结构：每周期 N 轮全流水线推理 → 1 轮训练；外层无限循环，每周期落一份 JSON
  （推理轮次耗时/成功数/栈深 + 训练命令 + 退出码 + 尾部日志）。
- 训练步的真假只看**退出码 + 产物**，不看“已提交”。短预算超时会判 FAIL —— 如实报 FAIL，
  不要把小预算试验写成“训练完成”，也不要把默认 7200s 预算说成已跑过。
- 推理轮与训练轮必须共用同一套默认权重 env，否则闭环里训的和推的不是同一版。

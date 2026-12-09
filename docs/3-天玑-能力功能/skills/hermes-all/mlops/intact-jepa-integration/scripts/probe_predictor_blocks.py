"""量 predictor 的条件块: 每层 adaLN 旋钮 + 两分支贡献 + 三个反事实。

用法 (脚本放哪都行, 但必须在仓库根启动以便 _target_ 解析到 paper_runtime):
  cd /home/ubuntu/zmax/external/INTACT-JEPA
  STABLEWM_HOME=/home/ubuntu/zmax/zmax_data/stable-wm-cache \
    .venv/bin/python <此脚本路径> --policy recovery_delta_full_pusht_s3072

输出:
  1) predictor / 单块参数账 (attn / mlp / adaLN / norm)
  2) 逐块 |shift| |scale| |gate| 调制强度 两分支贡献
  3) 手工复算 vs predictor.forward  max|差|  (应为 0.00e+00)
  4) 反事实: c→0 的输出差; adaLN 清零后是否退化成恒等 (对 tr.norm(恒等) 比)

为什么不直接读源码结论: gate 小不等于影响小 (子模块内部还有一层 LayerNorm 会二次归一化),
必须拿真实权重跑出"调制强度 vs 最终贡献"两个数才讲得清。
"""
import argparse
import importlib.util
import os
import sys

REPO = "/home/ubuntu/zmax/external/INTACT-JEPA"


def bootstrap() -> str:
    """把 paper_runtime 的 module/jepa 绑定成顶层模块, 并 chdir 过去 (hydra 的相对路径跟着走)。

    必须在任何 stable_worldmodel / hydra 调用之前执行: 一旦 `module` 已被导入,
    这里的 `name in sys.modules` 分支会静默跳过, 后面就用错了那份 module.py。
    """
    pr = os.path.join(REPO, "paper_runtime")
    os.chdir(pr)
    if pr not in sys.path:
        sys.path.insert(0, pr)
    if REPO not in sys.path:
        sys.path.append(REPO)
    for name in ("module", "jepa"):
        if name in sys.modules:
            continue
        spec = importlib.util.spec_from_file_location(name, os.path.join(pr, f"{name}.py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return pr


def synthetic_obs(step: int, size: int = 224):
    """合成运动观测 [3,H,W] (0/1 浮点, 非真实相机图) —— 只为让链路有非退化输入。"""
    import numpy as np
    img = np.zeros((3, size, size), dtype=np.float32)
    u = min(1.0, step / 12.0)
    x = int(0.22 * size + u * 0.50 * size)
    y = int(0.28 * size + u * 0.38 * size)
    img[:, max(0, y - 12):y + 12, max(0, x - 12):x + 12] = 1.0
    img[1, int(0.82 * size) - 9:int(0.82 * size) + 9, int(0.82 * size) - 9:int(0.82 * size) + 9] = 1.0
    return img


def numel(m) -> int:
    return sum(p.numel() for p in m.parameters())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", default="recovery_delta_full_pusht_s3072")
    ap.add_argument("--cache", default="/home/ubuntu/zmax/zmax_data/stable-wm-cache")
    ap.add_argument("--action-dim", type=int, default=10, help="pusht/cube 10, reacher 2")
    a = ap.parse_args()
    os.environ.setdefault("STABLEWM_HOME", a.cache)

    bootstrap()
    import numpy as np
    import torch
    from stable_worldmodel.wm.utils import load_pretrained

    model = load_pretrained(a.policy).eval()
    pred = model.predictor
    tr = pred.transformer
    print(f"predictor {type(pred).__name__}: blocks={len(tr.layers)} 参数={numel(pred):,}")
    print(f"pos_embedding {tuple(pred.pos_embedding.shape)} | input_proj={type(tr.input_proj).__name__}"
          f" | cond_proj={type(tr.cond_proj).__name__} | output_proj={type(tr.output_proj).__name__}"
          f" | final_norm={type(tr.norm).__name__}")

    b0 = tr.layers[0]
    print(f"\n单块 {numel(b0):,}: attn {numel(b0.attn):,} | mlp {numel(b0.mlp):,}"
          f" | adaLN {numel(b0.adaLN_modulation):,} | norm1/2 {numel(b0.norm1)}/{numel(b0.norm2)}")

    frames = np.stack([synthetic_obs(k) for k in (0, 1, 2)])[None]
    info = {"pixels": torch.from_numpy(frames), "action": torch.zeros(1, 3, a.action_dim)}
    with torch.no_grad():
        enc = model.encode(info)
        emb = enc["emb"]                                    # [1,3,192]
        act_emb = model.action_encoder(enc["action"][:, -3:])   # [1,3,192]
    print(f"\nx {tuple(emb.shape)} |x|={emb.norm():.2f} | c {tuple(act_emb.shape)} |c|={act_emb.norm():.2f}")

    rows, x = [], emb
    with torch.no_grad():
        x = pred.dropout(tr.input_proj(emb) + pred.pos_embedding[:, : emb.size(1)])
        c = tr.cond_proj(act_emb)
        for i, blk in enumerate(tr.layers):
            s1, sc1, g1, s2, sc2, g2 = blk.adaLN_modulation(c).chunk(6, dim=-1)
            ln1 = blk.norm1(x)
            ax = g1 * blk.attn(ln1 * (1 + sc1) + s1)
            x1 = x + ax
            ln2 = blk.norm2(x1)
            mx = g2 * blk.mlp(ln2 * (1 + sc2) + s2)
            x = x1 + mx
            rows.append((i, float((s1.abs().mean() + s2.abs().mean()) / 2),
                         float((sc1.abs().mean() + sc2.abs().mean()) / 2),
                         float(g1.abs().mean()), float(g2.abs().mean()),
                         float((ln1 * (1 + sc1) + s1 - ln1).norm() / ln1.norm()),
                         float(ax.norm() / x1.norm()), float(mx.norm() / x.norm()), float(x.norm())))

    print(f"\n{'层':<3}{'|shift|':>9}{'|scale|':>9}{'|gate_a|':>9}{'|gate_m|':>9}"
          f"{'调制强度':>10}{'attn贡献':>10}{'mlp贡献':>9}{'|x|':>7}")
    for r in rows:
        print(f"{r[0]:<3}{r[1]:>9.4f}{r[2]:>9.4f}{r[3]:>9.4f}{r[4]:>9.4f}"
              f"{r[5]:>10.2%}{r[6]:>10.2%}{r[7]:>9.2%}{r[8]:>7.1f}")

    with torch.no_grad():
        x = tr.output_proj(tr.norm(x))
        ref = pred(emb, act_emb)
        print(f"\n手工复算 vs predictor.forward: max|差|={float((x - ref).abs().max()):.2e}")

        ref0 = pred(emb, torch.zeros_like(act_emb))
        print(f"反事实 c→0: 输出相对差 {float((ref - ref0).norm() / ref.norm()):.2%}")

        saved = [(b.adaLN_modulation[-1].weight.clone(), b.adaLN_modulation[-1].bias.clone()) for b in tr.layers]
        for b in tr.layers:
            b.adaLN_modulation[-1].weight.zero_()
            b.adaLN_modulation[-1].bias.zero_()
        zeroed = pred(emb, act_emb)
        for b, (w, bb) in zip(tr.layers, saved):
            b.adaLN_modulation[-1].weight.copy_(w)
            b.adaLN_modulation[-1].bias.copy_(bb)
        ident = pred.dropout(tr.input_proj(emb) + pred.pos_embedding[:, : emb.size(1)])
        print(f"adaLN 清零: vs 裸恒等 {float((zeroed - ident).abs().max()):.2e}"
              f" | vs tr.norm(恒等) {float((zeroed - tr.norm(ident)).abs().max()):.2e}  ← 后者应为 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

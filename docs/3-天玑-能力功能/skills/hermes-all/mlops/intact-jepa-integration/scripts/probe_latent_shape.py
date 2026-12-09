"""潜空间体检: 真视频 → ViT → projector → z(192维) 的几何统计。

用法:
    cd /home/ubuntu/zmax/external/INTACT-JEPA
    .venv/bin/python <此脚本> [--policy recovery_delta_full_pusht_s3072] [--video <mp4>] [--n 16]

输出: 逐维统计 / 主成分解释方差 / 相邻步长 / 余弦衰减 / 局部直线性(waypoint 假设检验)。
不需要数据集; 没有视频时用合成观测兜底(会打印提示)。
"""
import os, sys, argparse, importlib.util

os.environ.setdefault("STABLEWM_HOME", "/home/ubuntu/zmax/zmax_data/stable-wm-cache")
REPO = "/home/ubuntu/zmax/external/INTACT-JEPA"
PR = os.path.join(REPO, "paper_runtime")
os.chdir(PR); sys.path.insert(0, PR); sys.path.append(REPO)
for name in ("module", "jepa"):            # 必须在 import swm/hydra 之前绑定
    if name in sys.modules: continue
    spec = importlib.util.spec_from_file_location(name, os.path.join(PR, f"{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m)

import numpy as np, torch
from stable_worldmodel.wm.utils import load_pretrained

MEAN = np.array([0.485, 0.456, 0.406], np.float32); STD = np.array([0.229, 0.224, 0.225], np.float32)

def norm_panel(img224):
    x = img224.astype(np.float32) / 255.0
    return ((x - MEAN) / STD).transpose(2, 0, 1)

def synthetic_obs(step, size=224):
    img = np.zeros((3, size, size), np.float32)
    u = min(1.0, step / 12.0)
    x = int(0.22 * size + u * 0.50 * size); y = int(0.28 * size + u * 0.38 * size)
    img[:, max(0, y-12):y+12, max(0, x-12):x+12] = 1.0
    gx = gy = int(0.82 * size)
    img[1, max(0, gy-9):gy+9, max(0, gx-9):gx+9] = 1.0
    return img

def frames_from_video(path, n):
    import cv2
    cap = cv2.VideoCapture(path); out = []
    while True:
        ok, f = cap.read()
        if not ok: break
        out.append(f)
    cap.release()
    if len(out) < 3: raise SystemExit(f"视频帧数不足: {len(out)}")
    idx = list(range(0, len(out) - 2, max(1, len(out) // n)))[:n]
    print(f"视频 {len(out)} 帧, 取窗 {idx}")
    pan = []
    for i in idx:
        w = [norm_panel(cv2.resize(out[i+k][18:238, 18:238][:, :, ::-1], (224, 224))) for k in range(3)]
        pan.append(np.stack(w))
    return np.stack(pan), idx          # [N,3,3,224,224]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", default="recovery_delta_full_pusht_s3072")
    ap.add_argument("--video", default="/home/ubuntu/zmax/zmax_data/l4_ab/intact_results/videos/pusht_seed0/env_0.mp4")
    ap.add_argument("--n", type=int, default=16)
    a = ap.parse_args()

    model = load_pretrained(a.policy).eval()
    if os.path.exists(a.video):
        px, idx = frames_from_video(a.video, a.n)
    else:
        print("[warn] 视频不存在, 用合成观测兜底(数值不代表真实口径)")
        idx = list(range(a.n)); px = np.stack([np.stack([synthetic_obs(i+k) for k in range(3)]) for i in idx])

    with torch.no_grad():
        info = {"pixels": torch.from_numpy(px), "action": torch.zeros(len(px), 3, 10)}
        Z = model.encode(info)["emb"][:, -1].numpy()

    N, D = Z.shape
    print(f"\nz {Z.shape}  |z| {np.linalg.norm(Z, axis=1).mean():.2f}")
    sd = Z.std(0)
    print(f"逐维 mean {Z.mean():+.4f} std {sd.mean():.4f} ({sd.min():.3f}~{sd.max():.3f}) |max| {np.abs(Z).max():.2f} 非零维 {int((sd>1e-3).sum())}/{D}")

    Zc = Z - Z.mean(0)
    U, S, Vt = np.linalg.svd(Zc, full_matrices=False)
    var = S**2 / (S**2).sum()
    print(f"谱 PC1 {var[0]:.1%} | PC1+2 {var[:2].sum():.1%} | PC1..3 {var[:3].sum():.1%} | 前10 {var[:10].sum():.1%}")
    print(f"参与比 {(S**2).sum()**2/((S**2)**2).sum():.1f} (上限={N}样本)")

    steps = np.linalg.norm(np.diff(Z, axis=0), axis=1)
    print(f"相邻步长 {steps.mean():.2f}±{steps.std():.2f} (min {steps.min():.2f} max {steps.max():.2f})")
    for g in (1, 2, 4, 8, N - 1):
        c = [float(Z[i] @ Z[i+g] / (np.linalg.norm(Z[i]) * np.linalg.norm(Z[i+g]))) for i in range(N - g)]
        print(f"  间隔 {g:2d} 余弦 {np.mean(c):+.3f}")

    gaps = np.array([abs(idx[i]-idx[j]) for i in range(N) for j in range(i+1, N)])
    dd = np.array([np.linalg.norm(Z[i]-Z[j]) for i in range(N) for j in range(i+1, N)])
    print(f"corr(帧间隔, 潜距离) {np.corrcoef(gaps, dd)[0,1]:+.3f}")

    def dev(w):
        ch = w[-1] - w[0]; L2 = ch @ ch
        if L2 < 1e-9: return 0.0
        t = np.clip(((w - w[0]) @ ch) / L2, 0, 1)
        return float(np.linalg.norm(w - (w[0] + t[:, None] * ch), axis=1) / np.sqrt(L2))[1:-1].max()
    for h in (2, 3, 5, 8):
        if N > h:
            print(f"窗长 {h+1} 帧: 中间点最大偏离弦 {np.mean([dev(Z[i:i+h+1]) for i in range(N-h)]):.1%}")

if __name__ == "__main__":
    main()

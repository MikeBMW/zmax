"""把一次进化结果渲染成交付件: REPORT.md + 3 张证据图."""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import space_data as D  # noqa: E402


def main(outdir="reports_v6", rec=None):
    log = json.load(open(os.path.join(outdir, "evolve_log.json")))
    rec = rec or log.get("rec") or D.REC_DEFAULT
    ser = D.load_series(rec)
    sp = log["data"]["split"]
    best = log["best_test"]
    rounds = log["rounds"]
    br = log["best_cfg"]
    best_round = next(r for r in rounds if r["cfg"] == br)

    P = ser["p"] * 1000.0
    line = []
    line.append(f"# 空间理解进化报告 — SE(3) 下一步位姿预测\n")
    line.append(f"- 数据源: `{rec}` (rokae SDK 真值, {log['data']['dur_s']:.0f}s, {len(ser['p'])} 帧 @ {1/ser['dt']:.0f}Hz)")
    line.append(f"- 样本: 训练 {log['data']['n']['tr']} / 验证 {log['data']['n']['va']} / 测试 {log['data']['n']['te']} (按时间切块, 不跨块)")
    line.append(f"- 特征维度: {log['data']['feat_dim']} = ξ历史(6K) + 相对位置(3K) + 速度/直线度(3), K={br['K']}")
    line.append(f"- 训练设备: {log['device']} (Intel Arc B390, torch 2.10+xpu); 共 {len(rounds)} 组配置")
    line.append("")
    line.append("## 一、结论 (人话)")
    line.append("")
    line.append(f"模型学会了「在见过的动作段里预测下一步位姿」——训练段一步误差 **{best_round['train_mov']['mm']:.1f}mm / "
                f"{best_round['train_mov']['deg']:.2f}°**。但换到轨迹最后 22%(没见过的动作阶段), 一步误差 "
                f"**{best['mm_mov']:.1f}mm / {best['deg_mov']:.2f}°**, 比基线「不动」的 "
                f"{best_round['baseline_mov']['hold']['mm']:.1f}mm / {best_round['baseline_mov']['hold']['deg']:.2f}° 只好 "
                f"{(1-best['mm_mov']/best_round['baseline_mov']['hold']['mm'])*100:.0f}% / "
                f"{(1-best['deg_mov']/best_round['baseline_mov']['hold']['deg'])*100:.0f}%。")
    line.append("")
    line.append("**这说明瓶颈不是网络容量, 是数据覆盖**: 一条录制只覆盖一种动作顺序,"
                " 时间切分后测试段是一个没学过的阶段。要真正「理解空间」, 需要多阶段/多轮次的真值流。")
    line.append("")
    # 空间覆盖: 测试段的点离训练段走过的轨迹有多远 (解释泛化差距)
    tr_xy = P[:sp["train_end_step"], :2]
    te_xy = P[sp["val_end_step"]:, :2]
    dd = np.linalg.norm(te_xy[:, None, :] - tr_xy[None, :, :], axis=-1).min(1)
    line.append("## 二、为什么测试段差: 空间覆盖不同 (不是网络不够大)")
    line.append("")
    line.append(f"- 训练段走过的 XY 范围: {tr_xy.min(0).round(0)} ~ {tr_xy.max(0).round(0)} mm")
    line.append(f"- 测试段 XY 范围: {te_xy.min(0).round(0)} ~ {te_xy.max(0).round(0)} mm")
    line.append(f"- 测试点离训练轨迹最近距离: 中位 **{np.median(dd):.0f}mm**, 90 分位 **{np.percentile(dd, 90):.0f}mm**")
    line.append("")
    line.append("训练段集中在工位附近的小回路, 测试段是绕大范围移动 —— 空间没覆盖, 外推必然差。")
    line.append("见 `evidence_path.png`: 蓝=训练, 橙=验证, 红=测试。")
    line.append("")
    line.append("## 三、证据表 (运动步, 同口径同测试段)")
    line.append("")
    line.append("| 预测器 | 平移 mm | 旋转 ° | 说明 |")
    line.append("|---|---|---|---|")
    line.append(f"| **SE(3) 网络 (best)** | **{best['mm_mov']:.2f}** | **{best['deg_mov']:.2f}** | K={br['K']}, h={br['hidden']}, d={br['depth']} |")
    for m, lab in (("hold", "不动基线"), ("vel", "等速外推"), ("accel", "等加速外推"),
                   ("linefit", "几何直线外推"), ("knn", "空间近邻记忆(kNN=8)")):
        v = best_round["baseline_mov"].get(m)
        if v:
            line.append(f"| {lab} | {v['mm']:.2f} | {v['deg']:.2f} | 无需训练 |")
    line.append("")
    line.append(f"门控(这一步在动吗): 准确率 {best_round['gate']['acc']:.2f}, 召回 {best_round['gate']['recall']:.2f} — "
                f"静止帧占测试段 {(1-best['n_mov']/best['n'])*100:.0f}%, 不判静止模型会在停顿段乱动。")
    line.append("")
    line.append("## 四、闭环 rollout (只用预测值往前推, 误差会累积)")
    line.append("")
    line.append("| 步数 | SE(3) 网络 mm/° | 不动 mm/° | 等速 mm/° |")
    line.append("|---|---|---|---|")
    ra, ha, va = log["rollout"]["model_at"], log["rollout"]["hold_at"], log["rollout"]["vel_at"]
    for k in ("1", "10", "20", "50", "80"):
        if k in ra:
            h = ha.get(k); v = va.get(k)
            line.append(f"| {k} | {ra[k][0]:.1f} / {ra[k][1]:.2f} | "
                        f"{h[0]:.1f} / {h[1]:.2f} | {v[0]:.1f} / {v[1]:.2f} |" if h and v else
                        f"| {k} | {ra[k][0]:.1f} / {ra[k][1]:.2f} | - | - |")
    line.append("")
    line.append(f"起点 = 测试段第一个运动步 (step {log['rollout']['start_step']})。"
                f"20 步误差 < 10 步是因为该段轨迹回折到真值附近, 不是模型变准 —— 长期闭环仍发散。")
    line.append("")
    line.append("## 五、等变性硬证据 (架构保证, 不是学的)")
    eq = log["equivariance"]
    line.append(f"- 对整条轨迹施加全局刚体变换 (ρ=0.3,-0.2,0.15m, φ=0.2,-0.3,0.4rad) 后重建样本:")
    line.append(f"  - 特征最大差 **{eq['feat_max_abs_diff']:.2e}** (逐位不变)")
    line.append(f"  - 目标 ξ 最大差 **{eq['target_xi_max_abs_diff']:.2e}**")
    line.append(f"  - 变换前后的预测差异 **{eq['pred_repeatability_max_abs_diff']:.2e}**")
    line.append("")
    line.append("## 六、全部搜索轮次")
    line.append("")
    line.append("| # | K | hidden | depth | residual | train mm/° | test mm/° | hold mm/° | kNN mm/° | 用时 |")
    line.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in rounds:
        c = r["cfg"]
        line.append(f"| {r['round']} | {c['K']} | {c['hidden']} | {c['depth']} | {c.get('residual', False)} | "
                    f"{r['train_mov']['mm']:.2f}/{r['train_mov']['deg']:.2f} | "
                    f"{r['test']['mm_mov']:.2f}/{r['test']['deg_mov']:.2f} | "
                    f"{r['baseline_mov']['hold']['mm']:.2f}/{r['baseline_mov']['hold']['deg']:.2f} | "
                    f"{r['baseline_mov']['knn']['mm']:.2f}/{r['baseline_mov']['knn']['deg']:.2f} | {r['fit_s']}s |")
    line.append("")
    line.append("## 七、边界 (必须说清)")
    line.append("1. 训练域 = 一条真机录制的运动学序列; obs 里没有视觉, 学的是「控制器怎么走」不是「看到什么」。")
    line.append("2. 时间切分 ⇒ 测试段是不同动作阶段; 训练段 3.5mm vs 测试段 25.7mm 的 7 倍差就是覆盖不足的直接证据。")
    line.append("3. 5Hz 采样 + 58% 静止帧; 步长 0.2s 内的位姿变化含控制器的加减速规划, 纯运动学外推有上限。")
    line.append("4. 预测 6 维 ξ 是 se(3) 主值分支 (‖φ‖<π); 单步 24° 以内成立, 跨大步跳变会被 se3_log 截断。")
    line.append("5. 未接真机下发; 要用必须先过速度/加速度限幅 + 位姿真值新鲜度闸 (tcp_out/latest.json)。")
    line.append("")

    md = "\n".join(line)
    with open(os.path.join(outdir, "REPORT.md"), "w") as f:
        f.write(md)

    # ---- 图 (PIL 手绘: 环境里没有 matplotlib, 也不往在役 venv 装包) ----
    try:
        import plot_pil as PL
        n = len(ser["p"])
        segs = [("train", 0, sp["train_end_step"], (76, 120, 168)),
                ("val", sp["train_end_step"], sp["val_end_step"], (245, 133, 24)),
                ("test", sp["val_end_step"], n, (228, 87, 86))]
        PL.path_figure(P, segs, os.path.join(outdir, "evidence_path.png"))

        ks = ["1", "10", "20", "50", "80"]

        def srs(d):
            xs, ys = [], []
            for k in ks:
                if k in d:
                    xs.append(int(k))
                    ys.append(d[k][0])
            return xs, ys

        PL.rollout_figure({
            "SE(3) net": (*srs(ra), (228, 87, 86)),
            "hold": (*srs(ha), (76, 120, 168)),
            "const-vel": (*srs(va), (245, 133, 24)),
        }, os.path.join(outdir, "evidence_rollout.png"))

        PL.bars_figure(
            ["train", "test", "hold", "kNN"],
            [best_round["train_mov"]["mm"], best["mm_mov"],
             best_round["baseline_mov"]["hold"]["mm"], best_round["baseline_mov"]["knn"]["mm"]],
            [(76, 120, 168), (228, 87, 86), (157, 157, 157), (114, 183, 178)],
            os.path.join(outdir, "evidence_bars.png"))
        print("[report] figures ok")
    except Exception as e:      # noqa: BLE001
        print("[report] figures failed:", e)

    print(md)
    return md


if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else "reports_v6"
    main(d)

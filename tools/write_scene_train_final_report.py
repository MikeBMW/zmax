import json, os, time
R="/home/ubuntu/zmax"
tr=json.load(open(os.path.join(R,"reports","scene_lora2_dit_20261218_130851.json")))
sv=json.load(open(os.path.join(R,"reports","service_flow_scene_eval.json")))
lm=json.load(open(os.path.join(R,"zmax_data/stable-wm-cache/checkpoints/intact_scene_lora2/meta.json")))
dm=json.load(open(os.path.join(R,"zmax_data/stable-wm-cache/checkpoints/intact_scene_dit/meta.json")))
out={
 "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
 "task": "train real LoRA2 + DiT conditional injection on /space/tray/scene data and deploy into /space/model/api/intact chain",
 "data": tr["data"] | {"source": {"ik":"zmax_data/scene_train/ik.json (真实 /space/tray/scene/ik.json 导出)",
                                  "plan":"zmax_data/scene_train/plan.json",
                                  "images":"zmax_data/scene_train/images/ (2676 张顶视 224x224 JPEG, Three.js 场景同页渲染)",
                                  "actions":"6 关节增量 rad + 夹爪(0/1) + 0 pad = 8D, H=8; 所有样本来自场景 FK/关键帧轨迹(非真机遥测), 左右臂分别采样"}},
 "lora2": {"trained": True, "targets": lm.get("targets"), "r": lm.get("r"), "alpha": lm.get("alpha"),
           "injected_layers": lm.get("lora_injected_layers"), "trainable_params": lm.get("trainable_params"),
           "train_samples": lm.get("train_samples"), "val_samples": lm.get("val_samples"),
           "adapter_path": lm.get("adapter_path"), "merged_weights": lm.get("merged_weights"),
           "merged_load_verified": True, "merged_load_note": "INTACT_POLICY=intact_scene_lora2 runtime loaded=True (checkpoint has weights.pt+config.json only)",
           "base_key_count": lm.get("base_key_count"), "merged_key_count": lm.get("merged_key_count"),
           "adapter_vs_merged_max_diff": lm.get("adapter_vs_merged_max_diff"),
           "metrics": {"val_mse": lm.get("val_mae_deg") if False else tr["lora2"].get("val_mse"),
                       "val_mae_deg": lm.get("val_mae_deg"), "val_grip_acc": lm.get("val_grip_acc"),
                       "baselines_single_step_deg": tr["lora2"].get("baselines_single_step"),
                       "honest_note": "LoRA2 单步关节 MAE 与 zero 基线基本持平(11.60° vs 11.61°), 夹爪准确率 98.9%; 单步动作从 q0/qg 到下一增量本身歧义大, 线性岭回归下界 ~11.31°; 真正动作精度由 DiT 动作块承担"}},
 "dit": {"trained": True, "weights": dm.get("meta") and os.path.join(R,"zmax_data/stable-wm-cache/checkpoints/intact_scene_dit/weights.pt"),
         "config": dm.get("config"), "cond_spec": dm.get("cond_spec"),
         "target": dm.get("meta",{}).get("target"), "best_epoch": dm.get("meta",{}).get("epoch"),
         "val_flow_mse": dm.get("meta",{}).get("val_flow_mse"),
         "offline_k1_val_metrics": tr["dit"].get("metrics"),
         "offline_baselines_chunk": tr["dit"].get("baselines_chunk"),
         "conditioning_ablation_k1": {"true": tr["dit"]["conditioning"]["true"],
                                       "zero_cond": tr["dit"]["conditioning"]["zero_cond"],
                                       "shuffled_cond": tr["dit"]["conditioning"]["shuffled_cond"],
                                       "max_abs_action_diff_true_vs_zero": tr["dit"]["conditioning"]["max_abs_action_diff_true_vs_zero"],
                                       "max_abs_action_diff_true_vs_shuf": tr["dit"]["conditioning"]["max_abs_action_diff_true_vs_shuf"]},
         "deployed_service_eval_k8_30val": sv,
         "deployed_endpoint": "POST /space/model/api/intact/chain/flow {\"scene_input\":{\"hist\":[3 paths],\"goal\":path,\"skill_ctx\":[...],\"prev_action\":[...],\"q0\":[...]},\"n_samples\":8,\"steps\":16,\"seed\":0}",
         "deployed_default_ensemble": 8,
         "deployed_latency_ms_mean": sv.get("service_ms_mean"),
         "service_action_head_note": "服务 /chain/flow 真前向: 真图经 INTACT ViT 编码 z_t/z_prev/z_goal → skill_ctx + prev_action + manifold6(v5 真权重) → DiT adaLN 条件注入 → 相对 q0 累积轨迹 → 差分动作块; 无伪造张量; 默认链输入(mm_v6 且无 skill_ctx)会返回 out_of_domain=true 警告"},
 "chain_hooks": {"VEH.5.437": "/space/model/api/intact/chain/lora (LoRA2 真权重已落地)",
                  "VEH.5.348": "/space/model/api/intact/chain/flow (DiT 条件注入动作块)",
                  "run_hooked": "18 nodes ok, ~6s; evidence reports/run_hooked_lora2_dit.json",
                  "hook_file": "zmax_data/state_space_hooks.json"},
 "caveats": ["训练/评测数据来自 /space/tray/scene 的 IK 关键帧 + 顶视渲染帧, 不是真机采集; 结论只对场景 FK 口径成立",
             "LoRA2 单步关节精度未显著优于 zero 基线; 夹爪准确率 98.9%; DiT 动作块部署指标 chunk MAE 4.43° / 8步终点误差 5.47° (30 个 val 样本, K=8)",
             "DiT 在 mm_v6 通用链输入上属于域外, 默认 /chain/flow 无 scene_input 时已标 out_of_domain=true, 不应据此宣称真机精度",
             "未动真机, 未接伺服, 未做真机安全验证"],
 "reports": ["reports/scene_lora2_dit_20261218_130851.json", "reports/scene_lora2_dit_report.json",
             "reports/service_flow_scene_eval.json", "reports/run_hooked_lora2_dit.json",
             "reports/scene_lora2_dit_train.log", "reports/scene_capture_s1.log"],
}
for k in ("ts",): pass
json.dump(out, open(os.path.join(R,"reports","scene_lora2_dit_final.json"),"w"), indent=2, ensure_ascii=False)
print(json.dumps({"lora2_val_mae_deg": out["lora2"]["metrics"]["val_mae_deg"], "lora2_grip": out["lora2"]["metrics"]["val_grip_acc"],
                  "dit_k1": out["dit"]["offline_k1_val_metrics"], "dit_k8": sv, "merge_diff": out["lora2"]["adapter_vs_merged_max_diff"]}, ensure_ascii=False, indent=1))

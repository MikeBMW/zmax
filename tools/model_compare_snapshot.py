#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SmolVLA vs INTACT 模块拆解数据快照 — 真源 = 实际权重文件.

输出 zmax_data/ss_live/model_compare.json：
  · 每个模块 params 由 checkpoint 张量 numel 实算（不估算）
  · SmolVLA 计入当前部署的 scene head (含 l4_cond_proj)，视觉得分与 LeWM 共用只计一次
  · INTACT 用当前部署的 intact_scene_vit_r/weights.pt (LoRA r16 已合并)
页面 /space/tensor/MODELS 只读这个 JSON；换 ckpt 后重跑本脚本即可。
"""
from __future__ import annotations

import json
import os
import time
from safetensors import safe_open
import torch

ROOT = "/home/ubuntu/zmax"
SMOL_DIR = os.path.join(ROOT, "outputs/train/smolvla_lew_v10_1h/checkpoints/004000/pretrained_model")
SMOL_HEAD = os.path.join(ROOT, "zmax_data/stable-wm-cache/checkpoints/smolvla_scene_head_vit_left/action_model.pt")
INTACT_CKPT = os.path.join(ROOT, "zmax_data/stable-wm-cache/checkpoints/intact_scene_vit_r/weights.pt")
OUT = os.path.join(ROOT, "zmax_data/ss_live/model_compare.json")


def sum_safetensors(path, prefix):
    tot = 0
    with safe_open(path, framework="pt") as f:
        for k in f.keys():
            if k.startswith(prefix):
                tot += int(f.get_tensor(k).numel())
    return tot


def smol_modules():
    p = os.path.join(SMOL_DIR, "model.safetensors")
    vision = sum_safetensors(p, "model.le_world_model.vision_encoder.")
    text = sum_safetensors(p, "model.smolvlm.vlm.model.text_model.")
    connector = sum_safetensors(p, "model.smolvlm.vlm.model.connector.")
    lm_head = sum_safetensors(p, "model.smolvlm.vlm.lm_head.")
    expert = sum_safetensors(p, "model.smolvlm.lm_expert.")
    lew_pred = sum_safetensors(p, "model.le_world_model.predictor.")
    lew_enc = (sum_safetensors(p, "model.le_world_model.action_encoder.")
               + sum_safetensors(p, "model.le_world_model.projector."))
    head = torch.load(SMOL_HEAD, map_location="cpu", weights_only=False)
    action = sum(int(v.numel()) for v in head["state_dict"].values())
    mods = [
        {
            "key": "vision", "name": "Vision Encoder", "slot": [0, 0], "group": "encoder",
            "params": vision, "path": "model.le_world_model.vision_encoder.*",
            "structure": "SigLIP ViT · 12 层 · 768d · 12 头 · patch16 · 运行时 64×64",
            "detail": "SigLIP ViT（VLM 与 LeWM 共用同一份权重，参数量只计一次）· 12 层 · 768d · 12 头 · patch16 · 运行时缩放到 64×64",
        },
        {
            "key": "connector", "name": "VLM Connector", "slot": [1, 0], "group": "projection",
            "params": connector, "path": "model.smolvlm.vlm.model.connector.*",
            "structure": "modality_projection · 768×4×4 → 960",
            "detail": "modality_projection：SigLIP 输出经 pixel-shuffle 4×4（768×16=12,288）线性投到 VLM 文本宽度 960",
        },
        {
            "key": "text", "name": "VLM Text Backbone", "slot": [2, 0], "group": "language",
            "params": text, "path": "model.smolvlm.vlm.model.text_model.*",
            "structure": "32 层 · 960d · 15 头 (KV 5) · 词表 49,280",
            "detail": "SmolVLM2-500M-Video-Instruct 的 VLlama3 文本解码器 · 32 层 · 960d · 15 头 / KV 5 · embed_tokens + 32 blocks + norm",
        },
        {
            "key": "lm_head", "name": "LM Head", "slot": [3, 0], "group": "language",
            "params": lm_head, "path": "model.smolvlm.vlm.lm_head.*",
            "structure": "线性语言头 · 960 → 49,280",
            "detail": "VLM 输出语言头 · 960 × 49,280（独立权重）· 推理时只取 hidden states，此头仍计入部署权重",
        },
        {
            "key": "expert", "name": "SmolVLA Expert", "slot": [3, 1], "group": "language",
            "params": expert, "path": "model.smolvlm.lm_expert.*",
            "structure": "32 层 · hidden 480 · mlp 1280 · 宽度 0.5×VLM",
            "detail": "SmolVLA 专家层 · 32 层 · hidden 480（VLM 960 的 0.5×）· mlp 1280 · 权重已加载；当前推理 _get_multimodal_embeds 直调 vlm.hidden_states[-1]，未走 lm_expert 前向（旁路，虚线）",
        },
        {
            "key": "action", "name": "Action Head · DiT-B", "slot": [2, 1], "group": "action",
            "params": action, "path": "smolvla_scene_head_vit_left/action_model.pt",
            "structure": "DiT-B 1 block · 12 头×64d=768 · cross 960 · flow 2 步",
            "detail": "DiT-B 动作头（含场景 head 叠加的 l4_cond_proj 39→960）· 1 个 transformer block · 12 头×64d=768 · cross-attn 960 · 动作 7×4 · state 39 · flow matching 2 步",
        },
        {
            "key": "lew_pred", "name": "LeWM Predictor", "slot": [1, 1], "group": "predictor",
            "params": lew_pred, "path": "model.le_world_model.predictor.*",
            "structure": "ARPredictor · 6 层 · 192d · 8 头×24d · mlp 768",
            "detail": "LeWM ARPredictor（世界模型）· 6 层 · 192d · 8 头 × 24d · mlp 768 · 2 帧 · 以 action embedding 为条件做 AdaLN 潜在预测",
        },
        {
            "key": "lew_enc", "name": "LeWM Action/Projector", "slot": [0, 1], "group": "projection",
            "params": lew_enc, "path": "model.le_world_model.{action_encoder,projector}.*",
            "structure": "Embedder 4→768→192 + projector 192→192",
            "detail": "LeWM Action Embedder（4→768→192）+ projector（192→192）；训练时预测下一帧 SigLIP 潜在，推理只作辅助",
        },
    ]
    return mods, "SmolVLA + LeWM", os.path.relpath(SMOL_DIR, ROOT)


def intact_modules():
    sd = torch.load(INTACT_CKPT, map_location="cpu", weights_only=False)
    def s(pref):
        return sum(int(v.numel()) for k, v in sd.items() if k.startswith(pref))
    mods = [
        {
            "key": "encoder", "name": "Vision Encoder", "slot": [0, 0], "group": "encoder",
            "params": s("encoder."), "path": "encoder.*",
            "structure": "ViT-Tiny/14 · 12 层 · 192d · 3 头 · 224→16×16",
            "detail": "INTACT Vision Encoder · ViT-Tiny/14 · 12 层 · 192d · 3 头 · 224×224 → 16×16 patch + CLS = 257 token · 取 CLS 192d",
        },
        {
            "key": "projector", "name": "Projector", "slot": [1, 0], "group": "projection",
            "params": s("projector."), "path": "projector.*",
            "structure": "MLP 192→2048→192 · BatchNorm1d",
            "detail": "Projector MLP · 192→2048→192 · BatchNorm1d + GELU · 将 encoder CLS 投到 192d 嵌入 z_t（当前图 z_t 与参考 goal 图 z_goal 共用此路径）",
        },
        {
            "key": "predictor", "name": "Predictor · AR", "slot": [2, 0], "group": "predictor",
            "params": s("predictor."), "path": "predictor.*",
            "structure": "ARPredictor · 6 层 · 16 头×64d · mlp 2048 · 3 帧",
            "detail": "ARPredictor 条件 Transformer · 6 层 · 16 头 × 64d · mlp 2048 · 3 帧 · 192→192 · 条件 = action_encoder 输出；世界模型旁路，不直接进 intent actor",
        },
        {
            "key": "pred_proj", "name": "Pred Projector", "slot": [3, 0], "group": "projection",
            "params": s("pred_proj."), "path": "pred_proj.*",
            "structure": "MLP 192→2048→192 · BatchNorm1d",
            "detail": "Pred projector MLP · 192→2048→192 · BatchNorm1d + GELU · 将 predictor 输出投回 192d（世界模型旁路）",
        },
        {
            "key": "actor", "name": "Intent Action Actor", "slot": [1, 1], "group": "action",
            "params": s("intent_actor."), "path": "intent_actor.*",
            "structure": "4 槽特征 + skill 32 · 3 层 MLP 1024 · 8D 动作",
            "detail": "IntentActionActor · 4 槽特征 [z_t, Δz, z_t⊙Δz, A(a_prev)] + skill_ctx 24→32 · 3 层 MLP（hidden 1024）· 输出 mean/log_std × 8 · 当前 LoRA r16 已合并",
        },
        {
            "key": "action_encoder", "name": "Action Encoder", "slot": [2, 1], "group": "action",
            "params": s("action_encoder."), "path": "action_encoder.*",
            "structure": "Embedder 8→768→192 · prev_action 8D",
            "detail": "INTACT action_encoder（Embedder）· prev_action 8D → patch_embed 1×1 → 8→768→192 · 给 actor 提供上一拍动作嵌入，同时作为 predictor 条件",
        },
    ]
    return mods, "INTACT-JEPA", os.path.relpath(INTACT_CKPT, ROOT)


def main():
    sm, sm_name, sm_path = smol_modules()
    im, im_name, im_path = intact_modules()
    sm_total = sum(m["params"] for m in sm)
    im_total = sum(m["params"] for m in im)
    for mods, total in ((sm, sm_total), (im, im_total)):
        for m in mods:
            m["share"] = m["params"] / float(total)
            m["params_m"] = round(m["params"] / 1e6, 3)
    out = {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source": "真实 checkpoint 张量 numel 实算 (tools/model_compare_snapshot.py)",
        "models": [
            {
                "id": "smolvla", "name": sm_name, "total_params": sm_total,
                "total_m": round(sm_total / 1e6, 3), "source_path": sm_path,
                "note": "VLM 500M + SmolVLA expert + DiT action + LeWM；SigLIP 权重与 LeWM 共用只计一次；action 计当前 scene head (含 l4_cond +37,440)",
                "edges": [
                    {"from": "vision", "to": "connector", "kind": "main", "bend": 0},
                    {"from": "connector", "to": "text", "kind": "main", "bend": 0},
                    {"from": "text", "to": "action", "kind": "main", "bend": 0},
                    {"from": "text", "to": "lm_head", "kind": "aux", "bend": 0},
                    {"from": "text", "to": "expert", "kind": "aux", "bend": -12},
                    {"from": "vision", "to": "lew_enc", "kind": "aux", "bend": 0},
                    {"from": "lew_enc", "to": "lew_pred", "kind": "aux", "bend": 0},
                ],
                "modules": sm,
            },
            {
                "id": "intact", "name": im_name, "total_params": im_total,
                "total_m": round(im_total / 1e6, 3), "source_path": im_path,
                "note": "ViT-Tiny encoder + ARPredictor + IntentActionActor + projector/pred_proj；intent_actor/action_encoder 的 LoRA r16 已合并进 weights.pt",
                "edges": [
                    {"from": "encoder", "to": "projector", "kind": "main", "bend": 0},
                    {"from": "projector", "to": "actor", "kind": "main", "bend": 0},
                    {"from": "action_encoder", "to": "actor", "kind": "main", "bend": 0},
                    {"from": "projector", "to": "predictor", "kind": "aux", "bend": 0},
                    {"from": "action_encoder", "to": "predictor", "kind": "aux", "bend": 0},
                    {"from": "predictor", "to": "pred_proj", "kind": "aux", "bend": 0},
                ],
                "modules": im,
            },
        ],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    print("WROTE", OUT)
    print("SmolVLA total", sm_total, f"({sm_total/1e6:.3f}M)")
    for m in sm:
        print(f"  {m['params']:>12,} {m['params']/1e6:8.3f}M {m['share']*100:5.1f}% {m['name']}")
    print("INTACT total", im_total, f"({im_total/1e6:.3f}M)")
    for m in im:
        print(f"  {m['params']:>12,} {m['params']/1e6:8.3f}M {m['share']*100:5.1f}% {m['name']}")


if __name__ == "__main__":
    main()

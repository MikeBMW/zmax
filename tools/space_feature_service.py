#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space 功能清单服务 — 挂 8888 /space 既有入口，不新开端口。

结构（2026-12-24 老倪定）：第一层 工艺 → 第二层 功能 → 第三层 服务
  1) 工艺: 场景流程 (FLOW-S900-01/02)
  2) 功能: 平台能力(工程库 functions 表) + 场景功能(scene_marvin_900_feature_list.md)
  3) 服务: 算法 / 策略 / 学习 / 数据 / 接口服务
  自动调度/技能编排 (原 SVC-ALG-ORCH-01) 已合并到第二层 FN-SYS1-PLAN-ORCH-01;
  上料/翻转/换盘/换夹属于第二层执行类功能 FN-SYS0-EXEC-*, 不在第三层单列执行服务。
"""
import json
import os
import sqlite3
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(REPO, "data", "database", "zmax", "zmax_engineering.db")
SCENE_MD = os.path.join(REPO, "docs", "3-天玑-能力功能", "scene_marvin_900_feature_list.md")

SYSTEM_LABEL = {
    "sys2": "System 2 认知决策",
    "sys1": "System 1 动作执行",
    "sys0": "System 0 基石执行",
    "plat": "平台支撑",
}

# 第三层：服务（算法 / 数据 / 接口）
SERVICES = [
    {"svc_id": "SVC-ALG-YOLO-01", "name": "YOLO 光模块检测与归槽算法服务", "svc_type": "algorithm",
     "svc_type_label": "算法服务", "endpoint": "POST /space/tray/scene/yolo_vision · GET /space/model/yolo",
     "source": "tools/space_tray_scene_page.py :: visionYoloScan / visionFromYolo + tools/space_state_space_service.py :: _vision_map + tools/space_yolo_page.py + yolo_tray_mod3d_pose.pt",
     "used_by": "FN-SYS0-PERC-PAN-01, FN-SYS0-PERC-TRAY-01, FN-SYS0-PERC-SRC-01, FN-SYS0-PERC-TRAYSLOT-01, VEH.5.252",
     "status": "在役（场景页每拍 YOLO + 状态空间 VEH.5.501→VEH.5.252）",
     "note": "ringF/ringB 两路，单类 module；3D box 按固定槽位归槽（xy≤14mm）"},
    {"svc_id": "SVC-ALG-OBJECT-01", "name": "场景对象视觉感知算法服务（桌子/翻转电机/治具）", "svc_type": "algorithm",
     "svc_type_label": "算法服务", "endpoint": "POST /space/tray/scene/object_vision",
     "source": "tools/scene_object_perception.py（经典 CV：HSV 色彩分割 + 轮廓/暗块聚类 + 金属叉 ROI；topall 800×450 帧）",
     "used_by": "FN-SYS0-PERC-TABLE-01, FN-SYS0-PERC-FLIP-01, FN-SYS0-PERC-TOOLCH-01",
     "status": "在役（topall 帧：2 桌 / 2 翻转电机 / 2 治具；黄桌方盘已删除，方盘/Tray 归槽改由 YOLO3D）", "note": "真实像素算法，不读 scene.json；遮挡/裁切帧返回空列表"},
    {"svc_id": "SVC-ALG-ACTION-01", "name": "摆盘动作序列规划服务", "svc_type": "algorithm",
     "svc_type_label": "算法服务", "endpoint": "POST /space/plan/task_plan (mode=action_seq)",
     "source": "tools/space_tray_action_plan.py（action_sequence：red_single / red_ee4 / green_single / green_ee4）",
     "used_by": "FN-SYS1-PLAN-TASK-01", "status": "在役（VEH.5.267 主功能）",
     "note": "只输出声明式 actions 序列（move/pitch/flip_theta/attach_carry/release_slot/release_batch_slots/piece 等）；不直接算关节 qs，不下发"},
    {"svc_id": "SVC-ALG-PLAN-01", "name": "摆盘轨迹规划服务", "svc_type": "algorithm",
     "svc_type_label": "算法服务", "endpoint": "POST /space/plan/task_ik (mode=arm_batch / arm_traj) · /space/plan",
     "source": "tools/space_tray_scene_traj.py（plan_arm / arm_traj / arm_batch / IK / 避障 / 关节插值）+ tools/space_plan_service.py",
     "used_by": "FN-SYS1-PLAN-TASK-01, VEH.5.261", "status": "在役（挂载到 VEH.5.261）",
     "note": "按动作序列的 move 目标/场景槽位解 IK、避障并生成关节轨迹 qs；另有 /space/plan/task_plan(alt_piece) 保留任务槽位分配"},
    {"svc_id": "SVC-ALG-EXEC-01", "name": "摆盘运动执行控制算法服务", "svc_type": "algorithm",
     "svc_type_label": "算法服务", "endpoint": "/space/skill/exec + /space/plan/ik/scene900/{state,command,reset}",
     "source": "tools/space_exec_service.py + tools/scene900_merged_service.py",
     "used_by": "FN-SYS0-EXEC-MOTION-01, VEH.5.271", "status": "仿真边界；real_send=false / real_motion=true 拒绝",
     "note": "统一动作执行器(joint/tcp/action) + Three.js 场景执行接口；默认不下发真机"},
    {"svc_id": "SVC-ALG-FLIP-01", "name": "自动翻转 SK13 算法服务", "svc_type": "algorithm",
     "svc_type_label": "算法服务", "endpoint": "/space/skill/flip · /space/skill/flip/health",
     "source": "tools/space_flip_service.py（VEH.5.268）",
     "used_by": "FN-SYS0-EXEC-FLIP-01", "status": "在役（挂载到 VEH.5.268；仿真契约 real_send=False）",
     "note": "吸盘放上翻转电机→翻 180°→再吸起→tray；支持单件/4 件批次"},
    {"svc_id": "SVC-ALG-ORCH-01", "name": "总调度 Orchestrator 工序编排服务", "svc_type": "algorithm",
     "svc_type_label": "算法服务", "endpoint": "/space/skill/orchestrate · /space/skill/orchestrate/last.json",
     "source": "tools/space_orchestrator_service.py（VEH.5.522）",
     "used_by": "FN-SYS1-PLAN-ORCH-01, FLOW-S900-01", "status": "在役（VEH.5.522 主功能；单实例/阶段台账）",
     "note": "task=auto|cycle|vision|red|green，按 vision→red→green 编排；写 state_space_orchestrator_last.json"},
    {"svc_id": "SVC-ALG-FUSION-01", "name": "融合 7 盘自动循环调度服务", "svc_type": "algorithm",
     "svc_type_label": "算法服务", "endpoint": "/space/state-space/runtime/{flow,stop,trigger} · /space/state-space/fusion_log",
     "source": "tools/space_scene_runtime.py（_flow_worker；规则算法 YOLO+规划/轨迹，默认不启用 SmolVLA/INTACT）",
     "used_by": "FLOW-S900-01, FN-SYS2-INTERACT-LEARN-01", "status": "在役（摆盘页“7盘摆盘”/“融合 7 盘”按钮；7 盘/210 件闭环）",
     "note": "融合调度/门限/兜底/规则补齐；教师/INTACT学习/SmolVLA学习 trigger；默认 action_seq→task_ik，vision_timeout=1800s"},
    {"svc_id": "SVC-ALG-CORRIDOR-01", "name": "安全通道 / 流形势场算法服务", "svc_type": "algorithm",
     "svc_type_label": "算法服务", "endpoint": "/space/tray/scene/exec_corridor + /space/tray/scene/exec_correct；/space/manifold",
     "source": "space_manifold_service.solve_corridor（/space/manifold）", "used_by": "FN-SYS0-SAFE-CORRIDOR-01, FN-SYS1-PLAN-FIELD-01",
     "status": "在役（场景 🛡 安全通道 / ◎ 引力坑）", "note": "安全管道 20mm 包络 + exec_correct 纠偏；manifold 场供引力坑"},
    {"svc_id": "SVC-ALG-PRECISION-01", "name": "精准放置 / 位置姿态微调算法服务", "svc_type": "algorithm",
     "svc_type_label": "算法服务", "endpoint": "/space/skill/precision（旧 /space/plan/precision 兼容）",
     "source": "tools/space_place_precision.py / tools/space_skill_service.py",
     "used_by": "FN-SYS0-EXEC-FINEPOS-01, FN-SYS0-EXEC-FINEORI-01", "status": "接口/仿真在役（真机未接）",
     "note": "SE(3)+yaw 精度收敛；sigma_xy 0.4mm / gate 0.8mm / 硬 veto 0.5mm；≤1mm 待实测"},
    {"svc_id": "SVC-POLICY-INTACT-01", "name": "INTACT + DiT 策略服务", "svc_type": "policy",
     "svc_type_label": "策略服务", "endpoint": "POST /space/tray/scene/intact_action · /space/model/api/intact/chain/{encode,latent,intent,lora,manifold,flow,flow_goal,action,action_live,frenet}",
     "source": "tools/space_server.py + tools/intact_model_service.py → INTACT ViT + DiT（GoalDiT/SceneDiTHead）",
     "used_by": "FN-SYS0-EXEC-MOTION-01（场景独立驱动 🧠 INTACT）, VEH.5.347/427/348/436/437/438",
     "status": "在役（🧠 INTACT 学习 + 状态空间链 hook + Frenet 微调入口）",
     "note": "顶视 224 帧 + q0 → action_chunk；链：encode→latent(192D)→intent→lora→manifold→flow_goal/flow；/chain/frenet 为 INTACT-Frenet 微调入口（Bishop 标架几何在 VEH.5.435）"},
    {"svc_id": "SVC-POLICY-SMOLVLA-01", "name": "SmolVLA 策略服务", "svc_type": "policy",
     "svc_type_label": "策略服务", "endpoint": "POST /space/tray/scene/smolvla_action · /space/model/api/smolvla/{status,stage/*,infer}",
     "source": "tools/space_server.py + tools/smolvla_model_service.py → SmolVLA（VLM + 场景 action head）",
     "used_by": "FN-SYS0-EXEC-MOTION-01（场景独立驱动 🤖 SmolVLA）, VEH.5.347/348",
     "status": "在役（🤖 SmolVLA 学习）", "note": "顶视 224 帧 + tcp → [dx,dy,dz,grip] → IK；8888 反代 unix socket 模型服务"},
    {"svc_id": "SVC-LEARN-STUDENT-01", "name": "在线学习服务（INTACT 学习 / SmolVLA 学习）", "svc_type": "learn",
     "svc_type_label": "学习服务", "endpoint": "POST /space/tray/scene/student_learn",
     "source": "tools/space_server.py / space_tray_scene_page.py", "used_by": "FN-SYS2-INTERACT-LEARN-01, FLOW-S900-01（示教轨迹）",
     "status": "在役（页面 🤖 SmolVLA 学习 / 🧠 INTACT 学习；旧学生按钮已删除）", "note": "在线学习/状态；由场景页学习按钮映射到 student_learn/intact_action/smolvla_action"},
    {"svc_id": "SVC-DATA-SCENE-01", "name": "摆盘场景几何数据服务", "svc_type": "data",
     "svc_type_label": "数据服务", "endpoint": "/space/tray/scene_marvin/scene.json（scene_marvin_900_state；旧 /space/tray/scene/scene.json 兼容）",
     "source": "scene_marvin_900_state 真源：single_tray=True, marvin_robot=True（pan.spec / tray.spec / flip_motors）",
     "used_by": "FN-SYS0-PERC-PAN-01, FN-SYS0-PERC-TRAY-01, FN-SYS0-PERC-SRC-01, FN-SYS0-PERC-TRAYSLOT-01, FN-SYS1-PLAN-TASK-01, FN-SYS2-INTERACT-VIEW-01", "status": "真源", "note": "后灰桌两源盘 GR_tab0/GR_tab1（1×12）+ 单 tray R_tray1（3×10）；黄桌方盘已删"},
    {"svc_id": "SVC-DATA-RECORD-01", "name": "示教轨迹 / 录制数据服务", "svc_type": "data",
     "svc_type_label": "数据服务", "endpoint": "POST /space/tray/scene/teacher_record",
     "source": "tools/space_server.py / space_tray_scene_page.py", "used_by": "FN-SYS2-INTERACT-LEARN-01, FN-SYS2-INTERACT-REC-01, FLOW-S900-01",
     "status": "在役", "note": "示教轨迹/节拍记录；不含真机"},
    {"svc_id": "SVC-DATA-DATASPACE-01", "name": "统一数据空间 / 单表总线数据服务", "svc_type": "data",
     "svc_type_label": "数据服务", "endpoint": "/space/dataspace · /space/dataspace.json · /space/dataspace/topics.json · /space/dataspace/state",
     "source": "tools/space_dataspace_service.py（space_unified_bus 单表总线）", "used_by": "VEH.5.257 / FLOW-S900-01",
     "status": "在役", "note": "全部 scene topic 只读真源：action/arm/cmd/step/plan/trajectory/perception/current_action/clock"},
    {"svc_id": "SVC-DATA-UPH-01", "name": "UPH / 节拍计算与导出数据服务", "svc_type": "data",
     "svc_type_label": "数据服务", "endpoint": "/space/tray/scene/beat · /space/tray/scene/beats_all · /space/tray/scene/export.xlsx",
     "source": "tools/space_server.py (_BEATS) + tools/space_tray_scene_uph.py + tools/space_tray_scene_page.py (TAKT)", "used_by": "FLOW-S900-01, FN-SYS2-INTERACT-REC-01",
     "status": "在役（页面实时 HUD + Excel 导出）", "note": "UPH = 件数 ÷ 时长(s) × 3600；/tmp/zmax_scene_beats.jsonl 真源；实时 TAKT/UPH 10 分钟窗"},
    {"svc_id": "SVC-API-THREE-01", "name": "Three.js 摆盘场景页面与执行接口服务", "svc_type": "api",
     "svc_type_label": "接口服务", "endpoint": "/space/tray/scene · /space/plan/ik/scene900/*",
     "source": "tools/space_tray_scene_page.py + tools/space_server.py / tools/scene900_merged_service.py",
     "used_by": "FN-SYS0-EXEC-MOTION-01, FN-SYS2-INTERACT-VIEW-01, FLOW-S900-01, VEH.5.501",
     "status": "在役（摆盘 3D 场景页 + 仿真执行接口）",
     "note": "只给 three.js 场景用，不直连真机；场景页 /space/tray/scene_marvin_900_state · command / state / reset"},
    {"svc_id": "SVC-API-NAV-01", "name": "物理世界导航服务（红蓝车换车 / 上下盘）", "svc_type": "api",
     "svc_type_label": "接口服务", "endpoint": "/space/nav · /space/tray/scene/nav",
     "source": "tools/space_nav_service.py（VEH.5.422）",
     "used_by": "FN-SYS0-EXEC-CART-01, FN-SYS1-PLAN-MULTI-01", "status": "在役（场景页 4/5/6 按钮经 nav 服务）",
     "note": "load_blue / swap / unload_red；红蓝车上下盘；不直连真机"},
    {"svc_id": "SVC-API-HMI-01", "name": "摆盘工位 HMI 人机交互接口服务", "svc_type": "api",
     "svc_type_label": "接口服务", "endpoint": "/space/tray/hmi（帮助页 /space/tray/hmi/help.pdf、/space/tray/hmi/fig/*）",
     "source": "tools/space_tray_hmi_page.py + tools/space_tray_hmi_pdf.py（内嵌 scene_marvin_900）",
     "used_by": "FN-SYS2-INTERACT-HMI-01",
     "status": "在役（演示门禁；七画面总览 / 机械臂点动 / 作业流程 / 配置选择）",
     "note": "吸盘/夹爪/变距为预留；门禁不鉴权；与内嵌场景同源"},
]


def _db_conn():
    if not os.path.isfile(DB_PATH):
        raise FileNotFoundError("工程库不存在: %s" % DB_PATH)
    c = sqlite3.connect("file:%s?mode=ro" % DB_PATH, uri=True)
    c.row_factory = sqlite3.Row
    return c


def _load_platform():
    c = _db_conn()
    try:
        rows = [dict(r) for r in c.execute(
            "select fn_id, system_id, name, layer, kind, row_name, module_ref, "
            "params, source, note_work, note_pain, note_state "
            "from functions order by fn_id"
        ).fetchall()]
        subs = [dict(r) for r in c.execute(
            "select system_id, name, level, role, hardware, kpi, ord "
            "from subsystems order by ord"
        ).fetchall()]
    finally:
        c.close()
    for r in rows:
        sid = (r.get("system_id") or "").strip()
        r["system_id"] = sid
        r["system_name"] = SYSTEM_LABEL.get(sid, sid or "未分组")
        r["scope"] = "platform"
        r["scope_label"] = "平台能力"
        r["hierarchy_layer"] = "第二层 功能"
        try:
            r["params_obj"] = json.loads(r.get("params") or "{}")
        except Exception:                                     # noqa: BLE001
            r["params_obj"] = None
    return rows, subs


def _split_md_row(line):
    return [x.strip() for x in line.strip().strip("|").split("|")]


def _load_scene_md():
    """解析 scene_marvin_900_feature_list.md 的 FN-<System>-<能力类>-<对象>-xx 和 FLOW-S900 表格行。"""
    if not os.path.isfile(SCENE_MD):
        return [], []
    feats, flows = [], []
    try:
        with open(SCENE_MD, encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if s.startswith("| FN-SYS"):
                    cols = _split_md_row(s)
                    if len(cols) >= 7:
                        feats.append({
                            "fn_id": cols[0], "name": cols[1], "system": cols[2],
                            "system_id": _sys_from_label(cols[2]),
                            "system_name": cols[2], "layer": cols[2],
                            "input": cols[3], "output": cols[4],
                            "criteria": cols[5], "status": cols[6],
                            "scope": "scene", "scope_label": "场景功能",
                            "scene_id": "scene_marvin_900_state",
                            "hierarchy_layer": "第二层 功能",
                            "source": "scene_marvin_900_feature_list.md",
                            "note_state": cols[6],
                        })
                elif s.startswith("| FLOW-S900"):
                    cols = _split_md_row(s)
                    if len(cols) >= 4:
                        flows.append({
                            "flow_id": cols[0], "name": cols[1],
                            "composition": cols[2], "note": cols[3],
                            "scope": "scene", "scope_label": "场景流程",
                            "scene_id": "scene_marvin_900_state",
                            "hierarchy_layer": "第一层 工艺",
                        })
    except Exception:                                         # noqa: BLE001
        return [], []
    return feats, flows


def _sys_from_label(label):
    s = label or ""
    if "System 2" in s or "L4" in s or "L5" in s:
        return "sys2"
    if "System 1" in s or "L3" in s:
        return "sys1"
    return "sys0"


def payload(system=None, scope=None, q=None):
    errs = []
    platform, subs = [], []
    try:
        platform, subs = _load_platform()
    except Exception as e:                                    # noqa: BLE001
        errs.append("platform: %s" % e)
    scene, flows = _load_scene_md()
    services = []
    for s in SERVICES:
        x = dict(s)
        x["hierarchy_layer"] = "第三层 服务"
        x["scope"] = "scene"
        x["scope_label"] = "场景服务"
        services.append(x)

    functions = list(platform) + list(scene)
    if scope in ("platform", "scene"):
        functions = [f for f in functions if f.get("scope") == scope]
    if system in SYSTEM_LABEL:
        functions = [f for f in functions if f.get("system_id") == system]
    if q:
        qq = q.strip().lower()
        functions = [f for f in functions if qq in json.dumps(f, ensure_ascii=False).lower()]

    by_system = {}
    for f in list(platform) + list(scene):
        sid = f.get("system_id") or "other"
        by_system[sid] = by_system.get(sid, 0) + 1
    subs_out = []
    for s in subs:
        sid = s.get("system_id")
        subs_out.append({
            "system_id": sid, "name": s.get("name") or SYSTEM_LABEL.get(sid, sid),
            "level": s.get("level"), "role": s.get("role"), "hardware": s.get("hardware"),
            "count": by_system.get(sid, 0),
        })

    return {
        "ok": True,
        "service": "space-features",
        "title": "状态空间工程 · 功能清单",
        "hierarchy": ["第一层 工艺", "第二层 功能", "第三层 服务"],
        "hierarchy_rule": "工艺是任务链；功能是独立能力单元；服务是功能依赖的算法/数据/接口能力。平台/场景是功能层的 scope 标签。",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": {
            "db": DB_PATH, "scene_md": SCENE_MD,
            "db_mtime": time.strftime("%Y-%m-%dT%H:%M:%S%z",
                                      time.localtime(os.path.getmtime(DB_PATH))) if os.path.isfile(DB_PATH) else None,
            "scene_mtime": time.strftime("%Y-%m-%dT%H:%M:%S%z",
                                         time.localtime(os.path.getmtime(SCENE_MD))) if os.path.isfile(SCENE_MD) else None,
        },
        "classification": {
            "axes": ["工艺(流程) → 功能(原子能力) → 服务(算法/数据/接口)", "scope=platform|scene"],
            "rule": "先看工艺（任务链）→ 拆功能（能力单元）→ 落到服务（算法/数据/接口）；平台/场景是功能 scope 标签。",
        },
        "summary": {
            "total": len(platform) + len(scene),
            "platform": len(platform), "scene": len(scene),
            "process": len(flows), "service": len(services),
            "scene_flows": len(flows), "services": len(services),
            "total_all": len(platform) + len(scene) + len(flows) + len(services),
            "by_system": by_system,
            "by_layer": {"第一层 工艺": len(flows),
                         "第二层 功能": len(platform) + len(scene),
                         "第三层 服务": len(services)},
            "filter": {"system": system, "scope": scope, "q": q, "returned": len(functions)},
            "errs": errs,
        },
        "systems": subs_out,
        "functions": functions,
        "scene_flows": flows,
        "services": services,
        "layers": {
            "process": {"label": "第一层 工艺", "items": flows},
            "function": {"label": "第二层 功能", "items": functions},
            "service": {"label": "第三层 服务", "items": services},
        },
    }


_HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>功能清单 · 状态空间工程服务</title>
<style>
*{box-sizing:border-box} body{margin:0;background:#0d1117;color:#e6edf3;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px}
header{padding:18px 22px 12px;border-bottom:1px solid #21262d;display:flex;align-items:flex-start;justify-content:space-between;gap:16px;flex-wrap:wrap}
h1{font-size:20px;margin:0 0 4px;font-weight:650} .sub{color:#8b949e;font-size:12px;line-height:1.6}
.tools{display:flex;gap:8px;flex-wrap:wrap} a.btn,button.btn{border:1px solid #30363d;background:#161b22;color:#e6edf3;border-radius:6px;padding:7px 10px;font-size:12px;cursor:pointer;text-decoration:none}
a.btn:hover,button.btn:hover{border-color:#58a6ff;color:#58a6ff}
main{padding:16px 22px 40px} .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:10px;margin-bottom:14px}
.card{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:10px 12px}.card .n{font-size:22px;font-weight:650}.card .l{font-size:11px;color:#8b949e;margin-top:2px}
.bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0 12px}
.bar input{background:#0d1117;border:1px solid #30363d;color:#e6edf3;border-radius:6px;padding:8px 10px;min-width:230px}
.bar button{border:1px solid #30363d;background:#161b22;color:#c9d1d9;border-radius:6px;padding:7px 10px;cursor:pointer;font-size:12px}
.bar button.on{border-color:#58a6ff;color:#58a6ff;background:#13233a}
table{width:100%;border-collapse:collapse;background:#0d1117} th,td{border-bottom:1px solid #21262d;padding:8px 8px;text-align:left;vertical-align:top;font-size:12px}
th{position:sticky;top:0;background:#161b22;color:#8b949e;font-weight:500;z-index:1} tr:hover td{background:#111820}
.mono{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:11px;color:#79c0ff;white-space:nowrap}
.badge{display:inline-block;border-radius:10px;padding:1px 7px;font-size:10px;white-space:nowrap;border:1px solid #30363d}
.b-platform{color:#a5d6ff;border-color:#1f6feb55;background:#0d2238}.b-scene{color:#f0b72f;border-color:#9e6a0055;background:#2a1f08}
.b-alg{color:#d2a8ff;border-color:#8957e555;background:#21152f}.b-exec{color:#7ee787;border-color:#23863655;background:#10251a}.b-policy{color:#39c5cf;border-color:#1f6feb55;background:#0d2238}.b-learn{color:#db61a2;border-color:#bc4c8055;background:#2a1220}.b-data{color:#7ee787;border-color:#23863655;background:#10251a}.b-api{color:#ffa657;border-color:#bb6a0055;background:#2b1b0b}
.sys{color:#8b949e;font-size:11px}.src{color:#8b949e;font-size:11px;word-break:break-all}.status{color:#c9d1d9;font-size:11px}
.cat{margin:10px 0 14px;border:1px solid #30363d;border-radius:8px;overflow:hidden;background:#0d1117}
.cathead{width:100%;display:flex;align-items:center;gap:10px;background:#161b22;border:0;border-bottom:1px solid #21262d;color:#e6edf3;padding:11px 12px;cursor:pointer;text-align:left;font-size:14px}
.cathead:hover{background:#1c2430}.cathead .arrow{display:inline-block;transition:transform .15s;color:#8b949e;width:12px}
.cat.collapsed .catbody{display:none}.cat.collapsed .cathead{border-bottom:0}.cat.collapsed .cathead .arrow{transform:rotate(-90deg)}
.catname{font-weight:650}.catmeta{color:#8b949e;font-size:11px;margin-left:auto;font-weight:400}
.catbody table{margin:0}.cat .empty{padding:14px}
.subcat{margin:8px 10px 10px;border:1px solid #21262d;border-radius:6px;overflow:hidden;background:#0d1117}
.subhead{width:100%;display:flex;align-items:center;gap:8px;background:#131a23;border:0;color:#c9d1d9;padding:8px 10px;cursor:pointer;text-align:left;font-size:12px}
.subhead:hover{background:#18222f}.subhead .arrow{display:inline-block;transition:transform .15s;color:#8b949e;width:10px}
.subcat.collapsed .subbody{display:none}.subcat.collapsed .subhead .arrow{transform:rotate(-90deg)}
.subname{font-weight:600}.submeta{color:#8b949e;font-size:11px;margin-left:auto}
.empty{color:#8b949e;padding:20px;text-align:center}.foot{margin-top:12px;color:#6e7681;font-size:11px}
</style></head><body>
<header>
  <div><h1>📋 状态空间工程 · 功能清单</h1>
  <div class="sub">第一层 工艺 <b id="nproc">-</b> 条 · 第二层 功能 <b id="nfunc">-</b> 条（平台 <b id="nplat">-</b> + 场景 <b id="nscene">-</b>）· 第三层 服务 <b id="nsvc">-</b> 条&nbsp;&nbsp;|&nbsp;&nbsp;<code>工艺 → 功能 → 服务</code></div></div>
  <div class="tools">
    <button class="btn" onclick="load()">↻ 刷新</button>
    <button class="btn" onclick="copyJSON()">📋 复制 JSON</button>
    <a class="btn" href="/space/features.json" target="_blank">导出 JSON</a>
    <a class="btn" href="/space/state-space">状态空间</a>
  </div>
</header>
<main>
  <div class="cards" id="cards"></div>
  <div class="bar">
    <input id="q" placeholder="搜索工艺 / 功能 / 服务…" oninput="render()">
    <span class="sys">视图：</span>
    <button id="g_layer" class="on" onclick="setGroup('layer')">工艺 → 功能 → 服务</button>
    <button id="g_sys" onclick="setGroup('sys')">功能按 System 层</button>
    <button id="g_scope" onclick="setGroup('scope')">功能按平台 / 场景</button>
    <button onclick="expandAll(true)">全部展开</button>
    <button onclick="expandAll(false)">全部折叠</button>
  </div>
  <div id="groups"></div>
  <div id="empty" class="empty" style="display:none">没有匹配的内容</div>
  <div class="foot" id="foot"></div>
</main>
<script>
let DATA=__DATA__; let GROUP='layer'; let COLLAPSED=new Set();
const SYS_CATS=[
  {key:'sys2',label:'🧠 System 2 · 认知决策（L4/L5）'},
  {key:'sys1',label:'🚀 System 1 · 动作执行（L3）'},
  {key:'sys0',label:'🔧 System 0 · 基石执行（L2）'},
  {key:'plat',label:'🧩 平台支撑（跨层）'}
];
const SCOPE_CATS=[
  {key:'scene',label:'🎯 场景功能 · scene_marvin_900_state'},
  {key:'platform',label:'🧩 平台能力 · 通用可复用'}
];
const SVC_CATS=[
  {key:'algorithm',label:'⚙️ 算法服务'},
  {key:'policy',label:'🧠 策略服务'},
  {key:'learn',label:'📚 学习服务'},
  {key:'data',label:'🗄️ 数据服务'},
  {key:'api',label:'🔌 接口服务'}
];
const ALL_KEYS=['L1','L2','L3','L2:sys2','L2:sys1','L2:sys0','L2:plat','L3:algorithm','L3:policy','L3:learn','L3:data','L3:api','sys2','sys1','sys0','plat','scene','platform'];
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
async function load(){try{const r=await fetch('/space/features.json',{cache:'no-store'});DATA=await r.json();render();}catch(e){document.getElementById('empty').textContent='加载失败: '+e;document.getElementById('empty').style.display='block';}}
function setGroup(m){GROUP=m; refreshGroupBtns(); render();}
function refreshGroupBtns(){['layer','sys','scope'].forEach(function(m){const b=document.getElementById('g_'+m);if(b)b.classList.toggle('on',GROUP===m);});}
function expandAll(open){COLLAPSED=new Set(); if(!open){ALL_KEYS.forEach(function(k){COLLAPSED.add(k);});} render();}
function toggleCat(k){const els=document.querySelectorAll('.cat[data-cat="'+k+'"],.subcat[data-cat="'+k+'"]');if(!els.length)return;const sec=els[0];const col=sec.classList.toggle('collapsed');if(col)COLLAPSED.add(k);else COLLAPSED.delete(k);}
function funcRows(items){
  let h='<table><thead><tr><th style="width:110px">编号</th><th>功能</th><th style="width:78px">分类</th><th style="width:100px">System</th><th style="width:70px">层</th><th style="width:190px">来源 / 入口</th><th style="width:160px">状态 / 判据</th></tr></thead><tbody>';
  for(const f of items){
    h+='<tr><td class="mono">'+esc(f.fn_id)+'</td><td><b>'+esc(f.name)+'</b></td>'
      +'<td><span class="badge '+(f.scope==='scene'?'b-scene':'b-platform')+'">'+esc(f.scope_label||f.scope)+'</span></td>'
      +'<td class="sys">'+esc(f.system_name||f.system_id)+'</td><td class="sys">'+esc(f.layer||'')+'</td>'
      +'<td class="src">'+esc(f.source||f.input||'')+'</td>'
      +'<td class="status">'+esc(f.note_state||f.status||f.criteria||'')+'</td></tr>';
  }
  return h+'</tbody></table>';
}
function flowRows(items){
  let h='<table><thead><tr><th style="width:130px">工艺编号</th><th>工艺（任务链）</th><th>组成</th><th>说明</th></tr></thead><tbody>';
  for(const x of items){
    h+='<tr><td class="mono">'+esc(x.flow_id)+'</td><td><b>'+esc(x.name)+'</b></td><td>'+esc(x.composition)+'</td><td class="status">'+esc(x.note)+'</td></tr>';
  }
  return h+'</tbody></table>';
}
function svcRows(items){
  let h='<table><thead><tr><th style="width:100px">服务编号</th><th>服务</th><th style="width:80px">类型</th><th style="width:250px">入口 / 数据源</th><th style="width:150px">被哪些功能使用</th><th style="width:150px">状态</th></tr></thead><tbody>';
  for(const s of items){
    const cls={algorithm:'b-alg',exec:'b-exec',policy:'b-policy',learn:'b-learn',data:'b-data',api:'b-api'}[s.svc_type]||'b-api';
    h+='<tr><td class="mono">'+esc(s.svc_id)+'</td><td><b>'+esc(s.name)+'</b><div class="status">'+esc(s.note||'')+'</div></td>'
      +'<td><span class="badge '+cls+'">'+esc(s.svc_type_label)+'</span></td>'
      +'<td class="src">'+esc(s.endpoint||'')+'<br>'+esc(s.source||'')+'</td>'
      +'<td class="sys">'+esc(s.used_by||'')+'</td><td class="status">'+esc(s.status||'')+'</td></tr>';
  }
  return h+'</tbody></table>';
}
function catSection(key,label,meta,innerHTML){
  const sec=document.createElement('section');
  sec.className='cat'+(COLLAPSED.has(key)?' collapsed':'');
  sec.dataset.cat=key;
  const head=document.createElement('button'); head.className='cathead';
  head.innerHTML='<span class="arrow">▾</span><span class="catname">'+esc(label)+'</span><span class="catmeta">'+meta+'</span>';
  head.onclick=function(){toggleCat(key);};
  const body=document.createElement('div'); body.className='catbody'; body.innerHTML=innerHTML;
  sec.appendChild(head); sec.appendChild(body); return sec;
}
function subcatHTML(key,label,meta,innerHTML){
  const col=COLLAPSED.has(key)?' collapsed':'';
  return '<div class="subcat'+col+'" data-cat="'+esc(key)+'"><button class="subhead" onclick="toggleCat(this.parentElement.dataset.cat)"><span class="arrow">▾</span><span class="subname">'+esc(label)+'</span><span class="submeta">'+meta+'</span></button><div class="subbody">'+innerHTML+'</div></div>';
}
function render(){
  const s=DATA.summary||{}; const by=s.by_system||{};
  document.getElementById('nproc').textContent=s.process; document.getElementById('nfunc').textContent=s.total;
  document.getElementById('nplat').textContent=s.platform; document.getElementById('nscene').textContent=s.scene;
  document.getElementById('nsvc').textContent=s.service;
  const cards=document.getElementById('cards'); cards.innerHTML='';
  [['工艺',s.process],['功能',s.total],['服务',s.service],['平台能力',s.platform],['场景功能',s.scene],['System 2',by.sys2||0],['System 1',by.sys1||0],['System 0',by.sys0||0],['平台支撑',by.plat||0]].forEach(function(x){const d=document.createElement('div');d.className='card';d.innerHTML='<div class="n">'+esc(x[1])+'</div><div class="l">'+esc(x[0])+'</div>';cards.appendChild(d);});
  const q=(document.getElementById('q').value||'').trim().toLowerCase();
  const match=function(o){return !q||JSON.stringify(o).toLowerCase().indexOf(q)>=0;};
  const funcs=(DATA.functions||[]).filter(match);
  const flows=(DATA.scene_flows||[]).filter(match);
  const svcs=(DATA.services||[]).filter(match);
  const gd=document.getElementById('groups'); gd.innerHTML=''; let shown=0;
  if(GROUP==='layer'){
    if(flows.length){shown+=flows.length;gd.appendChild(catSection('L1','第一层 · 工艺（任务链）',flows.length+' 条',flowRows(flows)));}
    if(funcs.length){
      shown+=funcs.length;
      let inner='';
      for(const cat of SYS_CATS){
        const items=funcs.filter(function(f){return f.system_id===cat.key;});
        if(!items.length)continue;
        const pn=items.filter(function(f){return f.scope==='platform';}).length;
        inner+=subcatHTML('L2:'+cat.key,cat.label,items.length+' 条'+(pn!==items.length?' · 平台 '+pn+' · 场景 '+(items.length-pn):''),funcRows(items));
      }
      gd.appendChild(catSection('L2','第二层 · 功能（原子能力）',funcs.length+' 条',inner));
    }
    if(svcs.length){
      shown+=svcs.length;
      let inner='';
      for(const cat of SVC_CATS){
        const items=svcs.filter(function(x){return x.svc_type===cat.key;});
        if(!items.length)continue;
        inner+=subcatHTML('L3:'+cat.key,cat.label,items.length+' 条',svcRows(items));
      }
      gd.appendChild(catSection('L3','第三层 · 服务（算法 / 策略 / 学习 / 数据 / 接口）',svcs.length+' 条',inner));
    }
  } else {
    const cats=GROUP==='sys'?SYS_CATS:SCOPE_CATS;
    for(const cat of cats){
      const items=funcs.filter(function(f){return GROUP==='sys'?f.system_id===cat.key:f.scope===cat.key;});
      if(!items.length)continue;
      shown+=items.length;
      const pn=items.filter(function(f){return f.scope==='platform';});
      const meta=items.length+' 条'+(GROUP==='sys'?' · 平台 '+pn.length+' · 场景 '+(items.length-pn.length):'');
      gd.appendChild(catSection(cat.key,cat.label,meta,funcRows(items)));
    }
  }
  document.getElementById('empty').style.display=shown?'none':'block';
  const total=s.total_all||s.total;
  document.getElementById('foot').textContent='显示 '+shown+' / '+total+' 条 · 视图：'+(GROUP==='layer'?'工艺 → 功能 → 服务':(GROUP==='sys'?'功能按 System 层':'功能按平台 / 场景'))+' · 数据时间 '+esc(DATA.source&&DATA.source.db_mtime||DATA.generated_at||'');
}
function copyJSON(){navigator.clipboard&&navigator.clipboard.writeText(JSON.stringify(DATA,null,2)).then(function(){alert('已复制功能清单 JSON')},function(){alert('复制失败，请使用导出 JSON')});}
render();
</script></body></html>'''


def page_html():
    data = json.dumps(payload(), ensure_ascii=False).replace("</", "<\\/")
    return _HTML.replace("__DATA__", data)


def page_bytes():
    return page_html().encode("utf-8")

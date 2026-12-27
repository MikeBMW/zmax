# -*- coding: utf-8 -*-
"""HMI 人机交互 — Z100FD 摆盘工位 (按 Z100FD操作交互界面.vsdx 规格做成可点界面)

规格映射 (Visio 5 页 → 本页):
  P1 用户登录       → 登录门禁 (演示用, 不做鉴权; 真机接账号服务再换掉)
  P2 主界面骨架     → 功能界面(左导航) + 作业流程界面 + 配置选择 + 报警弹窗 + 退出登录
  P3 控制面板       → 吸盘1-4 / 夹爪1-4 / 变距模组1-2 / 机械臂1-2 (每臂 6 轴 × 正反 = 12 键) / 自动化设备
  P4 作业流程界面   → 工序图 + 动画指示当前工序 (跟随 /space/tray/scene 的 plan 步)
  P5 弹窗           → 显示报错 + X

真件/预留口径 (页面上每个块都有徽标):
  真件: 机械臂 12 轴点动 (直接改 iframe 内 FK 关节角)、播放/停止/倍速、当前步/件数/帧龄、报警事件
  预留: 吸盘、夹爪、变距模组 (本场景无对应执行机构) —— 点了只记事件, 不假装动作
"""
from __future__ import annotations

HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>HMI 人机交互</title>
<style>
:root{
  --bg:#0b0f14; --panel:#121821; --panel2:#0e141b; --line:#1e2a36;
  --tx:#dbe4ee; --tx2:#8a99a8; --cy:#22d3ee; --gn:#34d399; --yl:#fbbf24; --rd:#f87171;
}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--tx);
  font:13px/1.5 "Noto Sans CJK SC","Microsoft YaHei",system-ui,sans-serif;overflow:hidden}
button{font:inherit;color:inherit;cursor:pointer;background:#1a2431;border:1px solid var(--line);border-radius:6px}
button:active{transform:translateY(1px)}
button:disabled{opacity:.4;cursor:not-allowed}
.tag{font-size:10px;padding:1px 5px;border-radius:4px;border:1px solid;margin-left:6px;vertical-align:1px}
.tag.on{color:var(--gn);border-color:#1d6b4f;background:#0d2b21}
.tag.off{color:var(--yl);border-color:#6b551d;background:#2b230d}

/* ── 登录 (P1) ── */
#login{position:fixed;inset:0;display:flex;align-items:center;justify-content:center;
  background:radial-gradient(1200px 600px at 50% 0%,#132030,#0b0f14 70%);z-index:50}
#login .box{width:380px;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:26px 28px}
#login h1{margin:0 0 4px;font-size:19px;letter-spacing:.5px}
#login .sub{color:var(--tx2);font-size:11px;margin-bottom:20px}
#login label{display:block;color:var(--tx2);font-size:11px;margin:12px 0 5px}
#login input{width:100%;height:36px;background:#0a1017;border:1px solid var(--line);border-radius:7px;
  color:var(--tx);padding:0 10px;outline:none}
#login input:focus{border-color:var(--cy)}
#login .go{width:100%;height:38px;margin-top:20px;background:#0e3a44;border-color:#1d6b7f;color:#a5f3fc;font-size:14px}
#login .note{margin-top:14px;color:#6b7a89;font-size:10.5px;line-height:1.6}

/* ── 主框架 (P2) ── */
#app{display:none;height:100%;grid-template-rows:50px 1fr 58px}
header{display:flex;align-items:center;gap:14px;padding:0 14px;background:var(--panel2);
  border-bottom:1px solid var(--line)}
header .logo{font-weight:700;font-size:15px;letter-spacing:.4px}
header .logo b{color:var(--cy)}
.lamp{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--tx2)}
.dot{width:9px;height:9px;border-radius:50%;background:#3b4653;box-shadow:0 0 0 0 rgba(0,0,0,0)}
.dot.run{background:var(--gn);box-shadow:0 0 8px #34d39999}
.dot.stop{background:#64748b}
.dot.alarm{background:var(--rd);box-shadow:0 0 8px #f8717199}
header .sp{flex:1}
header .who{color:var(--tx2);font-size:12px}
header button{height:28px;padding:0 10px;font-size:12px}

.body{display:grid;grid-template-columns:168px minmax(0,1fr)!important;min-height:0}
nav{background:var(--panel2);border-right:1px solid var(--line);padding:10px 8px;display:flex;flex-direction:column;gap:6px}
nav .hd{color:#5d6c7b;font-size:10.5px;padding:2px 8px 6px;letter-spacing:1px}
nav .it{display:flex;align-items:center;gap:8px;height:36px;padding:0 10px;border-radius:7px;color:#b7c4d1;
  border:1px solid transparent;background:transparent;text-align:left}
nav .it:hover{background:#16202b}
nav .it.on{background:#0e2a33;border-color:#1d5c6b;color:#a5f3fc}
nav .grow{flex:1}
nav .dev{font-size:11px;color:#5d6c7b;padding:6px 8px;border-top:1px dashed var(--line)}

main{min-width:0;min-height:0;position:relative;overflow:hidden}
/* 面板叠放而不是 display:none —— 切页时 3D 场景仍可见, iframe 的 rAF 不会被浏览器节流 (否则一切页动画就停) */
.pane{position:absolute;inset:0;display:none;overflow:auto;padding:10px 12px;background:var(--bg);z-index:2}
.pane.on{display:block}
.pane.flex.on{display:flex;flex-direction:column}
#p-ov{display:flex!important;flex-direction:column;z-index:1;background:transparent}
h3.sec{margin:0 0 8px;font-size:12px;color:#7f8fa0;font-weight:600;letter-spacing:.6px}

/* 总览 */
#views{flex:1;min-height:0;display:grid;gap:6px;grid-template-columns:minmax(0,1fr) 200px;grid-template-rows:auto repeat(6,minmax(0,1fr))}
#hmiUph{grid-column:2;grid-row:1;background:#0f1720;border:1px solid var(--line);border-radius:8px;padding:4px 7px 5px;
  font:10.5px/1.35 system-ui;color:#cbd5e1;display:flex;flex-direction:column;gap:1px;min-height:0}
#hmiUph .ut{display:flex;justify-content:space-between;align-items:center;color:var(--tx2);font-size:10px}
#hmiUph .ut b{color:#a5f3fc;font-weight:600}
#hmiUph .row{display:flex;align-items:center;gap:5px;white-space:nowrap}
#hmiUph .row .dot{width:6px;height:6px;border-radius:50%;flex:0 0 auto}
#hmiUph .row .lb{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis}
#hmiUph .row b{font-size:13px;color:#a5f3fc;font-variant-numeric:tabular-nums}
#hmiUph .row small{font-size:9.5px;color:var(--tx2)}
.vw.big{grid-column:1;grid-row:1/-1}
.vw.small{grid-row:auto}
.vw.small .vh{height:20px;padding:0 6px;font-size:10px}
.vw.small .vh b{font-size:10.5px}
.vw{position:relative;display:flex;flex-direction:column;min-width:0;min-height:0;
  border:1px solid var(--line);border-radius:9px;overflow:hidden;background:#080c11}
.vw .vh{display:flex;align-items:center;gap:8px;height:24px;padding:0 8px;background:#0c131b;
  border-bottom:1px solid var(--line);font-size:11px;color:#7f8fa0;cursor:pointer;flex:0 0 auto}
.vw .vh b{color:#dbe4ee;font-size:11.5px;font-weight:600}
.vw .vh .cid{color:#5b6b7a}
.vw .vh .zoom{margin-left:auto;color:#22d3ee;font-size:11px;opacity:.85}
.vw.big .vh{background:#0d1b24;border-bottom-color:#1d6b7f}
.vw.big .vh b{color:#a5f3fc}
.vw .vb{position:relative;flex:1;min-height:0;background:#05080c}
.vw .vb img.wristImg,.vw .vb img.camImg{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:#05080c}
.vw .vb img.liveMain{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:#05080c;z-index:2;display:none;pointer-events:none}
.attrTag{position:absolute;left:5px;bottom:4px;z-index:3;font-size:9.5px;color:#fca5a5;background:#000a;padding:1px 5px;border-radius:3px;white-space:nowrap;pointer-events:none;max-width:calc(100% - 10px);overflow:hidden;text-overflow:ellipsis}
.vw iframe{position:absolute;inset:0;width:100%;height:100%;border:0;display:block}
.vw .catcher{position:absolute;inset:0;z-index:4;cursor:zoom-in}
.vw.small #overlay{display:none}
.vw.small .cid{display:none}
.vw.small .legend{display:none}
.vw.big .catcher{display:none}
#frameWrap{position:relative;flex:1;min-height:0}
#scene{width:100%;height:100%;border:0;display:block}
#overlay{position:absolute;left:10px;top:10px;background:#0b0f14cc;border:1px solid var(--line);
  border-radius:8px;padding:8px 10px;font-size:11.5px;color:#a9b8c6;line-height:1.7;pointer-events:none}
#overlay b{color:var(--cy)}
.legend{position:absolute;right:10px;bottom:10px;background:#0b0f14cc;border:1px solid var(--line);
  border-radius:8px;padding:6px 9px;font-size:10.5px;color:#7f8fa0}

/* ── 操作指引 / UIUX 功能描述 ── */
.uxguide{background:linear-gradient(180deg,#0e1922,#0a1219);border:1px solid #1d3f4c;border-left:3px solid var(--cy);
  border-radius:8px;padding:7px 9px 8px;margin:0 0 9px}
.uxguide .uxh{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;
  font-size:11.5px;font-weight:700;color:#a5f3fc;letter-spacing:.2px}
.uxguide .uxh .uxsub{font-weight:400;font-size:10.2px;color:#6f8698}
.uxsteps{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px}
.uxstep{background:#091017;border:1px solid #162733;border-radius:6px;padding:5px 7px;
  font-size:10.2px;line-height:1.52;color:#91a6b8;min-width:0}
.uxstep b{display:block;color:#dbe4ee;font-size:10.7px;margin-bottom:2px;font-weight:600}
.uxstep b i{font-style:normal;color:var(--cy);margin-right:4px;font-variant-numeric:tabular-nums}
.uxguide.compact{padding:5px 7px 6px;margin-bottom:7px;border-color:#173743}
.uxguide.compact .uxh{font-size:11px;margin-bottom:4px}
.uxguide.compact .uxstep{font-size:9.8px;padding:4px 6px;line-height:1.45}
.uxguide.compact .uxstep b{font-size:10.3px}
@media(max-width:1100px){.uxsteps{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:780px){.uxsteps{grid-template-columns:1fr}}

/* KPI */
.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin-bottom:10px}
.kpi{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:8px 10px}
.kpi .k{color:#6f7f8f;font-size:10.5px}
.kpi .v{font-size:19px;font-weight:700;letter-spacing:.3px}
.kpi .v small{font-size:11px;color:var(--tx2);font-weight:400;margin-left:2px}

/* 控制面板 (P3) */
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.grid3{display:grid;grid-template-columns:300px 1fr 1fr;gap:10px;margin-bottom:10px}
.vc .bank.two{grid-template-columns:1fr}
.vc .unit{padding:6px 8px}
.vc .unit .u{margin-bottom:4px}
.vc .unit .pos{margin-top:2px}
@media (min-width:1700px){
  header{height:54px} .body{grid-template-columns:190px 1fr 400px}
  .kpi .v{font-size:23px} .kpi .k{font-size:11.5px}
  .card .n,aside .hd .n{font-size:13.5px}
  table.dt{font-size:12.5px} .unit .u{font-size:12.5px} .unit .btns button{height:29px;font-size:12px}
  .arm .j button{height:26px} .step .nm{font-size:13.5px} .cfg .u{font-size:28px}
  footer{height:64px;font-size:12.5px}
}
@media (max-width:1500px){ .body{grid-template-columns:150px 1fr 320px} .grid3{grid-template-columns:260px 1fr 1fr} }
@media (max-width:1250px){ .grid3{grid-template-columns:1fr 1fr} .card.vc{grid-column:1/-1} }
main,aside,nav{min-width:0}
.card{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:10px 11px}
.card .t{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px}
.card .t .n{font-weight:600;font-size:12.5px}
.bank{display:grid;grid-template-columns:repeat(4,1fr);gap:7px}
.bank.two{grid-template-columns:repeat(2,1fr)}
.unit{background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:7px}
.unit .u{display:flex;align-items:center;justify-content:space-between;font-size:11.5px;color:#b7c4d1;margin-bottom:6px}
.unit .u .lampdot{width:8px;height:8px;border-radius:50%;background:#3b4653}
.unit .u .lampdot.on{background:var(--gn);box-shadow:0 0 6px #34d39999}
.unit .btns{display:grid;grid-template-columns:1fr 1fr;gap:5px}
.unit .btns button{height:26px;font-size:11.5px}
.unit .btns.one{grid-template-columns:1fr}
.unit input{width:100%;height:24px;background:#0a1017;border:1px solid var(--line);border-radius:5px;
  color:var(--tx);padding:0 6px;font-size:11.5px;margin-bottom:5px}
.unit .pos{font-size:11px;color:var(--cy);font-variant-numeric:tabular-nums}
.arm{background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:8px 9px}
.arm .h{display:flex;justify-content:space-between;align-items:center;font-size:12px;margin-bottom:7px}
.arm .js{display:grid;grid-template-columns:1fr 1fr;gap:4px 10px}
.arm .j{display:grid;grid-template-columns:20px 26px 26px 1fr;gap:4px;align-items:center}
.arm .j span{color:#6f7f8f;font-size:11px}
.arm .j button{height:24px;font-size:12px;line-height:1}
.arm .j output{font-size:11px;color:var(--cy);font-variant-numeric:tabular-nums;text-align:right}

/* 作业流程: scene_marvin_900 甘特拆解步骤（红6/绿7/黄6）+ 生产指标 */
.gflow{display:flex;flex-direction:column;gap:8px;margin-bottom:10px}
.gtrack{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:7px 9px}
.gtrack.on{border-color:#1d6b7f;background:#0b2029}
.gtrack .gh{display:flex;align-items:center;gap:8px;margin-bottom:6px;font-size:11.5px;color:#8a99a8}
.gtrack .gh b{font-size:12px;color:#dbe4ee}
.gtrack .gh .gtag{font-size:10px;padding:1px 8px;border-radius:999px;border:1px solid #2b3a4a;color:#8a99a8}
.gtrack.on .gh b{color:#a5f3fc}
.gsteps{display:flex;align-items:stretch;gap:5px;overflow-x:auto}
.gstep{flex:1;min-width:0;background:#0a1118;border:1px solid #1a2633;border-radius:7px;padding:5px 4px 6px;text-align:center;white-space:nowrap}
.gstep .sn{display:block;font-size:9px;color:#5f7385;line-height:1.2}
.gstep .nm{display:block;font-size:11.5px;font-weight:600;color:#aebdcc;line-height:1.35}
.gstep .tg{display:block;font-size:8.5px;color:#607485;line-height:1.25}
.gstep.on{border-color:#1d6b7f;background:#0d2530;box-shadow:0 0 0 1px #1d6b7f inset}
.gstep.on .nm{color:#a5f3fc}.gstep.on .sn{color:#22d3ee}
.flow{display:flex;gap:8px;margin-bottom:12px}
.step{flex:1;background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:9px 10px;position:relative;overflow:hidden}
.step .no{font-size:10.5px;color:#6f7f8f}
.step .nm{font-size:12.5px;font-weight:600;margin:2px 0 4px}
.step .tm{font-size:10.5px;color:var(--tx2)}
.step.on{border-color:#1d6b7f;background:#0d2530}
.step.on::after{content:"";position:absolute;left:0;bottom:0;height:2px;background:var(--cy);animation:sw 1.2s linear infinite}
@keyframes sw{0%{width:0}100%{width:100%}}
.step.on .nm{color:#a5f3fc}
.bar{height:10px;background:#0a1017;border:1px solid var(--line);border-radius:6px;overflow:hidden;margin:6px 0 12px}
.bar i{display:block;height:100%;width:0;background:linear-gradient(90deg,#0e7490,#22d3ee)}
table.dt{width:100%;border-collapse:collapse;font-size:11.5px}
table.dt th,table.dt td{border-bottom:1px solid #16202b;padding:5px 7px;text-align:left}
table.dt th{color:#6f7f8f;font-weight:500}
table.dt td.num{font-variant-numeric:tabular-nums;text-align:right}

/* 作业流程: 上料/下料 两行五步 + 生产指标 */
.flwrap{margin-bottom:10px}
.flhd{display:flex;align-items:center;gap:8px;margin-bottom:6px}
.fltag{font-size:11.5px;font-weight:700;letter-spacing:.5px;padding:2px 10px;border-radius:999px;border:1px solid}
.fltag.up{border-color:#1d6b7f;background:#0d2530;color:#22d3ee}
.fltag.dn{border-color:#7c4a1e;background:#2a1a0b;color:#fbbf24}
.flsub{font-size:11px;color:var(--tx2)}
.flow .step{cursor:default}
.flow .step .no{font-size:10.5px;color:#6f7f8f;letter-spacing:.5px}
.flow .step .nm{font-size:13px;color:#dbe4ee;margin:2px 0 1px;font-weight:600}
.flow .step.on{border-color:#1d6b7f;background:#0d2530}
.flow .step.on .nm{color:#a5f3fc}
.arrow{display:flex;align-items:center;color:#2b3a4a;font-size:15px;flex:0 0 12px}
.kpi{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.kpi .k{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.kpi .k .lb{font-size:11.5px;color:#8a99a8;letter-spacing:.4px}
.kpi .k .vl{font-size:30px;font-weight:700;line-height:1.15;margin-top:4px;font-variant-numeric:tabular-nums}
.kpi .k .un{font-size:12px;color:#8a99a8;margin-left:4px;font-weight:400}
.kpi .k.a .vl{color:#22d3ee}.kpi .k.b .vl{color:#34d399}.kpi .k.c .vl{color:#fbbf24}
.kpi .k .sub{font-size:10.5px;color:#6f7f8f;margin-top:2px}
.kpi .pm{font-size:10px;font-weight:600;padding:1px 7px;border-radius:999px;border:1px solid #2b3a4a;
  color:#8a99a8;background:#0e141b;margin-left:4px;letter-spacing:.2px}
.kpi .pm.run{border-color:#1d6b7f;background:#0d2530;color:#22d3ee}
.kpi .pm.ok{border-color:#166534;background:#0c2417;color:#34d399}
.kpi .pm.warn{border-color:#7c4a1e;background:#2a1a0b;color:#fbbf24}
.liveline{display:flex;align-items:center;gap:10px;margin-top:10px;font-size:11.5px;color:#8a99a8;
  background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:7px 10px}
.liveline b{color:#dbe4ee;font-weight:600}
.liveline .bar{flex:1;margin:0;height:8px}
/* 机种配置表 (配置选择页) */
.mtable{max-height:none;border:1px solid #16202b;border-radius:8px;margin-top:8px}   /* 整表铺开, 由 pane 自身滚动 */
table.mt{width:100%;border-collapse:collapse;font-size:11.5px}
table.mt th{position:sticky;top:0;background:#101822;color:#6f7f8f;font-weight:500;text-align:left;
  padding:6px 8px;border-bottom:1px solid var(--line);white-space:nowrap;z-index:2}
table.mt td{padding:5px 8px;border-bottom:1px solid #16202b;color:#c8d4e0;white-space:nowrap}
table.mt tbody tr:hover td{background:#0e1620}
table.mt td.no{color:#6f7f8f;text-align:right;font-variant-numeric:tabular-nums}
table.mt td.md{color:#dbe4ee;line-height:1.25}
table.mt td.md i{display:block;font-style:normal;font-size:10px;color:#22d3ee;opacity:.85;margin-top:1px}
table.mt .tag{display:inline-block;padding:1px 7px;border-radius:999px;font-size:10.5px;border:1px solid}
table.mt .tag.hs{border-color:#7c4a1e;background:#2a1a0b;color:#fbbf24}
table.mt .tag.ft{border-color:#1d4f63;background:#0d2530;color:#67e8f9}
table.mt .flip{color:#fbbf24}
table.mt .noflip{color:#34d399}
table.mt .tgt{color:#a5f3fc}
/* 配置 */
.cfgs{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.cfg{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px}
.cfg.on{border-color:#1d6b7f;background:#0d2530}
.cfg .h{font-weight:700;font-size:13px;margin-bottom:2px}
.cfg .d{color:var(--tx2);font-size:11px;min-height:32px}
.cfg .u{font-size:24px;font-weight:800;margin:6px 0 0;color:#a5f3fc}
.cfg .u small{font-size:11px;color:var(--tx2);font-weight:400}
.cfg ul{margin:8px 0 0;padding-left:15px;color:#8a99a8;font-size:10.8px;line-height:1.65}

/* 右侧报警 */
aside{display:none!important}
header .hdrctl{display:flex;align-items:center;gap:6px;margin-left:6px}
header .hdrctl .qt{display:flex;gap:5px}
header .hdrctl .qt button{height:26px;padding:0 8px;font-size:11px;white-space:nowrap}
header .hdrctl .spd{display:flex;gap:4px;margin-left:4px}
header .hdrctl .spd button{height:26px;padding:0 6px;font-size:10.5px;min-width:28px}
header .hdrctl .spd button.on{border-color:var(--cy);color:#a5f3fc;background:#0e2a33}
aside .hd{display:flex;align-items:center;justify-content:space-between;padding:10px 11px 8px;border-bottom:1px solid var(--line)}
aside .hd .n{font-size:12px;font-weight:600}
aside .hd button{height:24px;padding:0 8px;font-size:11px}
#evts{flex:1;overflow:auto;padding:6px 8px}
.ev{display:grid;grid-template-columns:52px 1fr;gap:7px;padding:5px 6px;border-radius:6px;font-size:11px;
  border-bottom:1px solid #131c25}
.ev .tm{color:#5d6c7b;font-variant-numeric:tabular-nums}
.ev.warn{background:#2b1d0d}
.ev.err{background:#2b1010}
.ev.warn .tx{color:#fbbf24}
.ev.err .tx{color:#f87171}
aside .uph3{padding:8px 10px 9px;border-bottom:1px solid var(--line);display:flex;flex-direction:column;gap:5px}
aside .uph3 .ut{font-size:11px;color:var(--tx2);display:flex;justify-content:space-between;align-items:center}
aside .uph3 .row{display:flex;align-items:center;gap:6px;font-size:11px;color:#cbd5e1}
aside .uph3 .row .dot{width:7px;height:7px;border-radius:50%;flex:0 0 auto}
aside .uph3 .row .lb{flex:1;min-width:0;white-space:nowrap}
aside .uph3 .row b{font-size:15px;color:#a5f3fc;font-variant-numeric:tabular-nums}
aside .uph3 .row small{font-size:10px;color:var(--tx2);margin-left:2px}
aside .qt{display:grid;grid-template-columns:1fr 1fr;gap:6px;padding:9px 10px;border-top:1px solid var(--line)}
aside .qt button{height:32px;font-size:12px}
aside .spd{display:flex;gap:5px;padding:0 10px 10px}
aside .spd button{flex:1;height:26px;font-size:11px}
aside .spd button.on{border-color:var(--cy);color:#a5f3fc;background:#0e2a33}

footer{display:flex;align-items:center;gap:16px;padding:0 14px;background:var(--panel2);border-top:1px solid var(--line);
  font-size:11.5px;color:#8a99a8}
footer b{color:var(--tx);font-variant-numeric:tabular-nums}
footer .sp{flex:1}
footer .hint{font-size:10.5px;color:#5d6c7b}
footer .sceneLink{display:flex;align-items:center;gap:6px;flex:0 1 430px;min-width:240px}
footer .sceneLink>span{white-space:nowrap;color:#8a99a8}
footer .sceneLink input{flex:1;min-width:120px;height:26px;padding:0 8px;border-radius:6px;border:1px solid var(--line);
  background:#0a1017;color:var(--tx);font:11px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
footer .sceneLink input:focus{outline:none;border-color:var(--cy)}
footer .sceneLink select{flex:1;min-width:180px;height:26px;padding:0 6px;border-radius:6px;border:1px solid var(--line);background:#0b1118;color:#d7e3ee;font:11px/1.2 inherit}
footer .sceneLink select:focus{outline:none;border-color:var(--cy)}
footer .sceneLink button{height:26px;padding:0 9px;font-size:11px;white-space:nowrap}
@media(max-width:1500px){footer .hint{display:none}}

/* 报警弹窗 (P5) */
/* ═══ 帮助文档 ═══ */
#help{position:fixed;inset:0;background:#05080cE6;display:none;z-index:70;padding:28px}
#help.on{display:flex;align-items:stretch;justify-content:center}
#help .doc{width:min(1180px,96vw);background:var(--panel);border:1px solid var(--line);border-radius:12px;
  display:flex;flex-direction:column;overflow:hidden;box-shadow:0 24px 80px #000c}
#help .h{display:flex;align-items:center;gap:10px;padding:12px 14px;border-bottom:1px solid var(--line);background:var(--panel2)}
#help .h .n{font-weight:700;font-size:14px}
#help .h .s{color:var(--tx2);font-size:11.5px}
#help .h .sp{flex:1}
#help .h button{height:26px;padding:0 10px;font-size:12px}
#help .body{display:grid;grid-template-columns:210px 1fr;min-height:0;flex:1}
#help nav2, #help .toc{background:var(--panel2);border-right:1px solid var(--line);padding:10px 8px;overflow:auto}
#help .toc a{display:block;padding:8px 10px;border-radius:7px;color:#b7c4d1;text-decoration:none;font-size:12.5px;margin-bottom:4px}
#help .toc a:hover{background:#16202b}
#help .toc a.on{background:#0e2a33;border:1px solid #1d5c6b;color:#a5f3fc}
#help .toc .g{color:#5d6c7b;font-size:10.5px;letter-spacing:1px;padding:8px 10px 4px}
#help .ct{overflow:auto;padding:16px 22px 40px;scroll-behavior:smooth}
.pdfttl{display:none}
body.print .pdfttl{display:block;margin:0 0 12px;padding-bottom:8px;border-bottom:2.5px solid #0b5f70}
body.print .pdfttl .t1{font-size:19px;font-weight:700;color:#0b3d49;letter-spacing:.3px}
body.print .pdfttl .t2{font-size:10.5px;color:#5b6b78;margin-top:5px;line-height:1.7}
#help .ct h2{font-size:15px;margin:0 0 6px;color:#a5f3fc;scroll-margin-top:8px}
#help .ct h2:not(:first-child){margin-top:26px;padding-top:18px;border-top:1px solid var(--line)}
#help .ct h4{font-size:12.5px;margin:14px 0 6px;color:#cbd5e1}
#help .ct p,#help .ct li{font-size:12.5px;line-height:1.85;color:#a9b8c6}
#help .ct ul,#help .ct ol{margin:4px 0 8px;padding-left:20px}
#help .ct code{background:#0a1017;border:1px solid var(--line);border-radius:4px;padding:0 4px;font-size:11.5px;color:#fbbf24}
#help table.hp{width:100%;border-collapse:collapse;margin:6px 0 10px;font-size:12px}
#help table.hp th,#help table.hp td{border:1px solid #17222d;padding:6px 8px;text-align:left;vertical-align:top}
#help table.hp th{background:#131c25;color:#8a99a8;font-weight:500;white-space:nowrap}
#help .badge{font-size:10px;padding:1px 5px;border-radius:4px;border:1px solid;white-space:nowrap}
#help .badge.on{color:#34d399;border-color:#1d6b4f;background:#0d2b21}
#help .badge.off{color:#fbbf24;border-color:#6b551d;background:#2b230d}
#help .callout{border-left:3px solid #1d6b7f;background:#0d1c24;padding:8px 12px;border-radius:0 7px 7px 0;
  font-size:12px;color:#9fb6c4;margin:8px 0 10px}
#help .callout.warn{border-color:#6b551d;background:#1e1809;color:#d6c08a}
body.figure #ageRow{display:none}
body.figure header,body.figure footer,body.figure nav,body.figure aside{display:none!important}
body.figure #app{grid-template-rows:1fr!important}
body.figure .body{grid-template-rows:1fr!important}
body.figure .body{grid-template-columns:1fr!important}
body.figure main{overflow:hidden}
body.figure .pane{padding:16px 18px}
body.figure #p-ov{padding:0}
body.figure #scene{height:100%}
#help figure.fig{margin:10px 0 16px;background:#080d13;border:1px solid var(--line);border-radius:8px;padding:7px}
#help figure.fig img{width:100%;display:block;border-radius:5px}
#help figure.fig figcaption{font-size:11.5px;color:#7d8b99;padding:7px 3px 2px;line-height:1.6}
#help svg.dia{width:100%;height:auto;display:block;margin:10px 0 6px;background:#0a1017;border:1px solid var(--line);border-radius:8px}
@page{size:A4;margin:13mm 11mm}
html.printing{background:#fff!important}
@media print{html,body{background:#fff!important}}
@page{margin:13mm 11mm}
body.print{overflow:auto!important;background:#fff!important}
body.print header,body.print footer,body.print nav,body.print aside,body.print #login,body.print #app,body.print #dlg{display:none!important}
body.print #help{position:static!important;display:block!important;background:#fff!important;padding:0!important;inset:auto!important;overflow:visible!important;height:auto!important}
body.print,body.print html{height:auto!important;overflow:visible!important}
body.print #help .doc{width:100%!important;max-width:none!important;border:0!important;border-radius:0!important;
  box-shadow:none!important;background:#fff!important;display:block!important;overflow:visible!important;height:auto!important}
body.print #help .h{display:none!important}
body.print #help .body{display:block!important;overflow:visible!important;height:auto!important}
body.print #help .toc{display:none!important}
body.print #help .ct{overflow:visible!important;padding:0!important}
body.print #help .ct h2{color:#0b5f70!important;break-after:avoid}
body.print #help .ct h2:not(:first-child){margin-top:18px!important;padding-top:12px!important;border-top:1px solid #dde3e7!important}
body.print #help table.hp,body.print #help figure.fig,body.print #help svg.dia,body.print #help .callout{break-inside:avoid}
body.print #help li,body.print #help p{orphans:2;widows:2}
body.print #help p,body.print #help li{color:#1f2a33!important}
body.print #help table.hp th,body.print #help table.hp td{border-color:#c8d0d6!important;color:#111!important}
body.print #help table.hp th{background:#eef2f5!important;color:#333!important}
body.print #help code{background:#f2f5f7!important;color:#b45309!important}
body.print #help .callout{background:#f4f8fa!important;color:#1f3a44!important;border-color:#0b6b7f!important}
body.print #help .callout.warn{background:#fdf8ea!important;color:#5b4410!important;border-color:#a17a12!important}
body.print #help figure.fig{background:#fff!important;border-color:#c8d0d6!important}
body.print #help figure.fig figcaption{color:#555!important}
body.print #help svg.dia{background:#fff!important;border-color:#c8d0d6!important}
body.print #help .badge.on{color:#0a6b3f!important;border-color:#0a6b3f!important;background:#eefaf3!important}
body.print #help .badge.off{color:#8a6310!important;border-color:#8a6310!important;background:#fdf7e6!important}
#dlg{position:fixed;inset:0;background:#0009;display:none;align-items:center;justify-content:center;z-index:60}
#dlg.on{display:flex}
#dlg .w{width:460px;background:var(--panel);border:1px solid #7f1d1d;border-radius:10px;box-shadow:0 20px 60px #000a}
#dlg .h{display:flex;align-items:center;justify-content:space-between;padding:10px 12px;border-bottom:1px solid var(--line)}
#dlg .h .n{color:#f87171;font-weight:700;font-size:13px}
#dlg .h button{width:26px;height:26px;line-height:1;font-size:15px}
#dlg .b{padding:14px 14px 16px;font-size:12.5px;line-height:1.8;color:#cbd5e1}
#dlg .b code{color:#fbbf24}
#dlg .f{display:flex;justify-content:flex-end;gap:8px;padding:0 14px 14px}
#dlg .f button{height:30px;padding:0 14px}
</style>
</head>
<body>

<!-- ═══ P1 用户登录 ═══ -->
<div id="login">
  <div class="box">
    <h1>用户登录</h1>
    <div class="sub">HMI 人机交互 · Z100FD 摆盘工位 · 工位场景 space/tray/scene_marvin_900</div>
    <label>用户名</label><input id="u" value="operator" autocomplete="off">
    <label>密码</label><input id="p" type="password" value="operator" autocomplete="off">
    <button class="go" id="lg">登 录</button>
    <div class="note">演示门禁：任意非空用户名/密码即可进入，本页不做鉴权。接真机时换成账号服务 (LDAP/OPC UA 用户) 再开。</div>
  </div>
</div>

<!-- ═══ P2 主界面 ═══ -->
<div id="app">
  <header>
    <div class="logo">Z-MAX <b>HMI 人机交互</b> · Z100FD</div>
    <div class="lamp"><i class="dot stop" id="dRun"></i><span id="tRun">停止</span></div>
    <div class="lamp"><i class="dot stop" id="dAlm"></i><span id="tAlm">无报警</span></div>
    <div class="hdrctl">
      <div class="qt">
        <button id="btnRun" style="border-color:#1d6b4f;color:#86efac">▶ 开始</button>
        <button id="btnStop">■ 停止</button>
        <button id="btnHome">↺ 双臂复位</button>
        <button id="btnRe">⟳ 复位场景</button>
      </div>
      <div class="spd" id="spds"></div>
    </div>
    <div class="sp"></div>
    <div class="who">操作员 <b id="who">operator</b></div>
    <button id="btnHelp" title="操作说明 / 功能说明" style="border-color:#1d6b7f;color:#a5f3fc">? 帮助</button>
    <button id="btnFs" title="F11 也可切全屏">⛶ 全屏</button>
    <button id="btnAlm">报警弹窗</button>
    <button id="btnOut">退出登录</button>
  </header>

  <div class="body">
    <nav>
      <div class="hd">功能界面</div>
      <button class="it on" data-p="ov">📊 总览</button>
      <button class="it" data-p="ctl">🎛 控制面板</button>
      <button class="it" data-p="flw">🧭 作业流程</button>
      <button class="it" data-p="cfg">⚙ 配置选择</button>
      <a class="it" href="/space/tray/hmi/manifold" target="_blank"
         style="text-decoration:none;display:flex;align-items:center;justify-content:flex-start">🧿 流形 6 窗 ↗</a>
      <div class="grow"></div>
      <div class="dev">自动化设备<span class="tag off">预留</span><br>本场景无执行机构</div>
    </nav>

    <main>
      <!-- 总览 -->
      <section class="pane flex on" id="p-ov">
        <h3 class="sec">工位场景实时画面 <span class="tag on">真件 · 3D 场景</span></h3>
        <div id="views">
          <div id="hmiUph" title="各色实测 UPH（整线 · 件/h；与配置选择同源）">
            <div class="ut"><span>各色实测 UPH</span><b>件/h</b></div>
            <div class="row" title="红色拉环 · 不翻面（优化 1208 件/h；底线 900）"><i class="dot" style="background:#ef4444"></i><span class="lb">红·不翻面</span><b id="uphRed">1208</b></div>
            <div class="row" title="绿色拉环 · 翻面（优化 886 件/h；底线 660）"><i class="dot" style="background:#22c55e"></i><span class="lb">绿·翻面</span><b id="uphGreen">886</b></div>
            <div class="row" title="黄色拉环 · 散热片（优化 604 件/h；底线 450）"><i class="dot" style="background:#eab308"></i><span class="lb">黄·散热片</span><b id="uphYellow">604</b></div>
          </div>
          <div class="vw big" data-v="scene">
            <div class="vh"><b>① 场景 3D</b><span class="cid">space/tray/scene_marvin_900_state</span><span class="zoom">⛶ 点击放大</span></div>
            <div class="vb">
              <iframe id="scene" data-src="/space/tray/scene_marvin_900_state?hmi=1"></iframe>
              <img id="liveMain" class="liveMain" alt="执行页实时三维画面">
              <div id="overlay">
                步 <b id="oStep">—</b> / <b id="oN">—</b>　<span id="oWhat">—</span><br>
                件 <b id="oMod">—</b>　<b id="oPhase">—</b><br>
                <span id="ageRow">帧龄 <b id="oAge">—</b> s　</span>倍速 <b id="oSpd">—</b>
              </div>
            </div>
          </div>
          <div class="vw small" data-v="chest">
            <div class="vh" title="胸前 Gemini 435 (嵌入身体前部平面, 实际向下俯 40°)"><b>② 胸前</b><span class="cid">Gemini 435 · 俯 40°</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="camImg" data-cam="chest" alt="胸前相机"><div class="catcher"></div></div>
          </div>
          <div class="vw small" data-v="top">
            <div class="vh"><b>③ 俯视</b><span class="cid">88° 俯视 · 红圈=引力坑</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="camImg" data-cam="top" alt="俯视"><span id="attrNow" class="attrTag">引力坑 —</span><div class="catcher"></div></div>
          </div>
          <div class="vw small" data-v="headL">
            <div class="vh" title="头部左侧视 Gemini 305 (朝 +Y, 向下俯 35°)"><b>④ 环左</b><span class="cid">Gemini 305 · 俯 35°</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="camImg" data-cam="headL" alt="头部左侧视相机"><div class="catcher"></div></div>
          </div>
          <div class="vw small" data-v="headR">
            <div class="vh" title="头部右侧视 Gemini 305 (朝 −Y, 向下俯 35°)"><b>⑤ 环右</b><span class="cid">Gemini 305 · 俯 35°</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="camImg" data-cam="headR" alt="头部右侧视相机"><div class="catcher"></div></div>
          </div>
          <div class="vw small" data-v="ringF">
            <div class="vh" title="顶视相机上方 φ200 安装环 · 前视相机 (朝 +X, 俯 45°)"><b>⑥ 环前</b><span class="cid">安装环前视 · 俯 45°</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="camImg" data-cam="ringF" alt="环前视相机"><div class="catcher"></div></div>
          </div>
          <div class="vw small" data-v="ringB">
            <div class="vh" title="顶视相机上方 φ200 安装环 · 后视相机 (朝 −X, 俯 45°)"><b>⑦ 环后</b><span class="cid">安装环后视 · 俯 45°</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="camImg" data-cam="ringB" alt="环后视相机"><div class="catcher"></div></div>
          </div>
        </div>
      </section>

      <!-- 控制面板 P3 -->
      <section class="pane" id="p-ctl">
        <div class="kpis">
          <div class="kpi"><div class="k">已上料</div><div class="v" id="kLoad">—<small>件</small></div></div>
          <div class="kpi"><div class="k">当前工序</div><div class="v" id="kProc" style="font-size:15px">—</div></div>
          <div class="kpi"><div class="k">配置 UPH</div><div class="v" id="kUph">—<small>双臂</small></div></div>
          <div class="kpi"><div class="k">节拍</div><div class="v" id="kCt">—<small>s/件</small></div></div>
          <div class="kpi"><div class="k">报警</div><div class="v" id="kAlm">0</div></div>
        </div>

        <div class="grid2" style="margin-bottom:10px">
          <div class="card">
            <div class="t"><div class="n">吸盘 1–4<span class="tag off">预留</span></div></div>
            <div class="bank" id="suck"></div>
          </div>
          <div class="card">
            <div class="t"><div class="n">夹爪 1–4<span class="tag off">预留</span></div></div>
            <div class="bank" id="grip"></div>
          </div>
        </div>

        <div class="grid3">
          <div class="card vc">
            <div class="t"><div class="n">变距模组 1–2<span class="tag off">预留</span></div></div>
            <div class="bank two" id="pitch"></div>
          </div>
          <div class="card">
            <div class="t"><div class="n">机械臂 1 (R)<span class="tag on">真件</span></div>
              <div style="font-size:10.5px;color:var(--tx2)">6 轴 × 正反 · 单步 3°</div></div>
            <div class="arm" id="armR"></div>
          </div>
          <div class="card">
            <div class="t"><div class="n">机械臂 2 (L)<span class="tag on">真件</span></div>
              <div style="font-size:10.5px;color:var(--tx2)">6 轴 × 正反 · 单步 3°</div></div>
            <div class="arm" id="armL"></div>
          </div>
        </div>

        <div class="card">
          <div class="t"><div class="n">面板说明</div></div>
          <div style="font-size:11.5px;color:#8a99a8;line-height:1.85">
            机械臂按键直接改 3D 场景里的 FK 关节角 (q) → 画面立刻跟着动，读数取自场景真值 TCP。<br>
            吸盘 / 夹爪 / 变距模组本工位没有对应执行机构，按规格保留面板，点了只记事件 (标「预留」)，不假装动作。
          </div>
        </div>
      </section>

      <!-- 作业流程 P4 -->
      <section class="pane" id="p-flw">
        <h3 class="sec">作业流程 — scene_marvin_900 甘特图拆解步骤（红6步 / 绿7步 / 黄6步 · 实时同步） <span class="tag on">当前甘特步实时高亮</span></h3>
        <div class="uxguide" aria-label="作业流程操作指引">
          <div class="uxh">🧭 操作指引 · 作业流程 <span class="uxsub">如何操作｜启动 → 读三色甘特拆解 → 看指标 → 异常/复位</span></div>
          <div class="uxsteps">
            <div class="uxstep"><b><i>1</i>启动自动流程</b>右侧点「▶ 开始」后教师按 红4→绿2→黄1 的 7 盘顺序运行；本页自动跟步，无需翻页；点「■ 停止」暂停。</div>
            <div class="uxstep"><b><i>2</i>读三色甘特拆解</b>红·不翻面 6 步：①接近→②吸取→③抬起→④移载→⑤放置→⑥退出；绿·翻面 7 步：①吸取→②送夹→③退避→④翻面→⑤再吸→⑥放置→⑦停放；黄·散热片 6 步：同红 6 步（薄片夹侧夹、接近慢速×3）。当前色行与当前步骤实时高亮。</div>
            <div class="uxstep"><b><i>3</i>看生产指标</b>产量 / UPH / 生产节拍取 scene_marvin_900 真源实时计算；下方实时行显示步号、动作、阶段、已完成件数。</div>
            <div class="uxstep"><b><i>4</i>异常与复位</b>报警弹窗看详情、事件流看历史；「↺ 双臂复位」「⟳ 复位场景」在右侧；本页只展示上料正向流程。</div>
          </div>
        </div>

        <div class="flwrap">
          <div class="flhd"><span class="fltag up">上料</span><span class="flsub">方盘 → Tray 盘 · scene_marvin_900 甘特拆解步骤（与场景右侧甘特图同源）</span></div>
          <div class="gflow" id="flow"></div>
          <div class="liveline" style="margin-top:0">
            <span>当前甘特步 <b id="gStepNow">—</b></span>
            <span>当前配置 <b id="gCfgNow">—</b></span>
            <span>场景动作 <b id="gActNow">—</b></span>
          </div>
        </div>

        <h3 class="sec" style="margin-top:14px">生产指标</h3>
        <div class="kpi">
          <div class="k a"><div class="lb">产量 <span class="pm" id="kPTag">待机</span></div>
            <div class="vl"><span id="kProd">0</span><span class="un">个</span></div>
            <div class="sub">目标 3600 个/班 · 本批计划 360 件</div></div>
          <div class="k b"><div class="lb">UPH <span style="font-size:10.5px;opacity:.75">Unit per hour</span> <span class="pm" id="kUTag">目标 969</span></div>
            <div class="vl"><span id="kUphL">—</span><span class="un">个/小时</span></div>
            <div class="sub" id="kUphSub">实测 = 3600 ÷ 实测节拍</div></div>
          <div class="k c"><div class="lb">生产节拍 <span class="pm" id="kCTag">目标 4.00 s</span></div>
            <div class="vl"><span id="kCtL">—</span><span class="un">秒/个</span></div>
            <div class="sub" id="kCtSub">实测 = 机器时间 ÷ 完成件数</div></div>
        </div>

        <div class="liveline">
          <span>实时　步 <b id="fStep">—</b></span>
          <span>动作 <b id="fWhat">—</b></span>
          <span><b id="fPhase">—</b></span>
          <span>已完成 <b id="fMod">—</b> 件</span>
          <div class="bar"><i id="prog"></i></div>
        </div>
      </section>

      <!-- 配置 P2 配置选择 -->
      <section class="pane" id="p-cfg">
        <h3 class="sec">配置选择 — 三套正向工艺配置（仿真实测 UPH）</h3>
        <div class="uxguide" aria-label="配置选择操作指引">
          <div class="uxh">🧭 操作指引 · 配置选择 <span class="uxsub">如何操作｜选配置 → 查机种 → 导出 → 确认生效范围</span></div>
          <div class="uxsteps">
            <div class="uxstep"><b><i>1</i>选择配置</b>点击三张配置卡（红=不翻面 1208 / 绿=翻面 886 / 黄=散热面 604 件/h 优化配置；底线 900/660/450；整线 969）；选中卡高亮，KPI 与节拍同步更新。</div>
            <div class="uxstep"><b><i>2</i>按机种核对</b>下方工艺主数据表按「机种→物理形态→来料状态→正向动作策略」查阅；散热片定制抓取不翻转，平顶拉环朝下翻转 180°。</div>
            <div class="uxstep"><b><i>3</i>导出数据</b>点「⬇ 导出 Excel (三配置)」下载 9 张表：UPH 总览 / 三配置 UPH / 动作拆解 / 辅助动作 / 甘特图 / 甘特拆解步骤 / BOM 清单（传感器/执行器/控制器）/ 参数与达标 / 口径来源。</div>
            <div class="uxstep"><b><i>4</i>生效范围</b>配置只切换本页节拍/UPH 口径与 KPI 显示，不改变场景 7 盘顺序与教师动作；右侧三色实测 UPH 始终与 900 实跑数据同源。</div>
          </div>
        </div>
        <div class="cfgs" id="cfgs"></div>
        <div class="card" style="margin-top:10px">
          <div class="t"><div class="n">机种 · 来料形态与正向动作策略 (11 种)</div>
            <span style="font-size:10.5px;color:#6f7f8f;border:1px solid #1e2a36;border-radius:999px;padding:1px 8px">工艺主数据</span></div>
          <div class="mtable">
            <table class="mt">
              <thead><tr>
                <th style="width:40px">序号</th><th style="min-width:200px">机种</th><th style="width:78px">物理形态</th>
                <th>正向来料状态</th><th>正向动作策略</th><th style="width:76px">目标状态</th>
              </tr></thead>
              <tbody>
            <tr><td class="no">1</td><td class="md">800G DR8 IHS(699)<i>GEN2 AWS</i></td><td><span class="tag hs">散热片</span></td><td>标签朝上, 拉环朝上</td><td class="noflip">定制抓取, 不翻转</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">2</td><td class="md">800G DR8 IHS(688)<i>GEN2 OSFP112 DR8</i></td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">3</td><td class="md">800G DR8 RHS(699)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">4</td><td class="md">800G 2xFR4(699)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">5</td><td class="md">800G 2xFR4(678)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">6</td><td class="md">800G 2xFR4(688)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">7</td><td class="md">800G 2xFR4(666)<i>GEN2</i></td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">8</td><td class="md">800G GFR4(666)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">9</td><td class="md">1.6T DR8(678)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝上</td><td class="noflip">平顶吸取, 不翻转</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">10</td><td class="md">1.6T DR8(699)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝上</td><td class="noflip">平顶吸取, 不翻转</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">11</td><td class="md">800G PSM8<i>GEN2</i></td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
              </tbody>
            </table>
          </div>
          <div style="font-size:11px;color:#8a99a8;line-height:1.7;margin-top:6px">
            散热片机型采用定制抓取(不翻转); 平顶机型按来料拉环朝下 → 平顶吸取翻转 180°; 1.6T DR8 来料已拉环朝上, 平顶吸取不翻转。目标状态统一为拉环朝上。本表仅保留正向动作策略。
          </div>
        </div>
        <div class="card" style="margin-top:10px">
          <div class="t"><div class="n">导出</div><button id="btnXls">⬇ 导出 Excel (三配置)</button></div>
          <div style="font-size:11.5px;color:#8a99a8;line-height:1.8">
            Excel 含 9 表: UPH总览 (三配置并排) / 三配置UPH / 动作拆解 / 辅助动作 / 甘特图 (实跑14段) / 甘特拆解步骤 (红6/绿7/黄6) / BOM清单 (传感器11+执行器9+控制器4) / 参数与达标 / 口径与来源（全部为 900 实跑数据）。
          </div>
        </div>
      </section>
    </main>

    <aside>
      <div class="hd"><div class="n">报警 / 事件</div><button id="btnClr">清空</button></div>
      <div id="evts"></div>
    </aside>
  </div>

  <footer>
    <span>场景 <b id="ftScene">space/tray/scene_marvin_900_state</b></span>
    <span>批次 <b id="bN">7 盘 / 210 件</b></span>
    <span>上料 <b id="bL">7 盘 · 210 件</b></span>
    <div class="sceneLink" title="HMI 场景源头：下拉选择，切换后立即生效">
      <span>场景源头</span>
      <select id="sceneUrl" spellcheck="false" autocomplete="off">
        <option value="/space/tray/scene_marvin_900_state?hmi=1">状态空间 scene_marvin_900_state</option>
        <option value="/space/tray/scene_marvin_900?hmi=1">基线 scene_marvin_900</option>
      </select>
      <button id="sceneUrlApply" type="button">应用</button>
    </div>
    <div class="sp"></div>
    <span class="hint">机械臂/播放为真件；吸盘·夹爪·变距为预留 · 门禁为演示</span>
    <span id="clk">--:--:--</span>
  </footer>
</div>

<!-- ═══ 帮助文档 (总览 / 控制面板 / 作业流程 / 配置选择) ═══ -->
<div id="help">
  <div class="doc">
    <div class="h">
      <div class="n">HMI 人机交互 · 操作与功能说明</div>
      <div class="s">总览 / 控制面板 / 作业流程 / 配置选择</div>
      <div class="sp"></div>
      <button id="helpPdf" style="border-color:#1d6b7f;color:#a5f3fc">⬇ 导出 PDF</button>
      <button id="helpTop">回到顶部</button>
      <button id="helpX">关闭 ✕</button>
    </div>
    <div class="body">
      <div class="toc">
        <div class="g">入门</div>
        <a href="#h-start" class="on">① 快速上手</a>
        <div class="g">四个界面</div>
        <a href="#h-ov">② 总览</a>
        <a href="#h-ctl">③ 控制面板</a>
        <a href="#h-flw">④ 作业流程</a>
        <a href="#h-cfg">⑤ 配置选择</a>
        <div class="g">口径</div>
        <a href="#h-lim">⑥ 真件/预留与限制</a>
      </div>
      <div class="ct" id="helpCt">
        <div class="pdfttl">
          <div class="t1">HMI 人机交互 · 操作与功能说明</div>
          <div class="t2">适用界面：总览 / 控制面板 / 作业流程 / 配置选择　·　服务地址 http://127.0.0.1:8888/space/tray/hmi　·　导出时间 <b id="pdfDate">—</b></div>
        </div>

        <h2 id="h-start">① 快速上手 (3 步)</h2>
        <p>本界面是 Z100FD 摆盘工位的操作界面：左边选界面，中间看画面/流程，右边看报警并控制播放。</p>
        <ol>
          <li><b>登录</b>：用户名、密码任意非空即可进入（当前是演示门禁，不做鉴权）。</li>
          <li><b>点「▶ 开始」</b>（右下角）：3D 场景开始播放双臂全流程，步序与工序开始走。</li>
          <li><b>看「作业流程」页</b>：当前工序会高亮，进度条和已完成模块数实时更新。</li>
        </ol>
        <div class="callout">首次进入要等 5–20 秒：页面在拉 <code>plan.json</code>(864 步) 和 <code>ik.json</code>(745KB 逆解表)。这期间总览左上角显示「场景未就绪 (等 plan/ik)」，属正常；超过 9 秒未就绪会自动重载一次。</div>

        <h2 id="h-ov">② 总览 — 3D 实时画面</h2>
        <p>把工位场景（桌子 + 三层架子车 ×2 + tray 料盘 6 层 + 方盘 36 只 + 光模块 432 个 + 双臂）实时嵌进来，嵌入 <code>/space/tray/scene_marvin_900</code> 的 Marvin Pro 工位场景。</p>
        <figure class="fig">
          <img src="/space/tray/hmi/fig/ov.png" alt="总览界面">
          <figcaption>图 1 · 总览界面实际画面：中间是 3D 工位（桌子 / 两台三层架子车 / 6 层 tray / 方盘 / 光模块 / 双臂），左上角叠加层显示 步序·件数·动作·阶段·帧龄·倍速，右侧是报警事件流与播放控制。图中为播放到 step 150 的状态（tray 已叠 2 层）。</figcaption>
        </figure>
        <h4>界面元素</h4>
        <table class="hp">
          <tr><th>元素</th><th>含义</th><th>操作</th></tr>
          <tr><td>中间画面</td><td>双臂全流程动画：方盘取件 → tray 槽位 → 6 盘装满 → 反向倒回空方盘</td><td>拖动 = 旋转视角；滚轮 = 缩放</td></tr>
          <tr><td>步 x / 432</td><td>当前步序（每侧 432 步，双臂共 864 步）</td><td>—</td></tr>
          <tr><td>件 n</td><td>已完成搬运的模块数（1 步 = 1 个模块）</td><td>—</td></tr>
          <tr><td>阶段</td><td>上料（方盘→tray）/ 下料(倒盘)（tray→方盘）</td><td>—</td></tr>
          <tr><td>帧龄</td><td>距上一帧渲染的秒数。<b>0.0x 秒 = 正常刷新</b>；持续变大说明卡顿/掉帧</td><td>—</td></tr>
          <tr><td>倍速</td><td>当前播放倍速（×1 ~ ×64）</td><td>右侧面板底部切换</td></tr>
        </table>
        <h4>全局控制（右侧面板，任何页都在）</h4>
        <table class="hp">
          <tr><th>按钮</th><th>作用</th></tr>
          <tr><td>▶ 开始 / ■ 停止</td><td>播放或暂停全流程；停止只暂停，不重置位置</td></tr>
          <tr><td>↺ 双臂复位</td><td>两臂关节回到初始位（q0），不影响已摆好的模块</td></tr>
          <tr><td>⟳ 复位场景</td><td>整页重载：场景、计划、逆解、模块全部回到初始态</td></tr>
          <tr><td>×1 … ×64</td><td>播放倍速。算节拍/UPH 时用 ×1，演示看效果用 ×16~×64</td></tr>
        </table>
        <h4>报警 / 事件面板</h4>
        <p>右侧从上到下记录事件（登录、播放、切配置、轴点动、预留件被点击）。红底 = 报警，黄底 = 提醒。<b>清空</b>只清列表，不清设备状态。顶栏「报警弹窗」按钮会把最近一次报警放大显示（对应 Visio 的 P5 弹窗）。</p>

        <h2 id="h-ctl">③ 控制面板 — 手动点动与部件状态</h2>
        <p>按 Visio P3 规格排布：吸盘 1–4、夹爪 1–4、变距模组 1–2、机械臂 1–2。顶部 6 个 KPI 显示已上料 / 已下料 / 当前工序 / 配置 UPH / 节拍 / 报警数。</p>
        <figure class="fig">
          <img src="/space/tray/hmi/fig/ctl.png" alt="控制面板">
          <figcaption>图 2 · 控制面板实际界面：第一行 吸盘 1–4 / 夹爪 1–4（预留，只记事件）；第二行 变距模组 1–2（输入间距 + 执行 + 实时位置）；下面两列为机械臂 1 (R) / 机械臂 2 (L) 各 6 轴 ±3°，标题显示 TCP 坐标，底部「复位此臂」。</figcaption>
        </figure>
        <table class="hp">
          <tr><th>区块</th><th>功能</th><th>口径</th></tr>
          <tr><td>机械臂 1 (R) / 机械臂 2 (L)</td><td>每臂 6 轴，每轴 <code>−</code> / <code>+</code> 各 3°；行尾显示该轴当前角度；标题显示 TCP 坐标；底部「复位此臂」</td><td><span class="badge on">真件</span> 直接改 3D 里的 FK 关节角，画面同步动，读数取自场景真值</td></tr>
          <tr><td>吸盘 1–4（吸 / 放）</td><td>点「吸」灯亮、点「放」灯灭，并记一条事件</td><td><span class="badge off">预留</span> 本工位无真空通道，不发指令、不假装动作</td></tr>
          <tr><td>夹爪 1–4（夹 / 松）</td><td>同上</td><td><span class="badge off">预留</span> 无夹爪执行器</td></tr>
          <tr><td>变距模组 1–2</td><td>输入目标间距(mm) → 「执行」→ 显示"指令 xx mm (未下发)"</td><td><span class="badge off">预留</span> 无变距轴</td></tr>
        </table>
        <div class="callout warn">轴角度在 &gt;157°（2.75 rad）时会弹「接近软限位」报警——这是真判据，不是演示文案。点动到限位附近请用「复位此臂」退回来。</div>
        <p>为什么只给机械臂做真件：本工位的仿真里只有双臂有运动学模型（urdf FK），吸盘/夹爪/变距没有执行机构。给它们做假动作会让"看到的"和"实际发生的"脱节，所以统一标「预留」，点只记事件。</p>

        <h2 id="h-flw">④ 作业流程 — scene_marvin_900 甘特图拆解步骤（红6 / 绿7 / 黄6）</h2>
        <p>作业流程按 /space/tray/scene_marvin_900 场景右侧甘特图的拆解步骤展示，随教师循环实时高亮。当前动作与已摆件数直接取 3D 场景教师与 TAKT 状态。</p>
        <table class="hp">
          <tr><th>配置 / 颜色</th><th>甘特拆解步骤（按顺序）</th></tr>
          <tr><td>红 · 配置1（不翻面）</td><td>① 接近 → ② 吸取（R1/L4，pick4）→ ③ 抬起 → ④ 移载 → ⑤ 放置（5件/拍）→ ⑥ 退出</td></tr>
          <tr><td>绿 · 配置2（翻面）</td><td>① 吸取 → ② 送夹（flipS / flipN 叉口）→ ③ 退避 → ④ 翻面 180° → ⑤ 再吸 → ⑥ 放置 → ⑦ 停放</td></tr>
          <tr><td>黄 · 配置3（散热片）</td><td>① 接近（薄片夹慢速×3）→ ② 吸取（侧夹散热片）→ ③ 抬起 → ④ 移载 → ⑤ 放置 → ⑥ 退出（R1+L1=2件/拍）</td></tr>
        </table>
        <ul>
          <li><b>当前步</b>：步序 x/210、场景动作、当前配置色行与当前甘特步骤实时高亮、已上料件数实时刷新。</li>
          <li><b>批次</b>：红 4 盘 → 绿 2 盘 → 黄 1 盘，共 7 盘 / 210 件（与 HMI 默认 900 变体一致）。</li>
          <li><b>甘特对应</b>：红/黄使用 6 步行（approach / pick / lift / over / place / retreat，4吸盘为 pick4/lift4/over4/place4/retreat4），绿使用 7 步行（pick / toClamp / retract / flip / pickFlipped / place / park）。</li>
        </ul>
        <div class="callout">作业流程只展示上料；下料 / 反向倒盘不在本工位界面中显示。导出 Excel 含「甘特图」与「甘特拆解步骤」表。</div>

        <h2 id="h-cfg">⑤ 配置选择 — 三套正向工艺配置</h2>
        <p>点卡片切换配置，页面顶部「配置 UPH」「节拍」会同步变化；当前选中的卡片高亮。</p>
        <table class="hp">
          <tr><th>配置</th><th>工艺</th><th>单件节拍</th><th>实测 UPH</th></tr>
          <tr><td>配置1 标准摆盘</td><td>不翻面 · 红色拉环光模块</td><td>2.98 s</td><td>1208 件/h（整线，底线 900）</td></tr>
          <tr><td>配置2 增加翻面</td><td>翻面带红色拉环光模块</td><td>4.06 s</td><td>886 件/h（整线，底线 660）</td></tr>
          <tr><td>配置3 带散热面</td><td>带散热面光模块（薄片夹侧夹慢速+力控）</td><td>5.96 s</td><td>604 件/h（整线，底线 450）</td></tr>
        </table>
        <div class="callout warn">优化配置（红4→绿2→黄1，7 盘/210 件，整线 969 件/h · 780 s · 3.71 s/件）：配置1 红 120 件/1208 件/h = 2.98 s/件 · 357.6 s；配置2 绿 60 件/886 件/h = 4.06 s/件 · 243.8 s；配置3 黄 30 件/604 件/h = 5.96 s/件 · 178.8 s。底线：红 ≥900、绿 ≥660、黄 ≥450 件/h；三色底线同时取最低仅 722 件/h，不能到 969，故按等余量（约 1.34× 底线）优化为 1208/886/604。</div>

        <h2 id="h-lim">⑥ 真件 / 预留与限制</h2>
        <table class="hp">
          <tr><th>项目</th><th>状态</th><th>说明</th></tr>
          <tr><td>机械臂 12 轴点动</td><td><span class="badge on">真件</span></td><td>改 3D 场景 FK 关节角；未下发真机</td></tr>
          <tr><td>播放/停止/倍速/工序跟随</td><td><span class="badge on">真件</span></td><td>按 plan.json 的真实步序与节拍走</td></tr>
          <tr><td>吸盘 / 夹爪 / 变距模组</td><td><span class="badge off">预留</span></td><td>无执行机构，只记事件</td></tr>
          <tr><td>登录门禁</td><td><span class="badge off">演示</span></td><td>任意非空账号可进；接真机要换成账号服务</td></tr>
          <tr><td>真机下发</td><td><span class="badge off">未接</span></td><td>本页只驱动仿真；机器狗/机械臂真机指令走 8793 授权链</td></tr>
        </table>
        <h4>常见现象</h4>
        <ul>
          <li><b>画面全白/没内容</b>：等 plan/ik 加载完成（5–20s），或点「⟳ 复位场景」重载。</li>
          <li><b>步数一直不动</b>：右上角状态灯是否为"运行"；在「控制面板」里点轴只动那一个关节，不会推进流程。</li>
          <li><b>帧龄越来越大</b>：机器负载高或倍速过大，降到 ×8 以下再看。</li>
          <li><b>切页后画面停了</b>：正常设计上不会停（面板是叠放不是隐藏）；若真停了点「▶ 开始」恢复。</li>
        </ul>
        <p style="color:#5d6c7b;font-size:11.5px;margin-top:18px">Esc 或右上「关闭 ✕」退出帮助。页面地址 <code>/space/tray/hmi</code>，加 <code>?help=1</code> 可直接打开本说明。</p>

      </div>
    </div>
  </div>
</div>

<!-- ═══ P5 报警弹窗 ═══ -->
<div id="dlg">
  <div class="w">
    <div class="h"><div class="n">⚠ 显示报错</div><button id="dlgX">X</button></div>
    <div class="b" id="dlgB">—</div>
    <div class="f"><button id="dlgOk">知道了</button></div>
  </div>
</div>

<script>
const $=s=>document.querySelector(s), ce=(t,c)=>{const e=document.createElement(t);if(c)e.className=c;return e;};
const EV=[];
let PLAN=null, NSTEP=0, RUN=false;

/* ── 登录 ── */
function enter(u){
  $('#who').textContent=u; $('#login').style.display='none'; $('#app').style.display='grid';
  log('登录: '+u,'info'); boot();
}
$('#lg').onclick=()=>{
  const u=($('#u').value||'').trim(), p=($('#p').value||'').trim();
  if(!u||!p){ alert('用户名/密码不能空 (演示门禁)'); return; }
  enter(u);
};

/* ── 事件流 ── */
function log(tx,lv){
  const t=new Date().toLocaleTimeString('zh-CN',{hour12:false});
  EV.unshift({t,tx,lv:lv||'info'}); if(EV.length>200)EV.pop();
  const box=$('#evts'); box.innerHTML='';
  EV.slice(0,80).forEach(e=>{
    const d=ce('div','ev'+(e.lv==='warn'?' warn':e.lv==='err'?' err':''));
    d.innerHTML='<div class="tm">'+e.t+'</div><div class="tx">'+e.tx+'</div>';
    box.appendChild(d);
  });
  const n=EV.filter(e=>e.lv==='err').length;
  $('#kAlm').textContent=n;
  $('#dAlm').className='dot '+(n?'alarm':'stop');
  $('#tAlm').textContent=n?('报警 '+n):'无报警';
}
function alarm(tx,code){
  log(tx,'err');
  $('#dlgB').innerHTML=tx+(code?'<br><code>'+code+'</code>':'');
  $('#dlg').classList.add('on');
}
$('#dlgX').onclick=$('#dlgOk').onclick=()=>$('#dlg').classList.remove('on');
/* ── 帮助文档 ── */
const HELP=$('#help'), HCT=$('#helpCt');
function helpOpen(v){
  HELP.classList.toggle('on', v);
  if(v){ HCT.scrollTop=0; log('打开帮助文档'); tocSync(); }
}
function tocSync(){
  const links=[...HELP.querySelectorAll('.toc a')];
  let cur=links[0];
  links.forEach(a=>{
    const sec=HELP.querySelector(a.getAttribute('href'));
    if(sec && sec.getBoundingClientRect().top-HCT.getBoundingClientRect().top<=24) cur=a;
  });
  links.forEach(a=>a.classList.toggle('on', a===cur));
}
$('#btnHelp').onclick=()=>helpOpen(true);
$('#helpPdf').onclick=()=>{ log('导出帮助 PDF'); location.href='/space/tray/hmi/help.pdf?ts='+Date.now(); };
$('#helpX').onclick=()=>helpOpen(false);
$('#helpTop').onclick=()=>{HCT.scrollTop=0; tocSync();};
HCT.addEventListener('scroll',()=>{ clearTimeout(HCT._t); HCT._t=setTimeout(tocSync,80); });
HELP.querySelectorAll('.toc a').forEach(a=>a.onclick=e=>{
  e.preventDefault();
  const sec=HELP.querySelector(a.getAttribute('href'));
  if(sec) HCT.scrollTo({top: sec.offsetTop-6, behavior:'smooth'});
});
HELP.onclick=e=>{ if(e.target===HELP) helpOpen(false); };
document.addEventListener('keydown',e=>{ if(e.key==='Escape' && HELP.classList.contains('on')) helpOpen(false); });
if(new URLSearchParams(location.search).get('help')==='1') helpOpen(true);
(function(){ const d=new Date(), p=n=>String(n).padStart(2,'0');
  const el=document.getElementById('pdfDate');
  if(el) el.textContent=`${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; })();
$('#btnAlm').onclick=()=>{
  const e=EV.find(x=>x.lv==='err');
  $('#dlgB').innerHTML=e?e.tx:'当前无报警。报警会在这里弹出，同一事件也进右侧事件流。';
  $('#dlg').classList.add('on');
};
$('#btnClr').onclick=()=>{EV.length=0;log('事件已清空');};

/* ── 导航 ── */
function goPane(p){
  document.querySelectorAll('nav .it').forEach(x=>x.classList.toggle('on', x.dataset.p===p));
  document.querySelectorAll('main .pane').forEach(x=>x.classList.remove('on'));
  const el=$('#p-'+p); if(el) el.classList.add('on');
  PANE=p;
}
let PANE='ov';
document.querySelectorAll('nav .it').forEach(b=>b.onclick=()=>goPane(b.dataset.p));
function toggleFs(){
  const d=document;
  if(!d.fullscreenElement && !d.webkitFullscreenElement){
    const el=d.documentElement;
    (el.requestFullscreen||el.webkitRequestFullscreen||function(){}).call(el).catch(()=>{});
    log('全屏 (再点一次或按 Esc 退出)');
  } else {
    (d.exitFullscreen||d.webkitExitFullscreen||function(){}).call(d);
    log('退出全屏');
  }
}
$('#btnFs').onclick=toggleFs;
document.addEventListener('keydown',e=>{ if(e.key==='F11'){ e.preventDefault(); toggleFs(); } });
$('#btnOut').onclick=()=>{
  $('#app').style.display='none'; $('#login').style.display='flex'; RUN=false; syncRun();
  try{ sceneWin().__S&&sceneWin().__S.play(false); }catch(e){}
};
$('#btnXls').onclick=()=>{ window.open('/space/tray/scene/export.xlsx?ts='+Date.now(),'_blank'); log('导出 Excel'); };

/* ── 场景桥 ── */
function sceneWin(){ const f=$('#scene'); try{ return f.contentWindow; }catch(e){ return null; } }
function S(){ const w=sceneWin(); return w&&w.__S? w.__S : null; }
function stepInfo(){ const s=S(); if(!s||typeof s.stepInfo!=='function') return null; try{ return s.stepInfo(); }catch(e){ return null; } }

/* ── 三配置 ── */
const CFGS=[
 {id:1,nm:'配置1 标准摆盘',uph:1208,ct:2.980,d:'不翻面 · 红色拉环光模块 · 优化配置 1208 件/h（底线 900）',li:['优化目标 红 1208 件/h · 2.98 s/件','4 盘 120 件 / 357.6 s · 整线 969 件/h','底线 红 ≥900 件/h']},
 {id:2,nm:'配置2 增加翻面',uph:886,ct:4.063,d:'翻面带红色拉环光模块 · 翻转 180° + 翻面后二次对位 · 优化 886 件/h（底线 660）',li:['优化目标 绿 886 件/h · 4.06 s/件','2 盘 60 件 / 243.8 s · 整线 969 件/h','底线 绿 ≥660 件/h']},
 {id:3,nm:'配置3 带散热面',uph:604,ct:5.960,d:'带散热面光模块 · 薄片夹慢速侧夹 + 表面视觉 + 力控贴合 · 优化 604 件/h（底线 450）',li:['优化目标 黄 604 件/h · 5.96 s/件','1 盘 30 件 / 178.8 s · 整线 969 件/h','底线 黄 ≥450 件/h']}
];
{ const _u=$('#uphRed'), _g=$('#uphGreen'), _y=$('#uphYellow');
  if(_u) _u.textContent=1208; if(_g) _g.textContent=886; if(_y) _y.textContent=604; }
let CFIG=CFGS[0];
function renderCfg(){
  const box=$('#cfgs'); box.innerHTML='';
  CFGS.forEach(c=>{
    const d=ce('div','cfg'+(c.id===CFIG.id?' on':''));
    d.innerHTML='<div class="h">'+c.nm+'</div><div class="d">'+c.d+'</div>'+
      '<div class="u">'+c.uph+'<small> 件/h 双臂</small></div><ul>'+c.li.map(x=>'<li>'+x+'</li>').join('')+'</ul>';
    d.onclick=()=>{ CFIG=c; renderCfg(); paintKpi();
      log('配置切换 → '+c.nm+'（'+c.uph+' 件/h · '+c.ct.toFixed(3)+' s/件）'); };
    box.appendChild(d);
  });
  paintKpi();
}
function paintKpi(){
  $('#kUph').innerHTML=CFIG.uph+'<small>件/h</small>';
  $('#kCt').innerHTML=CFIG.ct.toFixed(3)+'<small>s/件</small>';
  { const fc=$('#fCt'); if(fc) fc.textContent=CFIG.ct.toFixed(3)+' s'; }
}

/* ── 控制面板 (P3) ── */
function unit(name, two){
  const w=ce('div','unit');
  const u=ce('div','u'); u.innerHTML='<span>'+name+'</span><i class="lampdot"></i>';
  w.appendChild(u);
  const b=ce('div','btns'+(two?'':' one'));
  return {w,u,b};
}
function renderCtl(){
  // 吸盘 1-4: 吸 / 放
  const sc=$('#suck'); sc.innerHTML='';
  [1,2,3,4].forEach(i=>{
    const x=unit('吸盘 '+i);
    const b1=ce('button'); b1.textContent='吸'; b1.onclick=()=>{x.u.querySelector('.lampdot').classList.add('on');
      log('吸盘'+i+' 吸 (预留: 无真空通道)','warn');};
    const b2=ce('button'); b2.textContent='放'; b2.onclick=()=>{x.u.querySelector('.lampdot').classList.remove('on');
      log('吸盘'+i+' 放 (预留: 无真空通道)','warn');};
    x.b.append(b1,b2); x.w.appendChild(x.b); sc.appendChild(x.w);
  });
  // 夹爪 1-4: 夹 / 松
  const gc=$('#grip'); gc.innerHTML='';
  [1,2,3,4].forEach(i=>{
    const x=unit('夹爪 '+i);
    const b1=ce('button'); b1.textContent='夹'; b1.onclick=()=>{x.u.querySelector('.lampdot').classList.add('on');
      log('夹爪'+i+' 夹 (预留: 本工位无夹爪执行器)','warn');};
    const b2=ce('button'); b2.textContent='松'; b2.onclick=()=>{x.u.querySelector('.lampdot').classList.remove('on');
      log('夹爪'+i+' 松 (预留)','warn');};
    x.b.append(b1,b2); x.w.appendChild(x.b); gc.appendChild(x.w);
  });
  // 变距模组 1-2
  const pc=$('#pitch'); pc.innerHTML='';
  [1,2].forEach(i=>{
    const x=unit('变距模组 '+i);
    const line=ce('div'); line.style.cssText='display:flex;gap:6px;align-items:center';
    const inp=ce('input'); inp.type='number'; inp.value=i===1?315:230; inp.step=1;
    inp.style.cssText='flex:1;margin:0;height:26px';
    const mm=ce('span'); mm.textContent='mm'; mm.style.cssText='color:#6f7f8f;font-size:11px';
    const b=ce('button'); b.textContent='执行'; b.style.cssText='height:26px;padding:0 10px';
    const pos=ce('div','pos'); pos.textContent='实时位置: —';
    b.onclick=()=>{ pos.textContent='实时位置: 指令 '+inp.value+' mm (未下发)';
      log('变距模组'+i+' 目标 '+inp.value+'mm (预留: 无变距轴)','warn'); };
    line.append(inp,mm,b); x.w.append(line,pos); pc.appendChild(x.w);
  });
  // 机械臂 R/L: 6 轴 × 正反
  ['R','L'].forEach(side=>{
    const box=$('#arm'+side); box.innerHTML='';
    const h=ce('div','h'); h.innerHTML='<span>机械臂 '+(side==='R'?'1 (R)':'2 (L)')+'</span><span style="color:#6f7f8f;font-size:10.5px">TCP <b class="tcp">—</b></span>';
    box.appendChild(h);
    const wrap=ce('div','js'); box.appendChild(wrap);
    for(let j=0;j<6;j++){
      const row=ce('div','j');
      const nm=ce('span'); nm.textContent='J'+(j+1);
      const minus=ce('button'); minus.textContent='−';
      const plus=ce('button'); plus.textContent='+';
      const out=ce('output'); out.textContent='—';
      minus.onclick=()=>jog(side,j,-1);
      plus.onclick=()=>jog(side,j,+1);
      row.append(nm,minus,plus,out); wrap.appendChild(row);
      row.dataset.j=j;
    }
    const rf=ce('button'); rf.textContent='复位此臂'; rf.style.cssText='width:100%;height:24px;margin-top:6px;font-size:11px';
    rf.onclick=()=>{ const s=S(); if(!s){log('场景未就绪','warn');return;} s.resetArm(side); log('机械臂 '+side+' 复位'); refreshArms(); try{ updateWristFeeds(true); }catch(e){} };
    box.appendChild(rf);
  });
}
function jog(side,j,dir){
  const s=S();
  if(!s||typeof s.setArmQ!=='function'){ log('场景未就绪, 无法点动','warn'); return; }
  const d=dir*3*Math.PI/180;
  s.setArmQ(side,j,d);
  refreshArms(); try{ updateWristFeeds(true); }catch(e){}
  const q=s.armQ(side);
  if(q && Math.abs(q[j])>2.75) alarm('轴 J'+(j+1)+' ('+side+') 接近软限位: '+q[j].toFixed(2)+' rad','MOTION_LIMIT_WARN');
}
function refreshArms(){
  const s=S(); if(!s||typeof s.armQ!=='function') return;
  ['R','L'].forEach(side=>{
    const box=$('#arm'+side); if(!box) return;
    const q=s.armQ(side)||[];
    box.querySelectorAll('.j').forEach(row=>{
      const j=+row.dataset.j, out=row.querySelector('output');
      out.textContent=q[j]!=null?(q[j]*180/Math.PI).toFixed(1)+'°':'—';
    });
    const tcp=box.querySelector('.tcp');
    if(tcp){ let p=null; try{ p=s.armTcp? s.armTcp(side):null; }catch(e){}
      tcp.textContent=p?p.map(v=>Math.round(v)).join(','):'—'; }
  });
}
const lastTcp={};

/* ── 作业流程 (P4): 与 scene_marvin_900 甘特图拆解步骤同源 ── */
const GANTT_TRACKS=[
 {key:'red', cfg:'红 · 配置1 · 不翻面', tag:'6步', color:'#ef4444',
  steps:[['接近','approach'],['吸取','pick'],['抬起','lift'],['移载','over'],['放置','place'],['退出','retreat']]},
 {key:'green', cfg:'绿 · 配置2 · 翻面', tag:'7步', color:'#22c55e',
  steps:[['吸取','pick'],['送夹','toClamp'],['退避','retract'],['翻面','flip'],['再吸','pickFlipped'],['放置','place'],['停放','park']]},
 {key:'yellow', cfg:'黄 · 配置3 · 散热片', tag:'6步', color:'#eab308',
  steps:[['接近','approach'],['吸取','pick'],['抬起','lift'],['移载','over'],['放置','place'],['退出','retreat']]}
];
const _TAG2STEP={approachRed:'approach',pickRed:'pick',liftRed:'lift',overRed:'over',placeRed:'place',retreatRed:'retreat',
 pick:'pick',approach:'approach',lift:'lift',over:'over',place:'place',retreat:'retreat',
 pick4:'pick',lift4:'lift',over4:'over',place4:'place',retreat4:'retreat',
 toClamp:'toClamp',retract:'retract',flip:'flip',pickFlipped:'pickFlipped',park:'park'};
function _canonStep(t){ return _TAG2STEP[String(t||'').replace(/^[RL]\s+/,'')]||null; }
const PROC_UP=GANTT_TRACKS.map(t=>({nm:t.cfg,d:t.steps.map(s=>s[0]).join(' → ')}));
const PROC_DN=PROC_UP;
const PROC=PROC_UP;
function renderFlow(){
  const box=$('#flow'); if(!box) return; box.innerHTML='';
  GANTT_TRACKS.forEach(tr=>{
    const row=ce('div','gtrack'); row.id='gtrk-'+tr.key;
    const hd=ce('div','gh');
    hd.innerHTML='<i style="width:8px;height:8px;border-radius:50%;background:'+tr.color+';display:inline-block"></i>'
      +'<b>'+tr.cfg+'</b><span class="gtag">'+tr.tag+'</span>'
      +'<span style="margin-left:auto;font-size:10.5px">'+tr.steps.map(s=>s[0]).join(' → ')+'</span>';
    const st=ce('div','gsteps');
    tr.steps.forEach((s,i)=>{
      const c=ce('div','gstep'); c.id='gst-'+tr.key+'-'+i;
      c.innerHTML='<span class="sn">'+(i+1)+'</span><span class="nm">'+s[0]+'</span><span class="tg">'+s[1]+'</span>';
      st.appendChild(c);
    });
    row.append(hd,st); box.appendChild(row);
  });
}
function procOf(info){
  if(!info) return 0;
  if(info.alt==='green') return 1;
  if(info.alt==='yellow') return 2;
  return 0;
}
function updateGanttHighlight(info){
  const w=sceneWin(); const st=(w&&w.__TEACHER_STATUS)||{}; const tk=(w&&w.__TAKT_STATE)||{};
  let key=st.alt||(info&&info.alt)||'red';
  let tags=[];
  try{
    if(st.on || tk.busy){
      const act=(tk.busy?tk.cur:tk.last), op=(act&&act.openStep)||{};
      ['R','L'].forEach(s=>{ if(op[s]&&op[s].step) tags.push(op[s].step); });
      if(!tags.length && act && act.steps && act.steps.length) tags=act.steps.slice(-4).map(x=>x.step);
    }
  }catch(e){}
  let can=tags.map(_canonStep).filter(Boolean);
  if(can.some(x=>['toClamp','retract','flip','pickFlipped','park'].includes(x))) key='green';
  if(!['red','green','yellow'].includes(key)) key='red';
  const tr=GANTT_TRACKS.find(t=>t.key===key)||GANTT_TRACKS[0];
  GANTT_TRACKS.forEach(t=>{
    const row=$('#gtrk-'+t.key); if(row) row.classList.toggle('on', t.key===key);
    t.steps.forEach((s,i)=>{ const c=$('#gst-'+t.key+'-'+i); if(c) c.classList.toggle('on', t.key===key && can.includes(s[1])); });
  });
  const names=[...new Set(can.map(x=>{ const hit=tr.steps.find(s=>s[1]===x); return hit?hit[0]:x; }))];
  const phase=st.proc;
  if($('#gStepNow')) $('#gStepNow').textContent=names.length?names.join(' / '):((st.on||tk.busy)?'准备':(phase===4?'完成':'待机'));
  if($('#gCfgNow')) $('#gCfgNow').textContent=tr.cfg;
  if($('#gActNow')) $('#gActNow').textContent=st.action||(info&&info.what)||'—';
}
/* ── 多画面: 点哪个窗口, 哪个放大居中 (grid 换位, iframe 不重载) ── */
(function(){
  const VS=[...document.querySelectorAll('#views .vw')];
  const NS=Math.max(1, VS.length-1);            // 小窗数量 (8)
  const vhost=document.getElementById('views');
  const HUPH=document.getElementById('hmiUph')?1:0;
  const NR=NS+HUPH;
  if(vhost){ vhost.style.gridTemplateColumns='minmax(0,1fr) 200px'; vhost.style.gridTemplateRows=(HUPH?'auto ':'')+'repeat('+NS+',minmax(0,1fr))'; }
  function focusView(el){
    let k=0;
    VS.forEach(v=>{
      const big=(v===el);
      v.classList.toggle('big',big); v.classList.toggle('small',!big);
      if(big) v.style.gridArea='1 / 1 / '+(NR+1)+' / 2';
      else { const row=k+1+HUPH; k++; v.style.gridArea=row+' / 2 / '+(row+1)+' / 3'; }
    });
  }
  focusView(VS[0]);
  VS.forEach(v=>{
    const h=v.querySelector('.vh'), c=v.querySelector('.catcher');
    const hit=()=>focusView(v);
    if(h) h.onclick=hit;
    if(c) c.onclick=hit;
    const f=v.querySelector('iframe[data-src]');
    if(f){
      const dv=v.dataset.v;
      const d=(dv==='scene')?120:(dv==='topcam'?900:((dv==='top'||dv==='rearcam')?1700:(dv==='wristL'?2600:3600)));
      const go=()=>{
        if(f.src) return;
        f.src=f.dataset.src;
        // iframe 内 canvas 尺寸按挂载瞬间算, 小窗会被算成一条扁带 (aspect 5) → 加载后补两次 resize
        f.addEventListener('load',()=>{
          try{ const w=f.contentWindow;
            w.dispatchEvent(new Event('resize'));
            setTimeout(()=>w.dispatchEvent(new Event('resize')),300);
            setTimeout(()=>w.dispatchEvent(new Event('resize')),900);
          }catch(e){}
        });
      };
      // 等宿主页 load 事件之后再挂 iframe, 否则 3 个重场景会把 load 事件拖住
      if(document.readyState==='complete') setTimeout(go,d);
      else window.addEventListener('load',()=>setTimeout(go,d),{once:true});
    }
  });
})();

/* ── 实时生产指标 (跟着 scene 的播放推进) ── */
const LIVE={t:0, p:0, last:0, step:0, run:false};
function livePieces(info){
  if(!PLAN||!info||!PLAN.sides||!PLAN.sides[0]) return LIVE.p;
  const sd=PLAN.sides[0]; if(!sd.steps) return LIVE.p;
  const k=Math.min(sd.steps.length, Math.max(0, info.step-1));
  let n=0; for(let i=0;i<k;i++) if(sd.steps[i].kind==='mod') n++;
  return n;                                    // 教师模式不走本兜底；一槽/件按单侧计数
}
function paintLive(info){
  const now=Date.now();
  if(!LIVE.last) LIVE.last=now;
  const dt=Math.min(1.5,(now-LIVE.last)/1000); LIVE.last=now;
  if(info && info.modDone!=null){
    /* 教师循环实时口径: 已摆件数取场景真实 occupancy; 节拍/UPH 取场景 TAKT 快照 */
    const p=info.modDone|0, t=(info.activeMs||0)/1000;
    LIVE.p=p; LIVE.t=t; LIVE.step=info.step||0; LIVE.run=!!info.on;
    let ct=Number(info.ctSec)||0;
    if(!ct && p>0 && t>2) ct=t/p;
    const uph=ct?3600/ct:null;
    $('#kProd').textContent=p;
    { const fm=$('#fMod'); if(fm) fm.textContent=p; }
    $('#kUphL').textContent = uph? Math.round(uph) : CFIG.uph;
    $('#kCtL').textContent  = ct? ct.toFixed(2) : CFIG.ct.toFixed(3);
    const tag=$('#kPTag'), ut=$('#kUTag'), ctag=$('#kCTag');
    tag.textContent = LIVE.run? '运行中' : (p>0? '已停止' : '待机');
    tag.className='pm'+(LIVE.run?' run':'');
    const targetU=CFIG.uph, targetCt=CFIG.ct;
    if(uph){ ut.textContent='基准 '+targetU+' · 达成 '+Math.round(uph/targetU*100)+'%'; ut.className='pm'+(uph>=targetU*0.95?' ok':' warn'); }
    else { ut.textContent='基准 '+targetU+' 件/h'; ut.className='pm'; }
    if(ct){ ctag.textContent='基准 '+targetCt.toFixed(3)+' s · '+(ct<=targetCt*1.05?'达到':'慢于'); ctag.className='pm'+(ct<=targetCt*1.05?' ok':' warn'); }
    else { ctag.textContent='基准 '+targetCt.toFixed(3)+' s'; ctag.className='pm'; }
    $('#kUphSub').textContent = p? ('有效 '+t.toFixed(1)+' s ÷ '+p+' 件') : '实测 = 3600 ÷ 实测节拍';
    $('#kCtSub').textContent  = p? ('已上料 '+p+' 件 / 7 盘 210 件') : '等待上料…';
    return;
  }
  // 机器时间 = 已完成步的标称耗时之和 (plan 里每步带 t_s, 双臂并行只取一侧)
  const steps = (PLAN && PLAN.sides && PLAN.sides[0] && PLAN.sides[0].steps) || null;
  if(info && steps){
    const k=Math.min(steps.length, Math.max(0, info.step-1));
    let tt=0; for(let i=0;i<k;i++) tt += (steps[i].t_s||0);
    LIVE.t=tt;
  } else if(info && info.on){ LIVE.t += dt*(info.speed||1); }
  if(info) LIVE.step=info.step||0;
  LIVE.p = livePieces(info);
  LIVE.run = !!(info && info.on);
  const p=LIVE.p, t=LIVE.t;
  const ct = (p>0 && t>2)? t/p : null;
  const uph= ct? 3600/ct : null;
  $('#kProd').textContent=p;
  { const fm=$('#fMod'); if(fm) fm.textContent=p; }   // 实时条与本卡同口径
  $('#kUphL').textContent = uph? Math.round(uph) : '—';
  $('#kCtL').textContent  = ct? ct.toFixed(2) : '—';
  const tag=$('#kPTag'), ut=$('#kUTag'), ctag=$('#kCTag');
  tag.textContent = LIVE.run? '运行中' : (p>0? '已停止' : '待机');
  tag.className='pm'+(LIVE.run?' run':'');
  if(uph){ ut.textContent='目标 969 · 达成 '+Math.round(uph/969*100)+'%'; ut.className='pm'+(uph>=969?' ok':' warn'); }
  else { ut.textContent='目标 969'; ut.className='pm'; }
  if(ct){ ctag.textContent='目标 4.00 s · '+(ct<=4?'快于目标':'慢于目标'); ctag.className='pm'+(ct<=4?' ok':' warn'); }
  else { ctag.textContent='目标 4.00 s'; ctag.className='pm'; }
  $('#kUphSub').textContent = ct? ('机器时间 '+t.toFixed(0)+' s ÷ '+p+' 件') : '实测 = 3600 ÷ 实测节拍';
  $('#kCtSub').textContent  = ct? ('上料峰值可达 '+t.toFixed(0)+' s / '+p+' 件') : '实测 = 机器时间 ÷ 完成件数';
}

/* ── 引力坑 (当前步落点): 动作源头=① /space/tray/scene 的面板步号, 按步把吸引子推送给 3 个视口 (① 3D / ② 顶视相机 / ③ 俯视) ── */
function attractorOfStep(step){
  try{
    const sd=PLAN&&PLAN.sides&&PLAN.sides[0]; const sts=sd&&sd.steps; if(!sts||!sts.length) return null;
    const k=Math.max(0, Math.min(sts.length-1, (step|0)-1));
    const st=sts[k], wp=st&&st.wps; if(!wp||!wp.length) return null;
    const w=(st.kind==='mod'&&wp.length>4)?wp[4]:wp[wp.length-1];
    return (w&&w.xyz)?w.xyz:null;
  }catch(e){ return null; }
}
function pushAttractor(step){   /* 仅首次把当前步吸引子推给刚就绪的 iframe; 之后跨窗同步由场景页 BroadcastChannel 负责 */
  const xyz=attractorOfStep(step); if(!xyz) return;
  document.querySelectorAll('#views iframe').forEach(f=>{
    if(ATTR_INIT.has(f)) return;
    try{ const w=f.contentWindow;
         if(w&&w.__S&&typeof w.__S.setAttractor==='function'){
           w.__S.setAttractor(xyz[0],xyz[1],xyz[2]); ATTR_INIT.add(f); }
    }catch(e){}
  });
}
const ATTR_INIT = new WeakSet();
/* ③ 俯视标题栏: 显示服务端中继的当前步引力坑 (动作源头可能是别的标签页/浏览器) */
let _AS_T=0;
/* ④⑤ 手腕相机画面: 直接从 ① 窗 (动作源头) 的当前三维状态离屏渲染, 保证与播放/点步完全一致 */
let _WF_T=0, _WF_SIG='', _WFCACHE={};
let _LF_BUSY=false, _LF_HAS=false, _LF_T=0;
async function updateLiveFrames(){
  if(_LF_BUSY) return; if(document.hidden) return; _LF_BUSY=true;
  try{
    const r=await fetch('/space/tray/scene/live_frames.json?t='+Date.now(),{cache:'no-store'});
    if(!r.ok) return;
    const d=await r.json();
    if(!d || !d.ok || !d.main || d.age_s==null || d.age_s>2.5) return;
    const cur=($('#sceneUrl')||{}).value||DEFAULT_SCENE_URL;
    let selPath=''; try{ selPath=new URL(cur, location.origin).pathname; }catch(e){}
    if(selPath && d.path && String(d.path)!==selPath){
      if(_LF_HAS){ _LF_HAS=false; const lm0=document.getElementById('liveMain'); if(lm0) lm0.style.display='none'; _WF_SIG=''; }
      return;
    }
    _LF_HAS=true; _LF_T=Date.now();
    const main=document.getElementById('liveMain');
    if(main){ if(main.src!==d.main) main.src=d.main; main.style.display='block'; }
    const cams=d.cams||{};
    document.querySelectorAll('#views img.camImg').forEach(im=>{
      const key=im.dataset.cam; const u=cams[key];
      if(u && im.src!==u) im.src=u;
    });
  }catch(e){}
  finally{ _LF_BUSY=false; }
}
setInterval(updateLiveFrames, 320); setTimeout(updateLiveFrames, 600);
function _bigViewName(){ const b=document.querySelector('#views .vw.big'); return b&&b.dataset?b.dataset.v:''; }
function updateWristFeeds(force){
  if(_LF_HAS) return;                              // 已接执行页实时帧, 不再用本地 iframe 画面覆盖
  if(document.hidden) return;                     // 总览页在后台不渲染, 少占主线程
  const now=Date.now(); if(!force && now-_WF_T<180) return; _WF_T=now;
  const w=sceneWin(); if(!w||!w.__S||typeof w.__S.viewFrame!=='function') return;
  let sig=''; try{ sig=(typeof w.__S.viewSig==='function')?w.__S.viewSig():''; }catch(e){}
  const bigv=_bigViewName();
  const full=sig+'#'+bigv;
  if(!force && full===_WF_SIG) return;           // 画面状态没变就不重画 5 路
  _WF_SIG=full;
  document.querySelectorAll('#views img.wristImg, #views img.camImg').forEach(im=>{
    try{
      const key=im.dataset.side?('wrist'+im.dataset.side):im.dataset.cam;
      const vw=im.closest('.vw'); const big=vw&&vw.classList.contains('big');
      if(key==='rearcam' && !big && _WFCACHE.rearcam){ if(im.src!==_WFCACHE.rearcam) im.src=_WFCACHE.rearcam; return; }
      const u=w.__S.viewFrame(key, big?640:240, big?360:135);
      if(u){ im.src=u; if(key==='rearcam') _WFCACHE.rearcam=u; }
    }catch(e){}
  });
}
setInterval(updateWristFeeds, 180);
function pullStepState(){
  const now=Date.now(); if(now-_AS_T<450) return; _AS_T=now;
  fetch('/space/tray/scene/step_state.json',{cache:'no-store'}).then(r=>r.json()).then(d=>{
    const an=$('#attrNow'); if(!an) return;
    if(d && d.xyz && d.xyz.length===3 && d.age_s!=null && d.age_s<20){
      an.textContent='引力坑 步'+d.step+' ('+d.xyz.map(v=>Math.round(v)).join(',')+')';
      an.title='引力坑 步'+d.step+' @ ('+d.xyz.map(v=>Math.round(v)).join(', ')+')';
    }
  }).catch(()=>{});
}
/* ── 轮询 ── */
let tLast=Date.now(), NOTREADY=0;
function poll(){
  const info=stepInfo();
  const s=S();
  if(info&&s){
    pushAttractor(info.step);
    NOTREADY=0;
    updateGanttHighlight(info);
    const pr=procOf(info);
    $('#prog').style.width=Math.min(100,(info.step/info.nstep)*100).toFixed(1)+'%';
    $('#oStep').textContent=info.step; $('#oN').textContent=info.nstep;
    $('#oWhat').textContent=info.what||'—';
    $('#oPhase').textContent='上料';
    $('#oSpd').textContent='×'+info.speed;
    pullStepState(); updateWristFeeds();
    $('#fStep').textContent=info.step+' / '+info.nstep;
    $('#fWhat').textContent=info.what||'—';
    $('#fPhase').textContent='上料';
    { const PP=GANTT_TRACKS; $('#kProc').textContent=(PP[pr]?PP[pr].cfg:PP[0].cfg); }
    // 件数: 教师模式用真实已摆件数; 旧规划播放按步推算
    const modDone=(info.modDone!=null)?info.modDone:Math.max(0,info.step-2);
    const loadN=Math.min(210,modDone);
    $('#oMod').textContent=modDone;
    $('#kLoad').innerHTML=loadN+'<small>件</small>';
    $('#fMod').textContent=modDone;
    paintLive(info);
    RUN=!!info.on;
    let age=null; try{ age=(typeof s.frameAge==='function')? s.frameAge():null; }catch(e){}
    $('#oAge').textContent=age!=null? age.toFixed(2) : '—';
    refreshArms();
  } else {
    $('#oWhat').textContent='场景未就绪 (等 plan/ik)';
    let age=null; try{ age=(typeof s.frameAge==='function')? s.frameAge():null; }catch(e){}
    $('#oAge').textContent=age!=null? age.toFixed(2) : '—';
    NOTREADY++;
    if(NOTREADY===30){ log('场景 9s 未就绪, 自动重载一次 (ik/plan 拉取失败)','warn'); $('#btnRe').click(); }
  }
  syncRun();
  $('#clk').textContent=new Date().toLocaleTimeString('zh-CN',{hour12:false});
}
function syncRun(){
  $('#dRun').className='dot '+(RUN?'run':'stop');
  $('#tRun').textContent=RUN?'运行':'停止';
  $('#btnRun').disabled=RUN;  $('#btnStop').disabled=!RUN;
}

/* ── 播放控制 ── */
$('#btnRun').onclick=()=>{ const s=S(); if(!s){log('场景未就绪','warn');return;} s.play(true,SPEED); RUN=true; syncRun(); log('开始播放全流程 ×'+SPEED); };
$('#btnStop').onclick=()=>{ const s=S(); if(!s) return; s.play(false); RUN=false; syncRun(); log('停止'); };
$('#btnHome').onclick=()=>{ const s=S(); if(!s) return; s.resetArm('R'); s.resetArm('L'); refreshArms(); log('双臂复位 (FK 回 q0)'); };
$('#btnRe').onclick=()=>{ const f=$('#scene'); if(!f) return; f.contentWindow.location.reload(); log('场景重载 (plan/ik 重新拉取)'); };

let SPEED=6;
function renderSpd(){
  const box=$('#spds'); box.innerHTML='';
  [1,2,4,6,8,16,32,64].forEach(v=>{
    const b=ce('button'); b.textContent='×'+v; if(v===SPEED)b.classList.add('on');
    b.onclick=()=>{ SPEED=v; renderSpd(); const s=S(); if(s) s.play(undefined,v); log('倍速 ×'+v); };
    box.appendChild(b);
  });
}

/* ── 启动 ── */
async function boot(){
  renderCfg(); renderCtl(); renderFlow(); renderSpd(); log('HMI 已就绪');
  try{
    const r=await fetch('/space/tray/scene/plan.json',{cache:'no-store'});
    PLAN=await r.json(); NSTEP=210;
    $('#bN').textContent='7 盘 / 210 件';
    if($('#bL')) $('#bL').textContent='7 盘 · 210 件';
    log('批次加载: 7 盘 / 210 件（红 4 · 绿 2 · 黄 1）');
  }catch(e){ log('计划接口未取到，按当前 7 盘 / 210 件口径显示','warn'); }
  setInterval(poll,300);
  poll();
  setInterval(syncHomePose, 2000); syncHomePose();
}

/* ── 姿态同步: 默认姿态以 /space/tray/scene 保存的 space_tray_scene_home.json 为准 (scene 点 💾 保存默认 后 HMI 跟着切) ── */
let HOME_AT=undefined, HOME_BUSY=false;
async function syncHomePose(){
  if(HOME_BUSY) return;
  const f=$('#scene'), w=sceneWin(), s=S();
  if(!s||!f||!f.src) return;
  HOME_BUSY=true;
  try{
    const r=await fetch('/space/tray/scene/home',{cache:'no-store'});
    const j=await r.json();
    if(j&&j.saved&&j.R&&j.L){
      const q0=s.data&&s.data.arms&&s.data.arms.arms&&s.data.arms.arms.R&&s.data.arms.arms.R.q_deg;
      const same=q0&&q0.length===6&&q0.every((v,i)=>Math.abs(v-j.R[i])<0.02);
      const applyPose=()=>{
        let ok=false;
        try{ if(typeof s.applyHomePose==='function'){ ok=s.applyHomePose(j.R,j.L)>0; } }catch(e){}
        if(!ok){ try{ f.contentWindow.location.reload(); }catch(e){} }
        try{ refreshArms(); }catch(e){}
        try{ updateWristFeeds(true); }catch(e){}      /* ②③④⑤ 视图立刻按新姿态重画 */
      };
      if(HOME_AT===undefined){
        if(same){ HOME_AT=j.saved_at; }
        else { applyPose(); HOME_AT=j.saved_at; log('姿态同步: 场景默认姿态 → 已保存姿态 ('+j.saved_at+')'); }
      } else if(HOME_AT!==j.saved_at){
        let on=false; try{ const si=s.stepInfo?s.stepInfo():null; on=!!(si&&si.on); }catch(e){}
        if(!on){
          applyPose();
          HOME_AT=j.saved_at; log('姿态同步: 默认姿态已更新 ('+j.saved_at+')');
        }
      }
    }
  }catch(e){}
  HOME_BUSY=false;
}

/* ── 场景链接: 底边栏可编辑，默认接入 scene_marvin_900; 可直接指定任意链接 ── */
const DEFAULT_SCENE_URL='/space/tray/scene_marvin_900_state?hmi=1';
function normSceneUrl(u){
  u=String(u||'').trim(); if(!u) return DEFAULT_SCENE_URL;
  try{
    const abs=new URL(u, location.origin);
    if(/^\/space\/tray\/scene/.test(abs.pathname) && !abs.searchParams.has('hmi')) abs.searchParams.set('hmi','1');
    return abs.href;
  }catch(e){ return u; }
}
function applySceneLink(u, persist){
  const val=normSceneUrl(u);
  const f=$('#scene'), inp=$('#sceneUrl');
  if(inp){
    if(inp.tagName==='SELECT'){
      const opt=[...inp.options].find(o=>normSceneUrl(o.value)===val);
      if(opt) inp.value=opt.value;
      else { inp.value=inp.options[0].value; }
    } else inp.value=val;
  }
  if(persist!==false){ try{ localStorage.setItem('zmax_hmi_scene_url_v2', val); }catch(e){} }
  try{ _LF_HAS=false; const lm=document.getElementById('liveMain'); if(lm) lm.style.display='none'; _WF_SIG=''; }catch(e){}
  let pathOnly=val;
  try{ const x=new URL(val, location.origin); pathOnly=x.pathname.replace(/^\//,'') + (x.origin===location.origin?'':(' · '+x.origin)); }catch(e){}
  const cid=document.querySelector('.vw[data-v="scene"] .cid'); if(cid) cid.textContent=pathOnly;
  const ft=$('#ftScene'); if(ft) ft.textContent=pathOnly;
  if(f){
    f.dataset.src=val;
    if(!f.src || f.src!==val){
      try{ f.src=val; }catch(e){}
    }
  }
  try{ log('场景链接 → '+val); }catch(e){}
  return val;
}
(function initSceneLink(){
  const f=$('#scene'); if(!f) return;
  if(!f.__hmiLinkWired){
    f.__hmiLinkWired=true;
    f.addEventListener('load',()=>{
      try{ const w=f.contentWindow; if(!w) return;
        w.dispatchEvent(new Event('resize'));
        setTimeout(()=>w.dispatchEvent(new Event('resize')),300);
        setTimeout(()=>w.dispatchEvent(new Event('resize')),900);
      }catch(e){}
    });
  }
  let saved=''; try{ saved=localStorage.getItem('zmax_hmi_scene_url_v2')||''; }catch(e){}
  const inp=$('#sceneUrl'), btn=$('#sceneUrlApply');
  if(inp){
    if(inp.tagName==='SELECT') inp.addEventListener('change',()=>applySceneLink(inp.value));
    else inp.addEventListener('keydown',e=>{ if(e.key==='Enter'){ e.preventDefault(); applySceneLink(inp.value); } });
  }
  if(btn) btn.onclick=()=>applySceneLink(inp?inp.value:'');
  applySceneLink(saved||f.dataset.src||DEFAULT_SCENE_URL, false);
})();

/* ── URL 参数: ?figure=1 免登录出图 / ?pane=ctl|flw|cfg|ov / ?demo=<步> / ?print=1 只打文档 ── */
const QS=location.search;
(function(){
  const P=new URLSearchParams(QS);
  const isPrint=P.get('print')==='1';
  const isFig  =P.get('figure')==='1';
  if(isPrint){
    document.body.classList.add('print');
    document.documentElement.classList.add('printing');
    document.getElementById('login').style.display='none';
    document.getElementById('app').style.display='none';
    helpOpen(true);
    return;
  }
  if(isFig){
    document.body.classList.add('figure');
    enter('operator');
    const pn=P.get('pane'); if(pn) setTimeout(()=>goPane(pn),60);
    setTimeout(()=>{ const s=S(); try{ s&&s.play&&s.play(false,1); }catch(e){} },4000);
    const dm=P.get('demo');
    if(dm) setTimeout(()=>{ const s=S(); if(s&&s.seekStep) s.seekStep(parseInt(dm,10));
                            if(pn==='ov'||!pn) { const b=document.querySelector('#btnRun'); } },4500);
  }
})();
</script>
</body>
</html>
"""


def page_html() -> str:
    return HTML

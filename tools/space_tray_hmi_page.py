# -*- coding: utf-8 -*-
"""Z100FD 摆盘工位 HMI (按 Z100FD操作交互界面.vsdx 规格做成可点界面)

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
<title>Z100FD 摆盘工位 HMI</title>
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

.body{display:grid;grid-template-columns:168px 1fr 372px;min-height:0}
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
#views{flex:1;min-height:0;display:grid;gap:8px;grid-template-columns:repeat(7,1fr);grid-template-rows:1fr 148px}
.vw.big{grid-column:1/8;grid-row:1}
.vw.small{grid-row:2}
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

/* KPI */
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:8px;margin-bottom:10px}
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

/* 流程 (P4) */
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
aside{background:var(--panel2);border-left:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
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
    <div class="sub">Z100FD 摆盘工位 HMI · 工位场景 space/tray/scene</div>
    <label>用户名</label><input id="u" value="operator" autocomplete="off">
    <label>密码</label><input id="p" type="password" value="operator" autocomplete="off">
    <button class="go" id="lg">登 录</button>
    <div class="note">演示门禁：任意非空用户名/密码即可进入，本页不做鉴权。接真机时换成账号服务 (LDAP/OPC UA 用户) 再开。</div>
  </div>
</div>

<!-- ═══ P2 主界面 ═══ -->
<div id="app">
  <header>
    <div class="logo">Z-MAX <b>摆盘工位 HMI</b> · Z100FD</div>
    <div class="lamp"><i class="dot stop" id="dRun"></i><span id="tRun">停止</span></div>
    <div class="lamp"><i class="dot stop" id="dAlm"></i><span id="tAlm">无报警</span></div>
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
          <div class="vw big" data-v="scene">
            <div class="vh"><b>① 场景 3D</b><span class="cid">space/tray/scene</span><span class="zoom">⛶ 点击放大</span></div>
            <div class="vb">
              <iframe id="scene" data-src="/space/tray/scene?hmi=1"></iframe>
              <div id="overlay">
                步 <b id="oStep">—</b> / <b id="oN">—</b>　<span id="oWhat">—</span><br>
                件 <b id="oMod">—</b>　<b id="oPhase">—</b><br>
                <span id="ageRow">帧龄 <b id="oAge">—</b> s　</span>倍速 <b id="oSpd">—</b>
              </div>
            </div>
          </div>
          <div class="vw small" data-v="topcam">
            <div class="vh"><b>② 顶视</b><span class="cid">48° 顶视相机 · 红圈=引力坑</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="camImg" data-cam="topcam" alt="顶视相机"><div class="catcher"></div></div>
          </div>
          <div class="vw small" data-v="top">
            <div class="vh"><b>③ 俯视</b><span class="cid">88° 俯视 · 红圈=引力坑</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="camImg" data-cam="top" alt="俯视"><span id="attrNow" class="attrTag">引力坑 —</span><div class="catcher"></div></div>
          </div>
          <div class="vw small" data-v="wristL">
            <div class="vh" title="左手腕相机 (仿真 eye-in-hand 视角, 跟随左臂腕部)"><b>④ 左腕</b><span class="cid">腕部相机</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="wristImg" data-side="L" alt="左手腕相机"><div class="catcher"></div></div>
          </div>
          <div class="vw small" data-v="wristR">
            <div class="vh" title="右手腕相机 (仿真 eye-in-hand 视角, 跟随右臂腕部)"><b>⑤ 右腕</b><span class="cid">腕部相机</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="wristImg" data-side="R" alt="右手腕相机"><div class="catcher"></div></div>
          </div>
          <div class="vw small" data-v="rearcam">
            <div class="vh" title="后视摄像头 (黑色机器人后方, 看灰色桌子)"><b>⑥ 后视</b><span class="cid">后视 · 灰桌</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="camImg" data-cam="rearcam" alt="后视摄像头"><div class="catcher"></div></div>
          </div>
          <div class="vw small" data-v="ringF">
            <div class="vh" title="顶视相机上方 φ200 安装环 · 前视相机 (朝 +X, 俯 35°)"><b>⑦ 环前</b><span class="cid">安装环前视 · 俯 35°</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="camImg" data-cam="ringF" alt="环前视相机"><div class="catcher"></div></div>
          </div>
          <div class="vw small" data-v="ringB">
            <div class="vh" title="顶视相机上方 φ200 安装环 · 后视相机 (朝 −X, 俯 35°)"><b>⑧ 环后</b><span class="cid">安装环后视 · 俯 35°</span><span class="zoom">⛶</span></div>
            <div class="vb"><img class="camImg" data-cam="ringB" alt="环后视相机"><div class="catcher"></div></div>
          </div>
        </div>
      </section>

      <!-- 控制面板 P3 -->
      <section class="pane" id="p-ctl">
        <div class="kpis">
          <div class="kpi"><div class="k">已上料</div><div class="v" id="kLoad">—<small>件</small></div></div>
          <div class="kpi"><div class="k">已下料</div><div class="v" id="kUn">—<small>件</small></div></div>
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
        <h3 class="sec">作业流程 — 上料 / 下料 各五步 <span class="tag on">当前工序实时高亮</span></h3>

        <div class="flwrap">
          <div class="flhd"><span class="fltag up">上料</span><span class="flsub">方盘 → Tray 盘（正向摆盘）</span></div>
          <div class="flow" id="flow"></div>
        </div>

        <div class="flwrap">
          <div class="flhd"><span class="fltag dn">下料</span><span class="flsub">Tray 盘 → 方盘（反向倒盘）</span></div>
          <div class="flow" id="flow2"></div>
        </div>

        <h3 class="sec" style="margin-top:14px">生产指标</h3>
        <div class="kpi">
          <div class="k a"><div class="lb">产量 <span class="pm" id="kPTag">待机</span></div>
            <div class="vl"><span id="kProd">0</span><span class="un">个</span></div>
            <div class="sub">目标 3600 个/班 · 本批计划 360 件</div></div>
          <div class="k b"><div class="lb">UPH <span style="font-size:10.5px;opacity:.75">Unit per hour</span> <span class="pm" id="kUTag">目标 900</span></div>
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
        <h3 class="sec">配置选择 — 三套工艺配置 (UPH 口径见导出的 Excel)</h3>
        <div class="cfgs" id="cfgs"></div>
        <div class="card" style="margin-top:10px">
          <div class="t"><div class="n">机种 · 来料形态与动作策略 (11 种)</div>
            <span style="font-size:10.5px;color:#6f7f8f;border:1px solid #1e2a36;border-radius:999px;padding:1px 8px">工艺主数据</span></div>
          <div class="mtable">
            <table class="mt">
              <thead><tr>
                <th style="width:40px">序号</th><th style="min-width:200px">机种</th><th style="width:78px">物理形态</th>
                <th>正向来料状态</th><th>正向动作策略</th><th>反向动作策略</th><th style="width:76px">目标状态</th>
              </tr></thead>
              <tbody>
            <tr><td class="no">1</td><td class="md">800G DR8 IHS(699)<i>GEN2 AWS</i></td><td><span class="tag hs">散热片</span></td><td>标签朝上, 拉环朝上</td><td class="noflip">定制抓取, 不翻转</td><td class="noflip">定制抓取, 不翻转</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">2</td><td class="md">800G DR8 IHS(688)<i>GEN2 OSFP112 DR8</i></td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">3</td><td class="md">800G DR8 RHS(699)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">4</td><td class="md">800G 2xFR4(699)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">5</td><td class="md">800G 2xFR4(678)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">6</td><td class="md">800G 2xFR4(688)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">7</td><td class="md">800G 2xFR4(666)<i>GEN2</i></td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">8</td><td class="md">800G GFR4(666)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">9</td><td class="md">1.6T DR8(678)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝上</td><td class="noflip">平顶吸取, 不翻转</td><td class="noflip">平顶吸取, 不翻转</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">10</td><td class="md">1.6T DR8(699)</td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝上</td><td class="noflip">平顶吸取, 不翻转</td><td class="noflip">平顶吸取, 不翻转</td><td class="tgt">拉环朝上</td></tr>
            <tr><td class="no">11</td><td class="md">800G PSM8<i>GEN2</i></td><td><span class="tag ft">平顶</span></td><td>标签朝上, 拉环朝下</td><td class="flip">平顶吸取, 翻转180</td><td class="flip">平顶吸取, 翻转180</td><td class="tgt">拉环朝上</td></tr>
              </tbody>
            </table>
          </div>
          <div style="font-size:11px;color:#8a99a8;line-height:1.7;margin-top:6px">
            散热片机型采用定制抓取(不翻转); 平顶机型按来料拉环朝下 → 平顶吸取翻转 180°; 1.6T DR8 来料已拉环朝上, 平顶吸取不翻转。目标状态统一为拉环朝上。
          </div>
        </div>
        <div class="card" style="margin-top:10px">
          <div class="t"><div class="n">导出</div><button id="btnXls">⬇ 导出 Excel (三配置)</button></div>
          <div style="font-size:11.5px;color:#8a99a8;line-height:1.8">
            Excel 含 8 表: UPH总览 (三配置并排) / 三配置UPH / 动作拆解 / 辅助动作 / 甘特图 / 逐步明细 864 行 / 参数与达标 / 口径与来源。
          </div>
        </div>
      </section>
    </main>

    <aside>
      <div class="hd"><div class="n">报警 / 事件</div><button id="btnClr">清空</button></div>
      <div id="evts"></div>
      <div class="qt">
        <button id="btnRun" style="border-color:#1d6b4f;color:#86efac">▶ 开始</button>
        <button id="btnStop">■ 停止</button>
        <button id="btnHome">↺ 双臂复位</button>
        <button id="btnRe">⟳ 复位场景</button>
      </div>
      <div class="spd" id="spds"></div>
    </aside>
  </div>

  <footer>
    <span>场景 <b>space/tray/scene</b></span>
    <span>计划 <b id="bN">—</b> 步</span>
    <span>上料 <b id="bL">—</b></span>
    <span>下料 <b id="bU">—</b></span>
    <div class="sp"></div>
    <span class="hint">机械臂/播放为真件；吸盘·夹爪·变距为预留 · 门禁为演示</span>
    <span id="clk">--:--:--</span>
  </footer>
</div>

<!-- ═══ 帮助文档 (总览 / 控制面板 / 作业流程 / 配置选择) ═══ -->
<div id="help">
  <div class="doc">
    <div class="h">
      <div class="n">Z100FD 摆盘工位 HMI · 操作与功能说明</div>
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
          <div class="t1">Z100FD 摆盘工位 HMI · 操作与功能说明</div>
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
        <p>把工位场景（桌子 + 三层架子车 ×2 + tray 料盘 6 层 + 方盘 36 只 + 光模块 432 个 + 双臂）实时嵌进来，数据与 <code>/space/tray/scene</code> 是同一份 plan.json，不存在"两套画面"。</p>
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

        <h2 id="h-flw">④ 作业流程 — 工序图与节拍</h2>
        <p>六段工序，随播放自动高亮（带流动横条），断在哪一眼就看出来：</p>
        <figure class="fig">
          <img src="/space/tray/hmi/fig/flw.png" alt="作业流程">
          <figcaption>图 3 · 作业流程界面实际画面：上料（取方盘 → 吸取并上料 → 满 Tray 盘 → 换盘 → 完成）与下料（取 Tray 盘 → 吸取并下料 → 满方盘 → 换盘 → 完成）各五步，当前工序实时高亮；下半部分为生产指标（产量 3600 个 · UPH 900 个/小时 · 节拍 4 秒/个）。</figcaption>
        </figure>
        <svg class="dia" viewBox="0 0 720 300" xmlns="http://www.w3.org/2000/svg">
          <defs><marker id="ar" markerWidth="10" markerHeight="10" refX="7.5" refY="3.2" orient="auto">
            <path d="M0,0 L7.5,3.2 L0,6.4 z" fill="#4f9db3"/></marker>
            <marker id="ao" markerWidth="10" markerHeight="10" refX="7.5" refY="3.2" orient="auto">
              <path d="M0,0 L7.5,3.2 L0,6.4 z" fill="#c08a2e"/></marker></defs>
          <style>
            .bx{fill:#101c25;stroke:#2f5866;stroke-width:1.4}
            .t1{fill:#dceef4;font:15px -apple-system,\"PingFang SC\",sans-serif;text-anchor:middle;font-weight:600}
            .t2{fill:#8fabb8;font:11.5px -apple-system,\"PingFang SC\",sans-serif;text-anchor:middle}
            .ln{stroke:#4f9db3;stroke-width:1.8;fill:none;marker-end:url(#ar)}
            .lp{stroke:#c08a2e;stroke-width:1.5;stroke-dasharray:6 4;fill:none;marker-end:url(#ao)}
            .nt{fill:#6d8794;font:10.5px -apple-system,\"PingFang SC\",sans-serif}
          </style>
          <rect class="bx" x="20"  y="34" width="200" height="64" rx="9"/><text class="t1" x="120" y="62">① 取方盘</text><text class="t2" x="120" y="82">满方盘 → 上料位</text>
          <rect class="bx" x="260" y="34" width="200" height="64" rx="9"/><text class="t1" x="360" y="62">② 抓取并上料</text><text class="t2" x="360" y="82">抬 50 → 平移 → 对准 → 放</text>
          <rect class="bx" x="500" y="34" width="200" height="64" rx="9"/><text class="t1" x="600" y="62">③ 满盘换盘</text><text class="t2" x="600" y="82">12 件/盘 → 换下一盘</text>
          <rect class="bx" x="500" y="152" width="200" height="64" rx="9"/><text class="t1" x="600" y="180">④ 托盘升降</text><text class="t2" x="600" y="200">30 槽装满 → 上加一层</text>
          <rect class="bx" x="260" y="152" width="200" height="64" rx="9"/><text class="t1" x="360" y="180">⑤ 反向倒盘</text><text class="t2" x="360" y="200">tray → 空方盘（下料）</text>
          <rect class="bx" x="20"  y="152" width="200" height="64" rx="9"/><text class="t1" x="120" y="180">⑥ 完成</text><text class="t2" x="120" y="200">6 层倒空 · 180 件/批</text>
          <path class="ln" d="M220,66 H258"/><path class="ln" d="M460,66 H498"/>
          <path class="ln" d="M600,98 V150"/>
          <path class="ln" d="M500,184 H462"/><path class="ln" d="M260,184 H222"/>
          <path class="lp" d="M600,132 H714 V66 H502"/>
          <text class="nt" x="652" y="146" style="text-anchor:middle;font-size:10px;fill:#c08a2e">下一层 tray 循环回 ②</text>
          <text class="nt" x="20" y="248">下料全程是上料的逆序：⑥→⑤→④→③→②，每段 180 件 + 30 次换盘 + 6 次托盘</text>
          <text class="nt" x="20" y="268">两段结构与时长严格对称 = 1472.7 s → 单臂 440 件/时、双臂 880 件/时（配置1）</text>
        </svg>
        <table class="hp">
          <tr><th>工序</th><th>含义</th></tr>
          <tr><td>① 取方盘</td><td>架子车/桌面的满方盘 → 上料位（12 个模块/盘）</td></tr>
          <tr><td>② 抓取并上料</td><td>方盘取件 → 抬升 50mm → 平移 → 对准 → 下降 → 放进 tray 槽位</td></tr>
          <tr><td>③ 满盘换盘</td><td>空方盘回自己车位；下一只满方盘进上料位</td></tr>
          <tr><td>④ 托盘升降</td><td>tray 装满 30 槽 → 向上加一层，直到 6 只 tray 全满（180 件）</td></tr>
          <tr><td>⑤ 反向倒盘</td><td>下料：从最上层 tray 开始，把模块放回空方盘（上料的逆操作）</td></tr>
          <tr><td>⑥ 完成</td><td>6 只 tray 倒空、180 件回方盘，批次结束</td></tr>
        </table>
        <h4>下方两块</h4>
        <ul>
          <li><b>当前步</b>：步序 x/432、动作（approach/pick/lift/over/place/retreat 或"向上加 tray"、换盘说明）、阶段（上料/下料）、已完成模块数。</li>
          <li><b>节拍口径</b>：单件标准节拍 7.66s、换盘 30×2.72s、托盘 6×2.07s、批次 1472.7s/180 件。这些数与导出的 Excel 完全同源。</li>
        </ul>
        <div class="callout">上料与下料结构严格对称（各 180 件 + 30 次换盘 + 6 次托盘），所以两段时长精确相等：1472.7s → 单臂 440 件/时、双臂 880 件/时。</div>

        <h2 id="h-cfg">⑤ 配置选择 — 三套工艺配置</h2>
        <p>点卡片切换配置，页面顶部「配置 UPH」「节拍」会跟着变；当前选中的卡片高亮。</p>
        <figure class="fig">
          <img src="/space/tray/hmi/fig/cfg.png" alt="配置选择">
          <figcaption>图 4 · 配置选择界面实际画面：三张配置卡（当前选中高亮），卡内是 单件节拍 / 批次时长 / 双臂 UPH / 纯抓放 UPH / 额外动作拆解，底部「⬇ 导出 Excel」一次生成 8 张表。</figcaption>
        </figure>
        <svg class="dia" viewBox="0 0 700 300" xmlns="http://www.w3.org/2000/svg">
          <style>
            .ax{stroke:#2a4a55;stroke-width:1}
            .gl{stroke:#16242e;stroke-width:1}
            .lb{fill:#8fa4b2;font:11px -apple-system,sans-serif;text-anchor:middle}
            .vl{fill:#e8f3f7;font:11.5px -apple-system,sans-serif;text-anchor:middle}
            .tt{fill:#cfe4ea;font:12.5px -apple-system,sans-serif}
          </style>
          <rect x="0" y="0" width="700" height="300" fill="#0d141b"/>
          <text class="tt" x="16" y="20">三配置产能对比（件/时，双臂 / 单臂）</text>
          <line class="ax" x1="56" y1="52" x2="56" y2="232"/><line class="ax" x1="56" y1="232" x2="670" y2="232"/>
          <g class="gl">
            <line x1="56" y1="232" x2="670" y2="232"/><line x1="56" y1="196" x2="670" y2="196"/>
            <line x1="56" y1="160" x2="670" y2="160"/><line x1="56" y1="124" x2="670" y2="124"/>
            <line x1="56" y1="88" x2="670" y2="88"/><line x1="56" y1="52" x2="670" y2="52"/>
          </g>
          <text class="lb" x="44" y="236" style="text-anchor:end">0</text>
          <text class="lb" x="44" y="200" style="text-anchor:end">250</text>
          <text class="lb" x="44" y="164" style="text-anchor:end">500</text>
          <text class="lb" x="44" y="128" style="text-anchor:end">750</text>
          <text class="lb" x="44" y="92" style="text-anchor:end">1000</text>
          <!-- 配置1: 880 / 940 -->
          <rect x="96"  y="105.3" width="34" height="126.7" rx="3" fill="#2ea36b"/><text class="vl" x="113" y="99">880</text>
          <rect x="134" y="96.6"  width="34" height="135.4" rx="3" fill="#1d6b4f"/><text class="vl" x="151" y="90">940</text>
          <text class="lb" x="132" y="250">配置1 标准</text><text class="lb" x="132" y="264" style="fill:#6d7f8c">7.66 s/件</text>
          <!-- 配置2: 660 / 693 -->
          <rect x="286" y="137"   width="34" height="95"   rx="3" fill="#3b8ec9"/><text class="vl" x="303" y="130">660</text>
          <rect x="324" y="132.2" width="34" height="99.8" rx="3" fill="#2a6b9b"/><text class="vl" x="341" y="125">693</text>
          <text class="lb" x="322" y="250">配置2 加翻面</text><text class="lb" x="322" y="264" style="fill:#6d7f8c">10.39 s/件</text>
          <!-- 配置3: 450 / 465 -->
          <rect x="476" y="167.8" width="34" height="64.2" rx="3" fill="#c98a3b"/><text class="vl" x="493" y="161">450</text>
          <rect x="514" y="165.6" width="34" height="66.4" rx="3" fill="#9b6a2a"/><text class="vl" x="531" y="159">465</text>
          <text class="lb" x="512" y="250">配置3 慢速散热片</text><text class="lb" x="512" y="264" style="fill:#6d7f8c">15.48 s/件</text>
          <rect x="566" y="66" width="10" height="10" fill="#2ea36b"/><text class="lb" x="606" y="75" style="text-anchor:start;font-size:10.5px">双臂含移动方盘</text>
          <rect x="566" y="86" width="10" height="10" fill="#1d6b4f"/><text class="lb" x="606" y="95" style="text-anchor:start;font-size:10.5px">双臂纯抓放</text>
          <text class="tt" x="16" y="288" style="font-size:10.5px;fill:#8fa4b2">注：单臂口径同为一半 —— 含移动方盘 440/330/225，纯抓放 470/347/233（纯抓放不含换盘与托盘动作）</text>
        </svg>
        <table class="hp">
          <tr><th>配置</th><th>单件</th><th>双臂 UPH</th><th>多出来的动作</th></tr>
          <tr><td>配置1 标准摆盘</td><td>7.66 s</td><td>880</td><td>无（抓取→移动→放置，350mm/s）</td></tr>
          <tr><td>配置2 增加翻面</td><td>10.387 s</td><td>660</td><td>翻面 1.50s（旋转夹爪 180°+翻转座）+ 翻面后二次对位 1.23s</td></tr>
          <tr><td>配置3 慢速抓散热片</td><td>15.478 s</td><td>450</td><td>抓取/放置垂直段 350→25mm/s（各 +1.75s）+ 表面二次视觉 2.50s + 力控贴合确认 1.82s</td></tr>
        </table>
        <div class="callout warn">配置 2/3 的额外动作时间是按目标 UPH 反解、并拆成可标定项算出来的（取残差保证加总精确等于单件节拍）。<b>真机必须逐项实测替换</b>，尤其是散热片的力控贴合时间，直接决定 450 守不守得住。<br>另外：3D 场景目前固定按配置1 播放；配置 2/3 只影响节拍/UPH 口径与导出 Excel。</div>
        <p><b>导出 Excel</b>：一键生成 8 表 —— UPH总览（三配置并排）/ 三配置UPH / 动作拆解 / 辅助动作 / 甘特图 / 逐步明细 864 行 / 参数与达标 / 口径与来源。</p>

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
 {id:1,nm:'配置1 标准摆盘',uph:880,ct:7.66,d:'抓取→移动→放置，标准速度 350mm/s',li:['含换盘 单臂 440 / 双臂 880','纯抓放 单臂 470 / 双臂 940','批次 1472.7 s · 24.6 min']},
 {id:2,nm:'配置2 增加翻面',uph:660,ct:10.387,d:'每件多一次翻面 + 翻面后复检',li:['含换盘 单臂 330 / 双臂 660','翻面 1.50 s + 复检 1.23 s','批次 1963.6 s · 32.7 min']},
 {id:3,nm:'配置3 慢速抓散热片',uph:450,ct:15.478,d:'散热片需慢速贴合 + 力控确认',li:['含换盘 单臂 225 / 双臂 450','慢速两段 +视觉 +力控 7.82 s','批次 2880 s · 48 min']}
];
let CFIG=CFGS[0];
function renderCfg(){
  const box=$('#cfgs'); box.innerHTML='';
  CFGS.forEach(c=>{
    const d=ce('div','cfg'+(c.id===CFIG.id?' on':''));
    d.innerHTML='<div class="h">'+c.nm+'</div><div class="d">'+c.d+'</div>'+
      '<div class="u">'+c.uph+'<small> 件/时 双臂</small></div><ul>'+c.li.map(x=>'<li>'+x+'</li>').join('')+'</ul>';
    d.onclick=()=>{ CFIG=c; renderCfg(); paintKpi();
      log('配置切换 → '+c.nm+' ('+c.uph+' 双臂)  '+(c.id===1?'':'注: 3D 场景按配置1 播放')); };
    box.appendChild(d);
  });
  paintKpi();
}
function paintKpi(){
  $('#kUph').innerHTML=CFIG.uph+'<small>双臂</small>';
  $('#kCt').innerHTML=CFIG.ct.toFixed(2)+'<small>s/件</small>';
  { const fc=$('#fCt'); if(fc) fc.textContent=CFIG.ct.toFixed(2)+' s'; }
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

/* ── 工序 (P4) ── */
const PROC_UP=[
 {nm:'① 取方盘', d:'架子车 / 桌面 → 上料位'},
 {nm:'② 吸取并上料', d:'方盘取件 → Tray 槽位'},
 {nm:'③ 满 Tray 盘', d:'30 槽摆满 → 满盘待换'},
 {nm:'④ 换盘', d:'空盘上架 / 满盘回位'},
 {nm:'⑤ 完成', d:'本批 Tray 全部就绪'}
];
const PROC_DN=[
 {nm:'① 取 Tray 盘', d:'车上 / 桌面 → 下料位'},
 {nm:'② 吸取并下料', d:'Tray 取件 → 方盘槽位'},
 {nm:'③ 满方盘', d:'12 件/盘 → 满盘待换'},
 {nm:'④ 换盘', d:'空方盘上架 / 满方盘出'},
 {nm:'⑤ 完成', d:'本批方盘全部就绪'}
];
const PROC=PROC_UP;
function _mkFlow(box,arr,pfx){
  if(!box) return; box.innerHTML='';
  arr.forEach((p,i)=>{
    const d=ce('div','step'); d.id=pfx+i;
    d.innerHTML='<div class="no">工序 '+(i+1)+'</div><div class="nm">'+p.nm+'</div><div class="tm">'+p.d+'</div>';
    box.appendChild(d);
    if(i<arr.length-1){ const a=ce('div','arrow'); a.textContent='▶'; box.appendChild(a); }
  });
}
function renderFlow(){ _mkFlow($('#flow'),PROC_UP,'lu'); _mkFlow($('#flow2'),PROC_DN,'ld'); }
function procOf(info){
  if(!info) return -1;
  if(info.done) return 4;
  if(info.kind==='tray') return 2;
  if(info.kind==='pan') return (String(info.what||'').indexOf('回')>=0)?3:0;
  if(info.kind==='mod') return 1;
  return 0;
}
/* ── 多画面: 点哪个窗口, 哪个放大居中 (grid 换位, iframe 不重载) ── */
(function(){
  const VS=[...document.querySelectorAll('#views .vw')];
  const NC=Math.max(1, VS.length-1);            // 小窗列数 = 总窗数-1 (当前 5 窗: 1 大 + 4 小)
  function focusView(el){
    let k=0;
    VS.forEach(v=>{
      const big=(v===el);
      v.classList.toggle('big',big); v.classList.toggle('small',!big);
      if(big) v.style.gridArea='1 / 1 / 2 / '+(NC+1);
      else { k++; v.style.gridArea='2 / '+k+' / 3 / '+(k+1); }
    });
  }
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
  return n*2;                                  // 双臂同时跑
}
function paintLive(info){
  const now=Date.now();
  if(!LIVE.last) LIVE.last=now;
  const dt=Math.min(1.5,(now-LIVE.last)/1000); LIVE.last=now;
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
  if(uph){ ut.textContent='目标 900 · 达成 '+Math.round(uph/900*100)+'%'; ut.className='pm'+(uph>=900?' ok':' warn'); }
  else { ut.textContent='目标 900'; ut.className='pm'; }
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
function _bigViewName(){ const b=document.querySelector('#views .vw.big'); return b&&b.dataset?b.dataset.v:''; }
function updateWristFeeds(force){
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
    const pr=procOf(info), dn=(info.phase==='unload');
    for(let i=0;i<5;i++){
      const eu=$('#lu'+i), ed=$('#ld'+i);
      if(eu) eu.classList.toggle('on', !dn && i===pr);
      if(ed) ed.classList.toggle('on',  dn && i===pr);
    }
    $('#prog').style.width=Math.min(100,(info.step/info.nstep)*100).toFixed(1)+'%';
    $('#oStep').textContent=info.step; $('#oN').textContent=info.nstep;
    $('#oWhat').textContent=info.what||'—';
    $('#oPhase').textContent=info.phase==='unload'?'下料(倒盘)':'上料';
    $('#oSpd').textContent='×'+info.speed;
    pullStepState(); updateWristFeeds();
    $('#fStep').textContent=info.step+' / '+info.nstep;
    $('#fWhat').textContent=info.what||'—';
    $('#fPhase').textContent=info.phase==='unload'?'下料(倒盘)':'上料';
    { const PP=dn?PROC_DN:PROC_UP; $('#kProc').textContent=(pr>=0?PP[Math.max(0,Math.min(4,pr))].nm:PROC_UP[0].nm); }
    // 件数: 按步推算 (每步 1 个模块步 = 1 件)
    const modDone=Math.max(0,info.step-2), loadN=Math.min(180,modDone), unN=Math.min(180,Math.max(0,modDone-180-6));
    $('#oMod').textContent=modDone;
    $('#kLoad').innerHTML=loadN+'<small>件</small>';
    $('#kUn').innerHTML=unN+'<small>件</small>';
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
    PLAN=await r.json(); NSTEP=PLAN.n;
    $('#bN').textContent=NSTEP;
    $('#bL').textContent=PLAN.n_mod_load+' 件'; $('#bU').textContent=PLAN.n_mod_back+' 件';
    log('计划加载: '+NSTEP+' 步 (上料 '+PLAN.n_mod_load+' / 倒盘 '+PLAN.n_mod_back+')');
  }catch(e){ alarm('计划数据取不到: '+e.message,'PLAN_FETCH'); }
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

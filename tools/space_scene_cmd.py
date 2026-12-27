# -*- coding: utf-8 -*-
"""8888 进程内 · 场景指令通道 (薄壳: 存储已并入统一数据空间单表 space_unified_bus)

协议/语义与旧版完全一致:
  POST /space/tray/scene/cmd_ack   {"id":N,"status":"running|done|error","ok":true,"result":{...}}
  GET  /space/tray/scene/cmd.json?since=N  → 下一条 pending 指令 (没有则 cmd:null)
  POST /space/tray/scene/arm_state {"R":{q,tcp}, "L":{q,tcp}, "busy":bool, "action":str}
  GET  /space/tray/scene/arm_state.json    → 场景页最新上报 + 指令队列快照

指令 kind: joint / tcp / action / nav
存储: 与记忆总线同一张表 (space_unified_bus._T), 队列行 kind=cmd, 状态行 kind=state。
"""
from __future__ import annotations

import space_unified_bus as UB

MAX_HISTORY = UB.MAX_CMD_HISTORY
STICKY_S = UB.STICKY_S


def submit(kind, replace=None, **kw):
    return UB.submit_cmd(kind, replace=replace, **kw)


def poll(since=0, client=None, role=None):
    return UB.poll_cmd(since=since, client=client, role=role)


def get(cid):
    return UB.get_cmd(cid)


def ack(cid, status=None, ok=None, result=None, err=None):
    return UB.ack_cmd(cid, status=status, ok=ok, result=result, err=err)


def wait_cmd(cid, timeout=120.0, poll_s=0.08):
    return UB.wait_cmd(cid, timeout=timeout, poll_s=poll_s)


def set_page_state(payload):
    return UB.set_page_state(payload)


def snapshot(include_history=10, role=None):
    return UB.scene_snapshot(include_history=include_history, role=role)


def reset():
    return UB.reset_cmds()

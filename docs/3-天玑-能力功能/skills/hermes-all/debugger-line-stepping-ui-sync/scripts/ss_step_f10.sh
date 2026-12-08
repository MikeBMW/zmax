#!/usr/bin/env bash
# 一秒一行步进器 (F10) —— 可随时停, 且绝不往别的窗口里打字
#
# 用法: ss_step_f10.sh <日志文件> <收尾匹配串> <编辑器窗口id> [最大拍数]
#   窗口id: DISPLAY=:0 xdotool search --name "Visual Studio Code" | head -1
# 停:   touch /tmp/ss_step.stop       (一拍内退出, 不动鼠标不用切窗口)
#
# 三条设计约束 (都是踩过的):
#  1) 只在"当前焦点 == 编辑器窗口"时发 F10; 用户点回终端/别的窗口 => 本轮跳过, 不注入按键
#     (裸 `xdotool key F10` 会把 ESC[21~ 每秒塞进用户正在输入的终端行, 表现成"终端不能输入")
#  2) 每拍先看停止文件, 有就立刻退; 日志出现收尾串也退 —— 不许有"只能等它跑完"的循环
#  3) 计数每拍自增 (不是"真发了键才加"), 否则跳过分支 = 死循环
set -u
LOG="${1:?log}"; DONE="${2:?done-pattern}"; WIN="${3:?editor-window-id}"; MAX="${4:-1600}"
STOP=/tmp/ss_step.stop
rm -f "$STOP"
n=0; steps=0; skipped=0
export DISPLAY="${DISPLAY:-:0}"
while [ "$n" -lt "$MAX" ]; do
  n=$((n+1))
  [ -f "$STOP" ] && { echo "STOP file @ tick $n (F10 sent $steps, skipped $skipped)"; exit 0; }
  if grep -q "$DONE" "$LOG" 2>/dev/null; then echo "DONE marker @ tick $n (F10 sent $steps, skipped $skipped)"; exit 0; fi
  act=$(xdotool getactivewindow 2>/dev/null || echo 0)
  if [ "$act" = "$WIN" ]; then
    xdotool key --clearmodifiers F10 2>/dev/null; steps=$((steps+1))
  else
    skipped=$((skipped+1))
  fi
  sleep 1.0
done
echo "MAX ticks $n reached (F10 sent $steps, skipped $skipped)"

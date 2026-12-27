# 黑屏/息屏取证（先定责，不先猜）

## 判定步骤
1. 显式用 `DISPLAY=:0` 查系统显示状态：`xset q`（`Monitor is On/Off`、DPMS）、`/sys/class/backlight/*/{brightness,max_brightness,bl_power}`、`/proc/acpi/button/lid/*/state`、`loginctl list-sessions`、`wmctrl -l`。命令环境若没继承 DISPLAY，拿到的“无窗口/黑屏”是假的。
2. 截当前帧定责：`DISPLAY=:0 scrot -o /tmp/screen.png`（没有 scrot 用 `import -window root`）再用 vision 看。截图正常 = 主机画面在；物理黑屏/远程黑屏属息屏·背光·ToDesk 链路，不是系统崩溃。
3. 背光 `bl_power=0`、brightness>0、`Monitor is On`、无锁屏时，优先让用户按空格/回车或动鼠标唤醒，或重连 ToDesk；不要重装显卡/重启显示管理器。
4. `xset q` 里 DPMS Enabled 但 Standby/Suspend/Off 全为 0 时系统并未自动关屏；用 `uptime`、`journalctl -b --no-pager | grep -i -E 'suspend|backlight|drm'`、lid state 排除真休眠（合盖/电池）。

## 常见结论口径
- 系统会话 active、显示器 On、截图有桌面、无锁屏 → 主机正常，问题在物理屏/远程链路；回答给证据（亮度、DPMS、截图所见），不要说是系统故障。
- 用户是通过 ToDesk 看这台机而本机截图正常 → 让用户重连 ToDesk 或看本机屏幕即可。

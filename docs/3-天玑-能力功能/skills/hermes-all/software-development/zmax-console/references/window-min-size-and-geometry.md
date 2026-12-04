# 控制台窗口「不能再缩小」与窗口几何

> 入口: 用户报「控制台窗口怎么不能再缩小了」/「窗口位置又变了」时看这里。

## 诊断顺序(3 步)
```bash
wmctrl -l | grep -i "XSpace"          # ① 先拿真窗口 id (别用 xdotool search --name)
DISPLAY=:0 xdotool getwindowgeometry --shell <id>
DISPLAY=:0 xdotool windowsize <id> 900 620 ; sleep 1.5
DISPLAY=:0 xdotool getwindowgeometry --shell <id>    # ② 读回: 没变 = 有硬下限
```
③ 有下限就去代码里找硬设, 不要靠猜布局: `grep -n "setMinimumSize" tools/gui/studio.py`。

## 两个坑(都实际踩过)
- 🔴 **`xdotool search --name "XSpace ZMAX"` 会返回多个窗口, 其中可能是已关闭但未销毁的僵尸窗口**:
  对僵尸改尺寸一切"成功"但画面毫无变化, 会误判成"改代码没生效"。以 `wmctrl -l | grep XSpace` 那行为准,
  它只列当前真实可显示的窗口。
- 🔴 **`wmctrl -ir <id> -e 0,x,y,w,h` 会被 WM 再夹一次**(实测请求 1280x1006 落成 1351x1072)。
  要精确落位用 `xdotool windowsize <id> W H` + `xdotool windowmove <id> X Y`, 之后**回读几何**再说"已恢复"。

## 根因与修法
`Studio.__init__` 末尾一行硬下限把宽度锁死:
```python
self.setMinimumSize(1280, 820)      # ← 「不能再缩小」就是这个
self.setMinimumSize(900, 560)       # 改法: 放到 900x560 (高度也随之放开)
```
布局侧还有下限(不要随手改): 左侧「系统0/1/2」栏 `setMinimumWidth(260)` + 画布页最小宽约 1020
⇒ 1280 ≈ 260 + 1020。所以只改布局不放开 `setMinimumSize` 没用; 放开后仍要实测能否真缩到 900。

## 生效与验收
- 改完 `py_compile` → 重启一次控制台(`kill -9` 当前 studio 再 `DISPLAY=:0 ./launch_studio.sh`),
  再按诊断①~②实测"请求 900x620 → 真得 900x620"才算改好; 只报"代码改了"会被追问。
- 重启后按用户原值恢复几何并回读, 同时把画布页拉回(`/tmp/zmax_nav_cmd` 写 `ss_canvas`、需要时 `side_hide`),
  别让他自己再摆一遍。
- 交付口径: 先说"根因是代码里硬写的 1280x820", 再给实测数字, 最后说"已恢复到原尺寸"。

## 附带: 他问"怎么又变慢了"时先量再改
```bash
uptime; free -g | head -2
ps -eo pcpu,pid,cmd --sort=-pcpu | head -6
```
负载/内存都不高时, 通常是个别进程吃满单核: 远控编码(`ToDesk_Session` 70%+)、
语言服务(`pyright-langserver`)、以及重启控制台时被自动带起的渲染服务(`ar_scene_render_server`)。
按进程名报百分比, 不要笼统说"系统慢"; 停服务只可停不可自行重启。

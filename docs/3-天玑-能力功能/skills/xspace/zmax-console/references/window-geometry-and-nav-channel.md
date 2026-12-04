# 控制台窗口几何 + 命令通道 (/tmp/zmax_nav_cmd)

## 窗口缩不小 = 代码里的硬下限, 不是布局撑的
- 真因: `studio.py` `Studio.__init__` 末尾一句 `self.setMinimumSize(1280, 820)`。
  改成 `(900, 560)` 并重启控制台即生效 (实测请求 900x620 被接受; 改前 900/1200 全部被夹回 1280)。
- 宽度下限 ≈ 左系统栏 260 + 画布页最小宽 ≈1020; 只缩宽不缩高是正常现象, 高度本来就能缩。
- 改完必须重启控制台 (无文件监听), 并把用户原来的几何还原: `wmctrl -ir <wid> -e 0,x,y,w,h`。

## 取"可见"窗口 id 再量几何
`xdotool search --name XSpace | head -1` 可能拿到隐藏的旧窗口 ⇒ `windowsize` 后 `getwindowgeometry`
纹丝不动, 看起来像"窗口不能缩放"。用:
```bash
wmctrl -l | grep -i "XSpace ZMAX" | tail -1   # 标题带当前页的那个才是可见窗
```
判据: 请求尺寸后 `getwindowgeometry` 的 WIDTH 真变了 = 改到了对的窗。

## 命令通道动词 (一行=一个命令, 文件读后即删)
| 动词 | 作用 | 备注 |
|---|---|---|
| `ss_canvas` | 打开/切到状态空间画布 | 幂等, 可重复发 |
| `side_hide` / `side_show` | 右侧「主参数 M」侧栏收起/展开 | 不碰鼠标 |
| `ss_step <ms>` | 画布自动单步, 间隔 ms | 会先停旧定时器再起新的 |
| `ss_node <kw>` | 定位节点并**双击** | 会弹参数窗, 不适合调试联动 |
| `ss_ping <kw>` | 定位节点 + 视口跳转 + 金框高亮 | 无弹窗; 逐行调试联动用这个 |

## ss_ping 的匹配与生效条件
- **按名字匹配, 不要按 id**: 内存节点的 `id` 不一定是 `VEH.5.xx` (可能还是 `ss_*` / `row_*`),
  按 id 传会静默不命中 —— 控制台一句日志都不打, 画布也不动。传节点全名 (子串匹配) 才稳。
- 新增动词后**必须重启控制台**; 判据是控制台日志出现 `🧿 ss_ping: <kw> → id=... 名称`。
- 高亮走 `simulink._highlight_node(node, ms, follow=True)`, 跳视口走 `canvas.focus_node(id)`, 两个都 try/except 包住,
  其中一个缺失也不能让命令通道整条挂掉。

## 后台服务与被带起的进程
控制台启动会拉起 AR 渲染/sam3/infer 等子进程 (实测 ar_scene_render 占 ~58% CPU, sam3 占 ~2.3GB 显存)。
用户抱怨"卡"时先 `ps -eo pcpu,pid,cmd --sort=-pcpu` 看这几个; 只停不重启, 要永久省 CPU 必须改启动处的 auto_start。

# 控制台「卡死」= 背景层逐点绘制 —— 定位与修法

症状: 控制台窗口能看见但点不动、鼠标无响应; 进程还在; 单核 CPU 75% 持续十几分钟不掉。

## 零、先分诊: 是「主机在换页」还是「绘制卡死」

用户说「卡」不等于绘制问题; 同一时段主机可能真被挤死。四条命令走完再动 py-spy:

```bash
uptime; free -g                    # load 不高但 available 很小 + swap 用满 ⇒ 换页, 不是 GUI
ps -eo rss,cmd --sort=-rss | head  # 同一个模型/服务两份以上 ⇒ 重复启动, 先杀旧的一份
du -sh <log_dir>/* | sort -h | tail  # 单文件 GB 级日志 (如 skill_calls.log 7G) ⇒ 轮转
systemctl list-units 'zmax-*' --state=running   # 0 客户端还在持续出帧的渲染 unit ⇒ 停
```

实测形态: 32 核 87% idle、load 4.9，但用户仍说卡 —— 真因是 swap 5.8G 用满 + 重复模型进程 ×2.4G + 7.4G 日志。
处置: 杀重复进程 → 轮转日志 → `swapoff -a && swapon -a` 重置(16s, 5.8G→0) → `drop_caches` → 停无连接的渲染 unit。
`zmax_log_guard.sh` 挂 `/etc/cron.hourly/` 每小时把 >200MB 日志裁到尾部 50MB, 否则下周又是 7G。

## 定位(不要猜, 先看主线程栈)

```bash
py-spy dump --pid <studio_pid>
```

判据: `MainThread` 状态 `active+gil` + 栈顶是 `drawBackground (simulink_module.py)` ← `main (studio.py)`
⇒ 渲染把事件循环饿死, **不是死锁、不是 IO**。死锁的特征是 `gil` 等待或 futex, 不会烧 75% CPU。

## 根因(通用形状)

`drawBackground` 里双重 `for` 逐点 `drawPoint` 画网格, 点数 ∝ 视口面积 / 网格间距²。
缩到 0.1 倍时一屏 ≈ 3.5e4 点; 鼠标悬停每 300ms 触发一次重绘 ⇒ 每帧几十毫秒, 主线程饱和。
**任何 QGraphicsView 的 drawBackground 都不能按「点数」做工作。**

## 修法(缓存位图平铺)

```python
# 缓存一次 40×40 的 tile, 之后 O(1) 平铺
dpr = float(painter.device().devicePixelRatioF())
pm = QPixmap(int(tile*dpr), int(tile*dpr)); pm.setDevicePixelRatio(dpr); pm.fill(base)
p = QPainter(pm); p.setPen(grid_color); p.drawPoint(0, 0); p.end()
painter.drawTiledPixmap(rect, pm, QPointF(-int(rect.left()) % tile, -int(rect.top()) % tile))
```

两个细节错了会以「看着没问题」的形态翻车:
- 不 `setDevicePixelRatio(dpr)` ⇒ 高 DPI 屏上网格点变糊/变粗 (逻辑尺寸按物理像素铺, 平铺 2× 密)。
- 不给 `offset` ⇒ 平铺从视口原点起算, 拖动/滚动时网格随视口滑动 (背景跟着跑)。
  取模用 `-int(rect.left()) % grid`, 负坐标也成立。
- 缓存 key 带上 (canvas 色, grid 色, 间距) 并设条数上限; 主题切换时要能重建。

再加两条闸:
- 屏幕上点距 < 4px 就不画(网格已密到无信息量);
- 点距 < 8px 时自动把网格间距翻倍。

复杂度从 O(视口点数) 降到 O(1)。

## 验收

1. `py_compile` 通过。
2. **真机截图**确认网格还在、缩放不变形(纯静态检查不够)。
3. CPU 回落(同一交互下不再持续高占用)。
4. GUI 属「禁自重启」范围: 改完不自行拉起, 等用户说启动。

## 探针陷阱: import 期 `sys.exit(0)`

`simulink_module` 这类大模块在 import 期会跑环境闸(单线程模式等), 可能直接 `sys.exit(0)`。
结果是探针**静默退出、无输出、exit code 0** —— 看起来像「脚本没打印」其实是整个进程已经退了。

- 探针一律 `echo "exit=$?"` 并把结果写文件, 不要只看 stdout。
- 同一探针连续两次无输出就停手, 换成 `py_compile` + 真机验证; 不要反复换写法刷次数。
- 需要函数级探针时, 用 `inspect.getsource` 读源码文本判断逻辑, 不要为了拿绑定去 import 整个模块。

## 画布改动没有文件监听

改完 JSON 不会自动生效: 要么在控制台里 `📂 加载 JSON…`(Ctrl+Shift+L), 要么重启。
不能走正常关窗 —— `closeEvent` 会把**内存里的旧画布**写回工程存档, 与磁盘改动互相覆盖; 需要停就 `kill -9 <pid>`。

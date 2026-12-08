# 控制台"静默消失" —— 三种死法, 三种判据

同一个表象(进程没了、日志断在某一行、用户报"怎么退出了"), 机制完全不同。**先按证据分类, 再谈修**。

| 死法 | 特征 | 判据 | 修法 |
|---|---|---|---|
| ① 单实例锁被占 | 启动后**立刻** exit 0、0 行日志、**没有窗口** | `ss -ltn \| grep 8895` 有人在听 | 锁端口与对外服务分开(见下节) |
| ② PyQt5 内嵌 WebEngine 崩 | 启动**成功**、主窗口正常、**打开内嵌网页窗之后** 4~6 秒整个进程没了 | 日志最后一行是“产品服务窗已开” + `journalctl -k` 有一条 `traps: python trap int3 ... libQt5WebEngineCore.so.5` | 默认**不内嵌**: 外部 chromium 打开(DBUS 修好 + 独立 profile)。AA_ attr + WebEngine flags 只是缓解, 实测仍崩 |
| ③ 外部信号/被杀 | 任意时刻没了, closeEvent 也不跑 | 信号处理器若有 print 会出现; `journalctl` 有 systemd 记录 | 查谁发的信号(不在本文件范围) |

---

# ① 起了但没窗口 —— 先查单实例锁的端口冲突

## 症状
`studio.py` 启动后**立刻 exit 0、日志 0 行、没有窗口**, 没有任何堆栈。(不是缺 PyQt5、不是 DISPLAY、不是依赖)

## 机制
`tools/gui/studio.py::_single_instance_guard()` 用 **bind 一个固定端口** 当单实例锁。
历史上锁端口 = **8795**, 而 `tools/hil_local_api.py` 恰好就在 `0.0.0.0:8795` 起 HTTP(手机 HIL 面板)
⇒ 两者互斥: 谁先起谁占口。

- HIL API 先起 ⇒ 控制台 bind 失败 ⇒ 判定"已经有一个在运行" ⇒ 直接退出。
- 控制台先起 ⇒ HIL API bind 失败 ⇒ 手机 HIL 面板 8795 打不开。
- 更坑: 退出路径是 `os._exit(...)` 跳过解释器 finalize(**故意的**, 为了不触发 QThread abort),
  但它也**跳过了 stdout flush** ⇒ 那句"已经有一个控制台在运行"根本落不了盘 ⇒ 看不出来。

## 诊断三步(顺序别换)
```bash
ss -ltn | grep -E ':(8795|8793|8797|8802|8895)\b'        # ① 谁在这个端口上听
ss -ltnp | grep 8795                                     #    持有着是 hil_local_api 还是 studio
grep -n '_single_instance_guard' -A12 tools/gui/studio.py  # ② 锁绑的是哪个端口
```
③ 结论: **锁端口必须与任何对外服务分开** (现锁在 8895, HIL API 继续用 8795)。

## 启动与验收
```bash
# 启动(禁自行 restart 的纪律照旧: 用户点名才起) —— 用工具后台, 不要 nohup/&(会被拦)
terminal(background=true, persist_on_release=true,
         command="cd ~/zmax && DISPLAY=:0 ./gui-venv311/bin/python tools/gui/studio.py > /tmp/studio_boot.log 2>&1")
```
**三条同时成立才算起来**(任一条缺都不算, 单看进程/端口会被旧实例或别的服务骗):
1. `wmctrl -l` 里出现 `XSpace ZMAX` 窗口  2. 锁端口(`8895`)在听  3. 对外服务 `8795 /health = 200`

---

# ② 打开内嵌网页窗后整个控制台静默消失 (PyQt5 + QWebEngineView)

## 症状
启动完全成功(主窗口出、首页对、后台页面建完), 用户点「产品服务 / AR 页面 / 任何内嵌 WebEngine 的按钮」,
窗口看着开出来了(`✅ ...窗已开 (QtWebEngine 内嵌): http://127.0.0.1:8788/`), **然后整个控制台进程消失**。
再点图标又能起来, 再点那个按钮又消失 —— 100% 复现但零报错。

## 静默消失取证链 (全阴性 = 死在 C++/chromium 侧, 别再去猜 Python 异常)
```bash
ls -l /tmp/closeEvent_stack.log && tail -5 /tmp/closeEvent_stack.log   # closeEvent 有没有跑
coredumpctl list | tail -3                                             # 有没有 core
sudo dmesg -T | grep -iE 'segfault|oom|killed process'                 # 有没有被内核杀
sudo journalctl -k -S '<HH:MM>' | grep -iE 'trap int3|segfault'        # chromium 自己 abort 会留 trap int3
journalctl -u zmax-mem-guard -S '<HH:MM>' | tail -5                    # 内存守护是否动手
ss -ltn | grep 8895                                                    # 单实例锁是否冲突
grep -n '📴 收到信号' /tmp/studio_launch.log                            # 信号处理器有没有被触发
```
**这一组的意义**: `closeEvent` 不执行 ⇒ 不是正常关窗/不是 `app.quit()`(systerm 的 SIGTERM 路径会走它),
而且**工程不会自动保存**(`closeEvent` 里才存 `zmax_space.proj`) ⇒ 顺带解释了用户丢掉的工作。
四件事都阴性时, 唯一剩下的就是 C++/子进程把宿主进程带走。

## 根因
PyQt5 要求 `Qt.AA_ShareOpenGLContexts` 或 `QtWebEngineWidgets` 的 import 发生在
**`QApplication` 构造之前**。而 studio 是在 `_open_portal_in_app()` **函数内部**惰性 import 的,
那时 QApplication 早建好了 —— 顺序非法。

实测对照(同一个 `gui-venv311`, `QT_QPA_PLATFORM=offscreen`):
- 不设 attribute、QApplication 后 import ⇒ 直接 `ImportError: QtWebEngineWidgets must be imported or
  Qt.AA_ShareOpenGLContexts must be set before a QCoreApplication instance is created`
- 若该模块已被别处先 import 过 ⇒ 只剩一句 `Qt WebEngine seems to be initialized from a plugin` 警告,
  窗口"开出来了", 随后 chromium 侧把进程带走(无 traceback、无 core —— 正是本症状)
- QApplication 之前设了 attribute ⇒ 建窗、load、exec 全部正常

## 缓解手段 (两段都做, 但**不能保证**不崩)
```python
# main() 里, QApplication 构造之前 (与 AA_DisableWindowManagerEffects 同一处)
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication
QApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)
# ⚠️ 只设这一行不够: 实测仍会 `trap int3 ... libQt5WebEngineCore.so.5` 把进程带走。
#   必须在 WebEngine 侧也关掉 GPU 合成(本地索引页不需要 GL) + 禁沙箱/共享内存:
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS",
                      "--disable-gpu --disable-gpu-compositing "
                      "--disable-dev-shm-usage --no-sandbox")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
```
- `setdefault` 而不是覆盖: 外部/launcher 已设过就尊重外部值。
- 这两个 env 同样是**启动前**才生效 ⇒ 改完必须重开控制台; 用户正在看时不得自行重启。
- 任何内嵌 WebEngine 的 PyQt5 程序都要这一行, **不能靠"先 import 一次"绕**(顺序还是错的, 只是把错误变成静默崩溃)。
- 验收不是"窗开出来", 而是"窗开出来之后进程还活着"(`ps` 里 studio 还在 + closeEvent_stack.log 无新条目)。
- 这是启动前属性, 跑着的进程改不了 ⇒ **改完必须重开一次控制台**, 用户正在看的时候不得自行重启。
- 兜底: 内嵌开窗那段本来就 `except` → 回退 `xdg-open` 外挂浏览器; 要临时不踩雷, 可直接用外挂浏览器打开同一 URL。

## 真修法: 默认不内嵌, 走外部浏览器
两次对照实测: 只设 `AA_ShareOpenGLContexts` 崩; 再加上面那串 `--disable-gpu/--no-sandbox` **仍然崩**
(同一条 `trap int3 ... libQt5WebEngineCore`), 只是崩溃时间从 ~5s 变成 ~4s。所以这两段只能算降概率。
在同一个控制台里想把这两个页面打开, 就要走已经跑通的那条链路:

```python
# 默认外部浏览器; 需要内嵌时显式 ZMAX_PORTAL_EMBED=1
if os.environ.get("ZMAX_PORTAL_EMBED") != "1":
    env = dict(os.environ)
    if str(env.get("DBUS_SESSION_BUS_ADDRESS", "")).startswith("disabled"):
        env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/run/user/%d/bus" % os.getuid()
    prof = os.path.expanduser("~/snap/chromium/common/zmax_portal_profile")   # snap 只允许写这里
    os.makedirs(prof, exist_ok=True)
    subprocess.Popen(["chromium", "--user-data-dir=" + prof, "--no-first-run",
                      "--new-window", url], env=env, start_new_session=True,
                     stdout=open("/tmp/zmax_portal_browser.log", "ab"), stderr=subprocess.STDOUT)
    return url
```
- **崩溃点必须在“建 view 之前”就分流**: 进程级 abort 抛不进 Python, 在 `try/except` 里兜 `QWebEngineView`
  是无效的 —— 窗口“开出来”的那一秒日志已经写成功, 4 秒后才整体消失。
- 两个入口都要分流: 控制台自己的 `_open_portal_in_app()` 与画布模块里的 `_open_portal_window()` 是两份代码,
  只堵一个另一个照样把进程带走。
- 用户看到的是“点产品服务又崩了”, 所以修完必须真点一次并盯 20 秒: 进程还在 + `journalctl -k` 无新 trap。

## 入口被改名 = 用户认定“功能被删了”
工具栏按钮改名并改指向(工位总览 → 产品大屏 → 产品服务, 指向从 `:8793/station` 换成总索引)之后,
原来的 6 路同屏页只剩索引里一张卡 ⇒ 用户第一句话是“工位总览哪里去了？”。
定式: **改指向时保留原能力的直达入口** —— 要么原按钮不动另设总索引入口, 要么新按钮旁边补一个直达按钮
(直接开 `:8793/station`, 不经过索引、不内嵌), 并在工具提示里写明两者的区别。
查历史时按 git 注释里的改名记录找, 不要按用户嘴里的旧名字 grep 按钮文本(那个字符串早就不在代码里了)。

## 推论(同类坑)
- 任何"静默 exit 0 + 无日志"的 GUI/常驻启动, 第一嫌疑是**资源锁被占**(端口/文件锁), 不是代码坏。
- 用 `os._exit` 收尾的程序, **崩溃前的 print 都会丢** ⇒ 排查时先把它那几条判断打印改成写文件,
  或临时用 `python -u` / 重定向并在 exit 前手动 `flush`。
- 改端口这类修复**要重启 GUI 才生效**; 用户正在看的时候不得自行重启。
- "启动成功 + 运行中消失"与"启动就 exit 0"是两码事: 前者的证据在 `/tmp/*.log` 尾部和 `closeEvent_stack.log`,
  后者的证据在端口/锁。别拿同一套办法套两次。

## 姊妹坑: 外部窗口「出没出来」也别只认页面标题
同一个毛病换个方向再犯一次: 控制台点「打开 AR 页面」→ 窗口真的弹出去了, 但判据拿固定字符串匹配 `wmctrl`
标题(只认「TCP 轨迹」「AR/VR」), 页面 `<title>` 改成「Z-MAX AR3D r95 · …」后一个标记都不命中
⇒ 报「浏览器没开新窗口」并再 spawn 两遍。定式(标记集合 + 连接数二级判据 + 真浏览器验收):
`references/ar-window-presence-check.md`。一句话规则: **判据要找“稳定语义标记 + 第二路证据”, 不绑单一字符串。**

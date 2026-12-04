# 面板缩不小 / 分隔条拖不动 —— 定位与修法

用户口述通常是「主参数边框无法缩小」「横向拖不动了」「拖到这里就停」。**不要先怀疑内容页**, 先量下限。

## 判据顺序 (最常见在前)
1. **容器上写的硬下限** — 面板容器 (dock / 侧栏 QWidget) 上 `setMinimumWidth(N)` 被当成"内容最小宽 + 边距",
   QSplitter 永远拖不过它。主参数右栏即此例 (`ModelTreeDock.setMinimumWidth(580)`);
   而里面那一页整页在 `QScrollArea(widgetResizable)` 里, 实测压到 220 只出横向滚动条、内容不裁。
2. **同一控件 min==max** — `setMinimumHeight(x)` + `setMaximumHeight(x)` (或固定高) 让手柄没有行程,
   表现是"完全拖不动"而不是"拖到某处停" (底部日志区踩过)。
3. **两侧下限之和 ≥ 可用宽** — 画布最小 320 + 右栏下限, 两端顶死 = 看着没反应。降一端的下限即可。
4. **长标签没有 wordWrap** — 未开 wordWrap 的富文本 QLabel 把 minimumSizeHint 撑到几千 px;
   这类要 `setWordWrap(True)` / `setMinimumWidth(0)` / 交给外层滚动, 调 splitter 没用。

## 先量, 不猜 (离屏探针: 不弹窗, 不碰用户在跑的窗口)
```python
import os, types; os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtWidgets import QApplication, QSplitter, QWidget
app = QApplication([])
stub = types.SimpleNamespace(_log=lambda *a, **k: None, canvas=None)   # 需要 module 的控件给桩
w = Widget(stub)
print("minW=%d minHint=%d hint=%d" % (w.minimumWidth(), w.minimumSizeHint().width(), w.sizeHint().width()))
sp = QSplitter(); sp.addWidget(QWidget()); sp.addWidget(w); sp.resize(1200, 700); sp.show(); app.processEvents()
for t in (700, 500, 400, 300, 260, 240, 200):
    sp.setSizes([1200 - t, t]); app.processEvents(); print(t, "->", w.width())
```
读法: `minimumWidth` = 代码写死的; `minimumSizeHint` = 布局真正能压到的; QSplitter 取二者较大者。
只改 `setMinimumWidth` 但 children 的 minHint 更大, 照样拖不动 —— 两边都要看。

## 下限取多少
- 先算头部一行 (下拉 + 2 个按钮) 需要多少, 通常 **~240px** 就够; 内容再窄靠横向滚动条。
- **不要调到"刚好够当前窗口"**。调大一次 (>260, 配合画布最小 320) 就会再次把分隔条顶死,
  下一个会话又收到同一条抱怨。
- 改动处写一句为什么 (如 `⚠️ 别再往回调大: …`), 否则下次"为了四元数一行四个数"又会把它加回去。

## 改完的验收 (缺一不算完)
- 每个页签在目标宽度下 `setCurrentIndex` 走一遍并抓异常; 窄宽下不许裁内容 (表格/长标签自带横向滚动)。
- 给用户的证据是探针原话: `想给 240 ⇒ 实际 240`, 再补一条"200/160 停在 240"的下限证据。
- 改的是在跑进程的 .py ⇒ **不重启不生效**; 运行纪律: 只可停不可自起, 重启等用户点名。

## 判据漂移 ≠ 回归
老的 GUI 判据常按节点 id 取参数 (如 `n_calib_mani`), 画布 id 迁移成 `VEH.x.y` 后判据直接 StopIteration。
报失败时先说清"这是判据漂移, 与本次改动无关", 并把判据改成按画布真实 id 查, 别让它一直坏着。

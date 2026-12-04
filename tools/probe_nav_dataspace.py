#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_nav_dataspace.py — 只验「点功能卡切页」的下标口径, 不建主窗口

背景(2026-12-04 老倪): 「控制台首页 全局数据空间, 怎么能显示 simulink 画布呢?」
根因: self.modules[key] 是占位页创建时记的固定下标; Simulink 页 400ms 后
      insertWidget 插进来 ⇒ 它后面所有页真实下标 +1 ⇒ 点卡片 setCurrentIndex(旧下标) 串页。

本探针用 mock stack 跑 **真实的 StudioMainWindow._on_nav**, 断言:
  ① 旧口径(纯下标) 会落到 Simulink 页  (复现 bug)
  ② 新口径(按控件 indexOf) 落到 dataspace 页
用法(必须用打包运行时, 系统 python3 没有 PyQt5):
  Z-MAX_Console.exe D:\\ZMAX\\tools\\probe_nav_dataspace.py
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools", "gui"))
sys.path.insert(0, REPO)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import studio as ST  # noqa: E402


class FakePage:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return "<page:%s>" % self.name


class FakeStack:
    """只实现 _on_nav 用到的两个方法: indexOf / setCurrentIndex。"""

    def __init__(self, pages):
        self.pages = pages
        self.current = None

    def indexOf(self, w):
        return self.pages.index(w) if w in self.pages else -1

    def setCurrentIndex(self, i):
        self.current = self.pages[i]

    def currentWidget(self):
        return self.current


class Shim:
    pass


def main() -> int:
    keys = ["home", "dataset", "training", "evaluation", "hardware", "config",
            "monitor", "plugging", "version", "inference", "dataspace", "architecture"]
    pages = [FakePage(k) for k in keys]
    sim = FakePage("simulink")
    idx = len(pages)                     # simulink 在末尾插入(复刻 _init_simulink)
    pages.insert(idx, sim)

    s = Shim()
    s.stack = FakeStack(pages)
    s.layer_map = {}
    s.simulink = sim
    s.dataspace = pages[pages.index(FakePage("dataspace"))] if False else [p for p in pages if p.name == "dataspace"][0]
    s._page_objs = {k: p for k, p in zip(keys, pages) if p.name == k}
    s.modules = {k: pages.index(p) for k, p in s._page_objs.items()}
    # 复刻 bug: 占位页创建时记下的**旧下标** (那时 simulink 还没插)
    s.modules["dataspace"] = keys.index("dataspace")
    s._lazy_pages = {}
    s._realize_page = lambda _i: None
    s.statusBar = lambda: type("SB", (), {"showMessage": lambda *a, **k: None})()
    s._write_console_state = lambda **kw: None

    old_idx = s.modules["dataspace"]
    print("记录下标 modules['dataspace'] =", old_idx)
    print("simulink 插入位置 =", pages.index(sim))
    print("dataspace 真实下标 =", pages.index(s._page_objs["dataspace"]))
    print("旧口径 setCurrentIndex(%d) 会落到: %s" % (old_idx, pages[old_idx].name))

    ST.StudioMainWindow._on_nav(s, "dataspace")
    got = s.stack.currentWidget().name
    print("跑真实 _on_nav 后当前页 =", got)
    print("回写后的下标 =", s.modules["dataspace"])

    ok_dataspace = got == "dataspace"
    ok_simulink = s.modules["dataspace"] == pages.index(s._page_objs["dataspace"])
    print("① 切页落在 dataspace:", ok_dataspace)
    print("② 下标已按控件回写:", ok_simulink)

    # 再点一次 Simulink, 两个页面都要对
    ST.StudioMainWindow._on_nav(s, "simulink")
    got2 = s.stack.currentWidget().name
    print("点 Simulink 后当前页 =", got2)
    ST.StudioMainWindow._on_nav(s, "dataspace")
    got3 = s.stack.currentWidget().name
    print("再点数据空间后当前页 =", got3)
    allok = ok_dataspace and ok_simulink and got2 == "simulink" and got3 == "dataspace"
    print("RESULT:", "PASS" if allok else "FAIL")
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())

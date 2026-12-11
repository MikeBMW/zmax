# 站内帮助文档 + 实拍配图 + 导出 PDF（可复制配方）

场景：8888 space 的某个页面上要加「帮助」抽屉，文档里每个界面配一张**真渲染**的图，并能一键导出 A4 PDF。
本文件是 `space-blueprint-pages` 的深度补充，规则摘要已写在 SKILL.md 的「站内帮助文档 + 实拍配图 + 导出 PDF」节。

## 1. 页面侧：四个 URL 模式

一个页面模块同时承担「人看的界面」和「出图/出 PDF 的渲染源」，靠 query 切换：

| 参数 | 作用 | 实现要点 |
|---|---|---|
| `?help=1` | 打开帮助抽屉 | `helpOpen(true)` |
| `?pane=ov\|ctl\|flw\|cfg` | 打开时直接切到某界面 | 导航点击收敛成 `goPane(p)`，参数里 setTimeout 60ms 再调 |
| `?demo=<步>` | 场景 seek 到第 n 步再截图 | 场景页暴露 `__S.seekStep(n)`；先 `play(false,1)` 把倍速压到 ×1 |
| `?figure=1` | 出图模式 | 免登录 `enter('operator')` + `body.figure` 隐藏外壳 |
| `?print=1` | 只渲染文档 | `body.print` + `html.printing` + 直接 `helpOpen(true)`，`#login/#app` 隐藏 |

免登录要先把登录逻辑抽成 `function enter(u)`，`#lg.onclick` 与 figure 模式共用它 —— 否则出图模式停在登录门禁上。

场景页加的 seek 钩子（按 step 找最近的关键帧下标，而不是按下标猜）：

```js
seekStep(step){ let n=0; SIDES.forEach(sd=>{ const kf=sd.kf; if(!kf) return; let i=0;
  while(i<kf.length-1 && kf[i].step<step) i++;
  sd.k=i; sd.t=0; sd.done=false; setMods(sd,i,0,null); n++; });
  draw(); return n; }
```

## 2. 出图模式 CSS（外壳隐藏 + 网格行重置）

```css
body.figure header,body.figure footer,body.figure nav,body.figure aside{display:none!important}
body.figure #app{grid-template-rows:1fr!important}      /* 关键: 否则 main 落进 54px 的 header 行 */
body.figure .body{grid-template-columns:1fr!important;grid-template-rows:1fr!important}
body.figure .pane{padding:16px 18px}
body.figure #ageRow{display:none}                        /* 帧龄这类实时量不进文档 */
```

同理，只要页面上有「实时读数」字段（帧龄、连接状态、鼠标坐标），出图模式一律隐藏 —— 截图里的 `17.46s` 会被当成故障数字写进文档。

## 3. 打印样式全段

```css
@page{size:A4;margin:13mm 11mm}
html.printing{background:#fff!important}                 /* 深色主题写在 html 上, 这条必须有 */
@media print{html,body{background:#fff!important}}

body.print,body.print html{height:auto!important;overflow:visible!important}
body.print header,body.print footer,body.print nav,body.print aside,
body.print #login,body.print #app,body.print #dlg{display:none!important}
body.print #help{position:static!important;display:block!important;background:#fff!important;
  padding:0!important;inset:auto!important;overflow:visible!important;height:auto!important}
body.print #help .doc{width:100%!important;max-width:none!important;border:0!important;
  border-radius:0!important;box-shadow:none!important;background:#fff!important;
  display:block!important;overflow:visible!important;height:auto!important}   /* overflow:hidden 会阻断分页 */
body.print #help .body{display:block!important;overflow:visible!important;height:auto!important}
body.print #help .toc,body.print #help .h{display:none!important}
body.print #help .ct{overflow:visible!important;padding:0!important}

body.print #help .ct h2{color:#0b5f70!important;break-after:avoid}
body.print #help .ct h2:not(:first-child){margin-top:18px!important;padding-top:12px!important;
  border-top:1px solid #dde3e7!important}                 /* 别 break-before:page 逐节强制换页, 页面会空一半 */
body.print #help table.hp,body.print #help figure.fig,
body.print #help svg.dia,body.print #help .callout{break-inside:avoid}

body.print #help p,body.print #help li{color:#1f2a33!important}
body.print #help table.hp th,body.print #help table.hp td{border-color:#c8d0d6!important;color:#111!important}
body.print #help table.hp th{background:#eef2f5!important;color:#333!important}
body.print #help code{background:#f2f5f7!important;color:#b45309!important}
body.print #help .callout{background:#f4f8fa!important;color:#1f3a44!important;border-color:#0b6b7f!important}
body.print #help .callout.warn{background:#fdf8ea!important;color:#5b4410!important;border-color:#a17a12!important}
```

首页标题块（只在打印时显示，带导出时间，让用户一眼看出这是哪一版）：

```html
<div class="pdfttl">
  <div class="t1">Z100FD 摆盘工位 HMI · 操作与功能说明</div>
  <div class="t2">适用界面：… · 服务地址 http://127.0.0.1:8888/space/<p> · 导出时间 <b id="pdfDate">—</b></div>
</div>
```

## 4. 生成器脚本（tools/space_tray_hmi_pdf.py 的骨架）

```python
FIGS = {  # name: (query, w, h)
  "ov":  ("figure=1&pane=ov&demo=150", 1560, 880),
  "ctl": ("figure=1&pane=ctl", 1560, 880),
}

def _chrome_common():
    return ["/snap/bin/chromium", "--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
            "--hide-scrollbars", "--force-device-scale-factor=1",
            "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",  # WebGL 在无头里靠它
            "--disable-features=Translate,MediaRouter", "--no-first-run",
            "--user-data-dir=" + os.path.join(DATA, "profile")]

# 配图
_run(_chrome_common() + [f"--window-size={w},{h}",
     "--run-all-compositor-stages-before-draw", "--virtual-time-budget=25000",
     f"--screenshot={dst}", f"{BASE}/space/<p>?v=fig&{q}"])

# PDF
_run(_chrome_common() + ["--run-all-compositor-stages-before-draw",
     "--virtual-time-budget=12000", "--no-pdf-header-footer",
     f"--print-to-pdf={PDF}", f"{BASE}/space/<p>?v=pdf&print=1"])
```

要点：

- 输出落 `zmax_data/<组>/`（fig/*.png + help.pdf），生成器按页面源码 mtime 判缓存：源改了自动重生，热请求 0s。
- **面板类配图要裁白边**：整块窗口截图下半截是空背景，PDF 里就是一大片死黑。用 PIL 从右下角取背景色，从底/右往里扫最近一条非背景行/列，裁剪后 +10px padding：

```python
def _trim(path, pad=10):
    im = Image.open(path).convert("RGB"); w,h = im.size
    bg = im.getpixel((w-4,h-4)); px = im.load()
    row_bg = lambda y: all(_close(px[x,y],bg) for x in range(0,w,max(1,w//120)))
    col_bg = lambda x: all(_close(px[x,y],bg) for y in range(0,h,max(1,h//120)))
    y2 = h
    while y2 > 40 and row_bg(y2-1): y2 -= 1
    x2 = w
    while x2 > 40 and col_bg(x2-1): x2 -= 1
    if y2 < h or x2 < w: im.crop((0,0,min(w,x2+pad),min(h,y2+pad))).save(path)
```

- 3D 场景那张**不要裁**（保留叠加读数与右侧面板，说明力更强），只裁纯面板图。
- 截完先看尺寸：面板图裁完仍有 1400×300 这类细长比例是正常的（内容就两行表），别以为截空了。

## 5. 服务端两条路由

```python
if p.startswith("/space/<p>/fig/") or p == "/space/<p>/help.pdf":
    import space_<p>_pdf as PDFGEN
    if p.endswith(".pdf"):
        info = PDFGEN.ensure_pdf(); path, ctype, dl = info["path"], "application/pdf", \
            'attachment; filename="<Name>_help.pdf"'
    else:
        name = p.rsplit("/",1)[-1].replace(".png","")
        if name not in PDFGEN.FIGS: return self._send(404, "fig not found", "text/plain; charset=utf-8")
        info = PDFGEN.ensure_figures(); got = info.get(name) or {}
        path, ctype, dl = got.get("path"), "image/png", None
    with open(path, "rb") as fh: data = fh.read()
    # 200 + Content-Type + Content-Length + (dl) + Cache-Control: no-store
```

生成器内部自己判缓存；路由不重复判断，冷请求阻塞 ~15s 是可接受的（页面按钮点下去本来就要等文件）。

## 6. 验收（每次改完都跑）

1. 四张图 + PDF 全 200：`for u in fig/ov.png fig/ctl.png … help.pdf; do curl -s -o /tmp/x -w "$u %{http_code} %{size_download}\n" …/$u; done`
2. 页面里图真的解码了：`browser_console` 读 `img.naturalWidth/naturalHeight`（1560/880 这种），`0` 就是路由 404 拿到 HTML。
3. PDF 页数：`pdfinfo help.pdf | grep Pages`（每节一段 + 图，通常 4~6 页；只 1 页说明 `overflow:hidden` 没去掉）。
4. 逐页目检：`pdftoppm -r 55~150 -png help.pdf /tmp/hp` 再 `vision_analyze` 每页看三件事 —— 有没有黑底穿过、图是不是碎图标、表格有没有被页边裁掉。
5. 下载头：`curl -s -D - -o /tmp/h.pdf …/help.pdf | head -7` 要看到 `Content-Type: application/pdf` + `Content-Disposition: attachment` + `no-store`。

## 7. 排版取舍

- 图注写「图 N · 这个界面实际画面 + 图里能看到什么 + 图中处于什么状态（播放到 step 150、tray 已叠 2 层）」—— 只说「界面截图」等于没写。
- 深色截图直接贴白纸是可行的（图本身是产品形态），但**纯图表的浅色文字在白纸上必然消失**，所以图表垫深底。
- 柱状图/关系图的字号按「目标宽度 ≈ 180mm」反推：viewBox 宽 700、字号 11~15 时缩到 A4 正文宽约 0.74 倍，最小的 10px 注记就成了 7.4px —— 再小就别放图里，挪到图注。

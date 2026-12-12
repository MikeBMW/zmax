# 操作端画面取证 (他说「看不见」而我这边正常)

同一份代码、同一个 URL: 我导出 PNG 里四只方盘各 12 件绿色拉环成排, 他屏幕上就是空盘。
这类分歧**不要靠对话猜、也不要连改三轮几何** —— 页面里常备下面三件装置, 一轮就能定责。

## 1) 构建戳: 由服务端按源码 mtime 注入

页面模板里只写占位符, 出页时替换:

```python
# space_server.py 的页面分支
try:
    import space_tray_scene_page as _TS
    import os as _os, time as _time          # 🔴 必须起别名, 见下面的坑
    src = getattr(_TS, "__file__", "")
    stamp = _time.strftime("%Y-%m-%dT%H:%M:%S",
                           _time.localtime(_os.path.getmtime(src))) if src and _os.path.exists(src) else "?"
    html = _TS.page_bytes().decode("utf-8").replace("__BUILD__", stamp + " (部署)")
    return self._send(200, html, "text/html; charset=utf-8")
except Exception as e:
    ...
```

- 页面底栏 `拖动=旋转 … · build __BUILD__` 常显; `Cache-Control: no-store` 已在 `_send()` 里。
- **不要手写 `const BUILD='2026-…'`**: 改一次代码忘改一次, 戳会漂到比真实部署更晚, 反而让你误判「他拿的是新版」。按 mtime 注入则永远等于部署时刻。
- 🔴 **坑: `do_GET` 里 `os`/`time` 常被局部变量遮蔽**(`os = ...` / `time = ...` 在某个分支里赋过值), 直接 `os.path.getmtime` 报
  `cannot access local variable 'os' where it is not associated with a value`, 页面直接 500。用 `import os as _os, time as _time`。

## 2) 常驻件数看板 (面板里一行, 700ms 刷新)

```js
const CART_TRAYS={x:1300.0, ys:[-50.0,550.0], hx:300, hy:220};   // 载具足迹(世界)
function modCounts(){
  const out={panR:0,panL:0,trayR:0,trayL:0,hidden:0,total:0};
  scene.traverse(o=>{
    if(!(o.isGroup && o.children.length===4 && o.children.every(x=>x.isMesh))) return;
    out.total++; if(!o.visible){ out.hidden++; return; }
    const v=o.getWorldPosition(o.position.clone());        // 🔴 世界坐标
    /* 方盘区 → panR/panL; 桌面料盘区 → trayR/trayL */
  });
  return out;
}
setInterval(()=>{ id('cnt').textContent='件数: 桌面方盘 R'+c.panR+'/L'+c.panL+' (共48) · 桌面料盘 …  · 已清空/隐藏 '+c.hidden+' · 场景总件 '+c.total; }, 700);
```

标签写**「桌面方盘 / 桌面料盘 / 已清空·隐藏 / 场景总件」** —— 「料盘 R0/L0」不带限定词时, 车上那两只盘的件到底算不算会让他误读。

判读表:

| 看板 | 画面 | 结论 |
|---|---|---|
| 方盘 24/24、隐藏 0 | 空 | 渲染问题(遮挡/透明度/视角)⇒ 读他上报的图 |
| 方盘 0/0、料盘 24/24 | 空方盘是正常的 | 上一轮摆盘已经把件搬进料盘了; 先给件数账再解释 |
| 方盘 0/0、隐藏 432 | 空 | 某步把件 `visible=false` 了(清空/下车), 查操作顺序 |
| 根本没有这一行 | — | 他拿的是旧页面 ⇒ 让他硬刷后读构建戳 |

## 3) 「📤 上报画面」: 把操作端那一帧送到服务端

页面按钮:

```js
document.getElementById('bShot').onclick=function(){
  const url=renderer.domElement.toDataURL('image/png');
  fetch('/space/tray/scene/shot',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({png:url, build:BUILD, view:currentView,
      cnt:document.getElementById('cnt').innerText, stat:statEl.textContent,
      play:PLAY.on, k:PLAY.k, ua:navigator.userAgent, wh:[innerWidth,innerHeight], dpr:devicePixelRatio})})
   .then(r=>r.json()).then(j=>{ statEl.textContent = j.ok ? ('画面已上报: '+j.path) : ('上报失败: '+j.err); });
};
```

服务端 (`space_server.py` 原本只有 `do_GET`, 加一个 `do_POST`):

```python
def do_POST(self):
    if urlparse(self.path).path != "/space/tray/scene/shot":
        return self._send(404, "404", "text/plain")
    n = int(self.headers.get("Content-Length") or 0)
    j = json.loads(self.rfile.read(max(0, min(n, 40*1024*1024))).decode("utf-8"))
    data = base64.b64decode((j.get("png") or "").split(",", 1)[-1])
    if not data.startswith(b"\x89PNG"):                       # 只收真 PNG
        return self._send(400, json.dumps({"ok": False, "err": "not png"}), "application/json")
    d = os.path.join(REPO, "zmax_data", "screenshots"); os.makedirs(d, exist_ok=True)
    fp = os.path.join(d, "tray_scene_%s.png" % time.strftime("%Y%m%d_%H%M%S"))
    open(fp, "wb").write(data)
    json.dump({k: v for k, v in j.items() if k != "png"} | {"png": fp, "bytes": len(data)},
              open(fp.replace(".png", ".json"), "w"), ensure_ascii=False, indent=1)
    return self._send(200, json.dumps({"ok": True, "path": fp}), "application/json")
```

- 验收: 自己先点一次, `ls -t zmax_data/screenshots/` 看 PNG(bytes ~300KB) + sidecar JSON 里 `build/cnt/wh` 齐。
- 好处: 他不用截图发我, 我读到的就是他屏幕上那块 canvas(含遮挡、视角、播放步号), 不会再出现「你说的和我看的不是一回事」。

## 4) 像素级对比: 证明「件还在画面上」

同一场景导两张 PNG(点按钮前 / 播放中), 裁同一区域数绿色像素占比:

```python
from PIL import Image
box=(980,340,1760,900)                       # 方盘区(按 2560 宽的导出图取)
for f in (base, mid):
    im=Image.open(f).convert('RGB').crop(box)
    g=sum(1 for r,gg,b in im.getdata() if gg>110 and gg>r+40 and gg>b+40)
    print(f, '%.2f%%' % (100*g/(im.width*im.height)))
```

基线 0.70% → 播放中 0.55%(少一件被取走)即证明件仍在画; 掉到 ~0 才是真没了。**先给这两个数, 再谈是不是他那边旧页面** —— 比一句「我这边看着有」有说服力。

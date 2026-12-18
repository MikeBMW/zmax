# space/<物> 三视图页：骨架、路由、真源表

用户反复用的形状：`在 8888 space 路径下，给 <零件> 画一个三视图（+ 轴测）`，后面跟着「跟那个页面里的 X 一样」「要能右键复制图片」「要坐标系」。
一次会话里会连开 4~8 页，所以**骨架稳定、只换 SPEC 与几何**是效率关键。

## 1. 一页的构成

```
tools/space_<物>_page.py     # SPEC = {…}; <X>_HTML = r"""…"""  (自包含, 无 CDN)
tools/space_tray_server.py   # 路由 + /space/<物>.json
/tmp/start_space_tray.sh     # pidfile /tmp/space_tray.pid, 端口 8888
```

服务侧两个分支（放在 `/healthz` **之前**）：

```python
if p in ("/space/pan", "/space/pan.html", "/pan"):
    try:
        import space_pan_page as _PN
        return self._send(200, _PN.PAN_HTML)
    except Exception as e:
        return self._send(500, "pan page: %s" % e, "text/plain")
if p in ("/space/pan.json", "/space/api/pan"):
    _map = {"L": "L", "W": "W", "H": "H", "wall": "wall", "floor": "floor"}   # 短名 → SPEC 长键
    sp = dict(_PN.SPEC)
    for qk, sk in _map.items():
        if qk in qs:
            try: sp[sk] = float(qs[qk][0])
            except ValueError: pass
    return self._send(200, json.dumps(sp, ensure_ascii=False), "application/json; charset=utf-8")
```

- 页面字符串在 Python 里 ⇒ **改页面/改 SPEC 都要重启服务**（不是 Ctrl+F5 就行）。
- 重启后三件回读：新页 200 且 bytes 与模块里字符串等长 · `/space/x.json` 能被 `json.tool` 解析 · 其余已交付页仍 200。
- 🔴 直接拿 SPEC 长键循环 `if k in qs` 会在短名对不上时抛 `KeyError`，而端点照样返回 200、body 是异常文本 ⇒ 页面正常、接口是废的。
  判据永远是「json 能解析且键齐全」，不是状态码。

## 2. 页面骨架（每页复制同一套）

- CSS 变量打头（`--bg/--ln/--tx/--dim/--cy/--or/--ax` + 本零件色），四面板 `grid-template-columns:1fr 1fr; grid-template-rows:…`。
- 每个面板：`<canvas id="cFr">` + `<img id="iFr" class="shot">`；`.shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none}`。
- `setup(id)`：按 `getBoundingClientRect()` × dpr 设 `canvas.width/height`，`setTransform(dpr,0,0,dpr,0,0)`，返回 `{g,w,h}`。
- `bind(id, fn)`：`ResizeObserver` + `requestAnimationFrame` + `setTimeout(run,120)` + `setTimeout(run,500)`，且 `w>20&&h>20` 才画（首帧行高未定会画成 0×0）。
- `publish(id)`：`im.src = cv.toDataURL('image/png')`；`im.style.display='block'`；`cv.style.visibility='hidden'`。
  **这是「右键 → 复制图片」能用的唯一做法**，canvas 的右键菜单里没有这一项。
- `composite()`：把 N 个 canvas 拼成一张（标题条 + 2×N 网格），`toBlob → navigator.clipboard.write([new ClipboardItem({'image/png':b})])`，
  失败 `window.open` 一个只含该图的窗口；按钮文案先 `✅ 已复制到剪贴板` 再复原。
- 四个 helper 每个文件里各写一份（不引外部）：`arrow(g,x1,y1,x2,y2,s)` · `dimH` · `dimV`（可 `side=-1` 反向） · `rrect`。

## 3. 视图口径（四页统一）

| 面板 | 观察方向 | 横轴 | 竖轴 |
|---|---|---|---|
| 主视 FRONT | 沿 −Y | 长 X | 高 Z |
| 左视 SIDE | 沿 +X | 深 Y | 高 Z |
| 俯视 TOP | 沿 −Z | 长 X | 深 Y（Y 向上） |
| 轴测 ISO | 30° | `P=(x−y)cos30, (x+y)sin30 − z` | |

- 比例：`s = min((w−padL−padR)/横向跨度, (h−padT−padB)/纵向跨度)`；纵向跨度必须把**外露/伸出段**算进去（§14c/§14e）。
- 原点在俯视图左下角，X 右、Y 上；轴线画在**页面留白**上（不压盘面），颜色取所在背景的反色。
- **人体例外**：人画主视 / 侧视 / 背视三面板（俯视只剩一个头顶圆）。人体不用俯视与轴测，面板可排成 1×3 竖长条，
  每个面板 `bodyW ≈ 760~800mm` 定比例；详见 SKILL.md §14g 的比例表。

## 4. 已交付页真源表（照这张表核，不要重新猜）

| 页 | 真源 | 关键值 |
|---|---|---|
| `/space/tray` 左盘 | 8797 `/tray` JS `MOD30` | 模块 149.7×22.58×10，3 排×10 列，gap 15；盘 545(X)×380(Y)×10，30 块 |
| `/space/pan` 4#方盘 | 8797 `/tray` `CARRY.JOBS.box.pan` | 315×230×40，壁 5，内底 4；装载走四参数 `?vertN=12&horizN=4&horizCols=2&orient=V`（12 竖放靠上沿 + 4 横放 2×2 摆满宽）；8 层堆叠 |
| `/space/table` 实验桌 | 8797 `/api/place_cells`：`cell.structure.table` + `cell.structure.floor` | 台面 1600×600×30，台面顶 z=0，地面 z=−750 ⇒ 台高 750；腿 50×50×720/横撑 40×40 为**设计补充** |
| `/space/eeprom` EEPROM 设备 | 用户给的 100×100×50 + OSFP 标准 | 槽口 23×13.6，笼深 72，模块 107.5×22.58×13，插入 72 / 外露 35.5 |
| `/space/gripper` 电动夹爪 | 用户「尺寸范围表」 | 36×40×80，总高 110，夹指 8×12×30，开口 20，≈0.5 kg |
| `/space/operator` 女操作工 | 人体工学比例（无外部真源，属设计值） | H 1600，头高 200，肩 370/腰 230/臀 340，腿根 760，膝 455，踝 75；胸/腰/臀深 210/170/240 |
| `/space/rack` 三层小架子车 | 总高对齐 8797 桌台高 750；台面尺寸由用户给定 | 600×450，三层层板顶面 120/435/750（层距 315），立柱 30×30 / 脚轮 φ75 / 挡边 15 为**设计补充** |
| `/space/switch` 800G 交换机 | 用户给的规格表（Q3400-RA 档） | 438×850×177.8（4U），72×OSFP＝18 列×4 行，节距 24.0，单口 23×13.6；后部 PSU×4 + 风扇×6；`?fill=0` 出空笼口对照（默认满配） |
| `/space/bi` Burn-in 老化机架 | 用户给的结构描述（21 层 × 2 排 × 4 颗 = 168） | 700×560×1600，层距 66、首层 z=160；每层左右各 1 块 300×200 载板（4×Cage）；立柱 40×40×6（含中间两根分隔柱）、风机墙 4 台、脚轮 φ100 为**设计补充**；168 × 20 W ≈ 3.4 kW、满载 150~180 kg |
| `/space/ee4` 4吸盘并列可调间距 | `/space/ee` 原件 OVEH-10-H + 4×VAS-15；歧管条/滑块为设计补充 | 沿光模块长轴排；间距 22–40 可调、默认 35（杯中心 ±p/2, ±3p/2）；150×30×14 长槽歧管条 + 4×(20×24×18) 滑块 M4；总高 105.6；名义吸力 34 N；最小 22 杯净 7 / 滑块隙 2，最大 40 外杯沿 ±67.5（距模块端 74.85 余 7.35）；底部 `cMin`/`cMax` 同屏对比 |

判据：容器/结构件先查场景常量或 `/api/place_cells`；只有用户给了范围表才自己定值，且必须并列「本设计值 / 你给的范围」。

## 4b. 面板网格按件的比例选，不要一律 2×2

| 件形 | 版面 | 备注 |
|---|---|---|
| 常规箱体/盘/设备（长宽比 < 2:1，高不突出） | 2×2：主视 / 左视 / 俯视 / 轴测 | 每格 ~630×340 px |
| 高瘦框架（架子车/机架，高:宽 ≈ 2.3:1） | 三列 `1fr .92fr .92fr`，主视与轴测各跨两行，俯视与左视叠在中列 | 2×2 里主视会被高度卡死、俯视又浪费宽度 |
| 人体 | 1×3 主视 / 侧视 / 背视 | 俯视只剩一个头顶圆 |

- `composite()` 的 `ids` 与 `pos` 必须一一对应（2×2 → `cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+40`）；
  加了面板只补 `ids` 不补 `pos`，拼图上会多出一格空白。
- 层板/端口这类「重复 N 份」的阵列，第 r 行放在 `y0 + r*(ph+gap)`、`gap=(usable−rows*ph)/(rows−1)`，
  `usable = bh − topBand − botBand`；写死 gap 后换一个机身高度就会出现底部大片空白或铭牌压住最后一排。
- 框内的铭牌/气流说明一律挪到面板外（`h-9`）；层板画到接近下沿时，框内文字必然压住最后一排。

## 5. 验收（每页都跑，不靠“看着差不多”）

1. `curl -s -o /dev/null -w '%{http_code}'` 全部已交付页 200；`curl /space/x.json | python3 -m json.tool` 通过。
2. `browser_navigate` + `browser_vision` 一次看四面板：非空 · 标注不压标题 · 外露段不被面板裁 · 坐标系 O/X/Y 可见 · 编号完整。
3. 右键复制：控制台读 `im.naturalWidth>0 && im.style.display==='block'`。
4. 点一次「📋 复制整图」，按钮文案变 `✅ 已复制到剪贴板`（或弹窗出现）。
5. 改完尺寸只动 SPEC/默认值，别重排版面——重排会连带把 §14e 那三条标注避让再撞一遍。
6. **阵列类（端口/槽位/层板）先用 DOM/JS 算数字，再看截图**：在 `browser_console` 里按页面同一套 `pad/s` 重算
   `{s,bh,ph,gap,rowY[],bottomOfLast,chassisBottom}`；截图缩放后目测的行位置不可信（同一版会被同时判成“铺满了”和“底部大空白”）。
   判据是首行到面板顶、末行到面板底的余量都在 10~30 px 且相近。

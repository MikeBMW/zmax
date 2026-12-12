# 碰撞判定口径 + 页面实时取证（摆盘/上料 3D 页）

## 1. 碰撞报警的三类误报 —— 必须在判定里处理掉，否则"永久急停"

判据：250ms 一次、OBB 4 轴 SAT、0.6mm 公差、只查件-件（臂不在模型里）。
下面三类如果不豁免/修复，页面会每 250ms 重报一次，ESTOP 永不解除，用户看到的就是"又卡住了"（所有按钮被急停 gate 挡掉）。

1. **在途件（被吸盘抱着）豁免碰撞**
   件在搬运途中掠过盘里静止的件是合法的——夹爪本身不在碰撞模型里。每帧维护一个 `CARRY: Set<mesh>`，`checkCollisions` 里 `if(CARRY.has(a)||CARRY.has(b)) continue;`。
   每帧只在**帧起点清一次**（用帧序号 `PLAY.frame`），不能在每次 `placeMods` 调用里清——双臂各调一次，第二只臂会把第一只的豁免冲掉。

2. **沉到支撑面以下的件要"抬出来"，那不是上升**
   放置目标 z 比盘面低（盘面 31 / 料盘面 15 差几 mm 就会发生）时，件穿进盘里 → 与盘内件重合 → 报警。
   重力约束"只许下降"会让它永远出不来。规则：`if(sup!==null && z < sup-0.5) z = sup;`（修复穿模，不是运动）。

3. **只查自由件**：静止件之间、在途件与静止件之间都不该报警；真重叠（两个静止件）才报警。

## 2. 全局重力约束（用户硬要求：脱离吸盘后不许横向、只能下降）

```js
// 释放时锚定，之后 x/y 锁死；z 只减不增；无支撑就竖直下落，落到支撑面即停
m.userData._rel = {x:p[0], y:p[1], z:p[2]};
setInterval(function(){
  const dt = ...;
  let x=r.x, y=r.y, z=Math.min(p[2], r.z);
  const sup = supportZAt(x, y, z);
  if(sup!==null && z > sup+0.4) z = Math.max(sup, z - Math.max(30, 900*dt));  // 限速自由落体
  if(sup!==null && z < sup-0.5) z = sup;                                       // 穿模修复
  if(sup!==null && z <= sup+0.6){ z = sup; r.z = sup; }
}, 50);
```

`supportZAt(x,y,curZ)` = 足迹包含 (x,y) 且顶面 ≤ curZ+0.6 的最高面（料盘面 `w.z+10`、方盘底 `w.z+H/2-mh/2-4`）；候选高度必须 ≤ 当前 z，否则会把件"吸"上去。

**被吸盘重新接管时清 `_rel`**，否则抬不起来。

### 症状 → 病灶映射

| 用户描述 | 真实病灶 |
|---|---|
| "本应放 r1 的件放下后自己飞到 r3" | 已放完的件**每帧**被按槽位号重写坐标，槽位号在换盘/重排后与臂实际放的位置差一格 ⇒ 被横向拽到另一行。放完即冻结，别重算。 |
| "件丢了 / 少 1 件" | 看板按槽位吸附计数，吸附差一格就漏计。改按**足迹分桶**（`|dx|≤282, |dy|≤198, p.z+2 ≤ z ≤ p.z+30`），且方盘/料盘/架子车/隐藏/其他 各一桶，和必须等于总件。 |
| "又卡住了" | 先看碰撞报警：ESTOP 把所有按钮挡了。急停横幅里必须带「↺ 解除急停」按钮，别让用户自己去找第 20 个按钮。 |

## 3. 页面实时取证：心跳 beacon（不用猜用户屏幕上是什么）

用户说"卡住了/碰撞了"时，别靠猜，让页面每 3s 回传现场。

页面侧（用 `Image()` 发 GET 免 CORS/预检）：
```js
setInterval(function(){
  var d = encodeURIComponent(JSON.stringify({build:BUILD, stat:statEl.textContent,
    cnt:document.getElementById('cnt').innerText, play:PLAY.on, estop:ESTOP,
    alarm:alarmEl.textContent, err:window.__ERR||''}));
  (new Image()).src = '/space/tray/scene/beat?d=' + d;
}, 3000);
```

服务端（`space_server.py` `do_GET`）：`?d=` 有值 → 解析后 append 进模块级 `_BEATS`（只留最后 40 条）、落盘 `zmax_data/tray_scene_beats.json`、返回 `{ok:1}`；无 `d` → 返回 `{n, last}`。
读回来：`curl -s 'http://127.0.0.1:8888/space/tray/scene/beat' | head -c 400`。

`bShot`（上报画面）的 payload 也要带 `alarm`/`estop`/`nstep`——截图只有 3D 画布，报警原文只在 DOM 里。

**读数字前先等一拍**：`refreshCnt` 是 700ms 计时间隔，刚播完立刻读会看到少 1~2 件（下一 tick 就对了）。要判定真实件数，直接按足迹数 `modMeshes()`（我实测过 30/30 是对的就别再信看板）。

## 4. 改 `space_server.py` 路由的坑

`do_GET` 是个巨型方法，里面**别处已经有一个名为 `time` 的局部变量**。新加的分支里写 `time.strftime(...)` 会变成 `UnboundLocalError: cannot access local variable 'time'`，表现为**连接被掐断、`curl` 返回 `code=000`（连 5xx 都没有）**，日志在 `/var/log/zmax-space-8888.log`（不是 journalctl）。

规则：新分支里调时间用**模块别名** `import time as _clock` → `_clock.strftime(...)`；不要在 `do_GET` 体内新增与既有局部同名的引用。

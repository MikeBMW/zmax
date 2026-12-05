# 用服务端状态驱动页面仿真（不碰用户窗口/不抢焦点）

## 何时用
用户要「左臂在 AR 里 上升 10cm 再下降 往复」，同时要求「不要抢我的光标、我要随时操作屏幕、终端随时能输入」。
点击页面按钮、xdotool 点坐标、`windowactivate` 全部违反这个约束。

## 关键事实
左臂是**纯前端仿真**：`LARM = {off:[0,0.5,0], d:[0,0,0], rpy:[0,0,0], q, freeze}`，
世界点 = `off + R(rpy)·p_right + d/1000`（d 单位 mm）。改 `LARM.d` 后调 `paintLarm()` + `vrKeepCam(()=>{})` 即可，
**不要重取景**（取景会让画面每次跳一下）。现成入口是 `jogLarm(k, sgn)`，但它读 UI 里的步长，不适合服务端精确控制 —— 直接赋 `LARM.d[2]`。

## 三步落地
1. **服务端只存一个值 + 一个序号**（`tools/tcp_ar_server.py`）：
   - `GET /api/larm/cmd` → `{"ok":true,"seq":n,"z":<mm 或 null>}`
   - `POST /api/larm/cmd` body `{"z":100}` 或 `{"reset":true}` ⇒ `seq += 1`
   `z` 用**绝对增量**而不是累加，否则丢一帧就永久错位。
2. **页面自己轮询**（`tools/web/tcp-ar.html`，`jogLarm` 定义之后）：
   ```js
   var lastSeq = -1;
   setInterval(function(){
     fetch('/api/larm/cmd', {cache:'no-store'}).then(r=>r.json()).then(function(j){
       if(!j || !j.ok || j.seq === lastSeq) return;
       lastSeq = j.seq;
       if(j.z == null) return;
       LARM.d[2] = Math.round(Number(j.z)); LARM.show = true;
       paintLarm(); vrKeepCam(function(){});
     }).catch(function(){});
   }, 350);
   ```
3. **终端脚本推轨迹**（`tools/ar_larm_osc.py`）：`0 → +100mm`（10×10mm，1 秒一步）→ 回 `0` → 循环。

## 判据
- `curl :8797/api/larm/cmd` 的 `seq` 在涨、`z` 按 0/10/…/100/90… 往复；
- 页面必须在**改代码后刷新一次**才有轮询（新逻辑不在旧页里），刷新是用户动作，不要替他 reload；
- 全程零 `xdotool`、零窗口激活；真机位姿 `/api/tcp` 应一直不变（证明只动了仿真）。

## 坑
- 页面 `fetch('/api/...')` 是**根路径**，经 `:8788/go/ar3d/` 打开时打到网关根 ⇒ 全 404，看着像"页面不刷新"。
  诊断: `:8788/api/x` 404 而 `:8788/go/<name>/api/x` 200。修法: 网关按 Referer 兜（Referer 含 `/go/<name>` 且路径以 `/api/` 开头 ⇒ 转给该服务）。
- 内嵌 QtWebEngine 开 8788 会整进程 abort（`trap int3 ... libQt5WebEngineCore`），默认走外部 chromium 独立 profile，别用环境变量赌。

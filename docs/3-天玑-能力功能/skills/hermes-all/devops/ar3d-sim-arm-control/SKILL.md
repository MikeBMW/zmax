---
name: ar3d-sim-arm-control
description: Use when 要让 AR3D 页面里的仿真臂跟随/停在指定位置，或页面上的臂自己乱动。
trigger: 左臂乱动 / 右臂不显示 / larm tipz / 8788 go ar3d / 仿真臂跟随真机
---

# AR3D 仿真臂控制通道（看哪页发哪页）

## When to Use

- 要在 AR3D 页面里把仿真臂驱动到位/保持，或让它跟随另一路信号
- 页面上的臂「自己乱动」，但代码里没在发指令
- 改过 ar_cmd.json 之后右臂整个不渲染了

两个通道分开看：左臂 = `larm`（接口 `…/api/larm/cmd`，字段 `tipz`）；右臂仿真 = `ar_cmd.json` 文件。

## 先定端口：用户看的页面才是真源

同一套 AR3D 页面可能同时跑在多个端口/进程上，各自维护 `_LARM` 状态，互不相通。
先问清/确认用户地址栏，再把指令发到**那个地址的路径前缀**：

```
页面 http://127.0.0.1:8788/go/ar3d/  →  指令端点 /go/ar3d/api/larm/cmd
另一实例 http://127.0.0.1:8797/api/larm/cmd ← 发这里页面纹丝不动
```

验证口径：发指令前后读 `seq` 是否增长 + 用户页面的关节角/`tipz` 是否变。
只发不验 = 出现「我这边 seq 一直涨，你看的那页没动」。

## 字段：`z` 会被页面播放态吃掉，`tipz` 才是硬位置

`POST {"z": mm}` 在页面处于播放态（回执 `ack.st = "play:NN"`）时被覆盖，`tipz` 纹丝不动；
`POST {"tipz": mm}` 直接写位置，实测 20→90→45 都精确到位并保持。
跟随/示教类驱动统一用 `tipz`；`{"play": false}` 只能压一拍，随即回到 play，不要依赖它。

## 「臂自己乱动」的三种来源，按顺序排掉

1. **页面播放态**：开关如「🧠 状态空间」拨到开会按 `ar_cmd.json` 的段/插值循环走帧。
   页面说明原文即「拨回关 = 断开并停一切播放」。让用户拨回关，或把 `ar_cmd.json` 换成
   `a == b` 的静止帧（起终相同，播放位移 0）。
2. **渲染服务的抖动**：`ar_scene_render_server.py` 里 `qpos = base + 0.003*sin(ph)` 是 ±3mm 常态抖动，
   启动参数 `--no-jitter` 才关。systemd 要加 drop-in 时**文件名必须排最后**（如 `zzz-no-jitter.conf`），
   否则被后面的 drop-in 覆盖（`ExecStart=` 先清空再重设），`systemctl show -p ExecStart` 和
   `ps -eo args | grep no-jitter` 双向确认真的生效。
3. **真有进程在发指令**：`ps -eo args | grep -E 'ss_mani11|ss_evolve|ss_backend_run|r2l|ar_larm'`。
   没有进程、`seq` 不动，而用户仍说在动 → 不是指令层，回去排 1、2（或他看的是 8802 直播画面）。

判定捷径：只读采样两次（间隔 1–2s）比对 `seq / tipz / ack.tip` 与页面 `window.LARM.q`；
两次数值完全一致就说明服务侧静止，别在代码里瞎改。

## 写 ar_cmd.json 必须保留原 schema

页面渲染右臂要读 `vision / b_raw / mem / cor / gate / cor_r_mm` 等字段；只写 `a/b/kind` 的精简
JSON 会导致**右臂整个不渲染**（用户说「右臂没了」）。做法：拿一份现有文件当模板 `dict(orig)`，
只覆盖 `a/b/t/u/seq/kind`，其余字段原样带过去；`a == b` 保证播放器不跑轨迹。

## 服务端读**两个**文件，`ar_cmd_chain.json` 优先
`tcp_ar_server.py` 同时加载 `ar_cmd.json` 与 `ar_cmd_chain.json`，**chain 非空就按它播放**。
只更新 `ar_cmd.json` 时页面纹丝不动（chain 里还是旧帧），现象和「文件根本没写」完全一样 —— 已经踩过一次：
文件每秒都在刷新、`src=teach_follow` 也对，臂就是不动。
跟随/单帧驱动必须**每拍两个一起写**：`ar_cmd.json` = 单帧 dict；`ar_cmd_chain.json` = `{"n": 1, "frames": [同一个 dict], "src": ...}`；
两者都 `a == b`、`t` 同步刷新，再用文件龄（<1s）自证真的在写，别只看进程还在。

## 示教跟随（真机 → 仿真）的最小链路

```
只读真机位姿: curl http://127.0.0.1:39071/status → status.endInRef[0:6] (x,y,z,rx,ry,rz)
10Hz 原子写 ar_cmd.json (a = b = 当前位姿, 保留模板字段)  → 页面仿真臂跟随
```

- 只读，绝不下发真机动作；`jointVel` 全 0 且 `conn_ts` 新鲜才算链路通。
- 跟随脚本用「位置差 + 定时兜底」决定是否落盘（每 20 帧必写一次），避免静止时无更新。
- 想驱动左臂而不是右臂时，注意左臂走的是 `larm` 通道，右臂走 `ar_cmd` 通道，两者互不影响；
  改一个不要去动另一个的文件。

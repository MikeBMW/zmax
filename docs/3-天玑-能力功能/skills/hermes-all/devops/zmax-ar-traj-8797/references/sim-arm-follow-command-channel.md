# 仿真臂「跟随了但看不见 / 完全不动」的写入通道与必留字段

用外部脚本驱动 AR3D 页面里的仿真臂（示教跟随、回放、状态空间推演）时，**写对文件不等于页面会动**。

## 1. 两份命令文件, `ar_cmd_chain.json` 优先

渲染服务（`tools/tcp_ar_server.py`）同时读两份：

| 文件 | 内容 | 优先级 |
|---|---|---|
| `zmax_data/ss_live/ar_cmd_chain.json` | `{"n": N, "frames": [ {姿态a/b, t, u} … ]}` 逐帧序列 | **高 —— 有它就不看 ar_cmd.json** |
| `zmax_data/ss_live/ar_cmd.json` | 单帧姿态 | 低（chain 缺失/不可解析时才用） |

**症状**: 跟随脚本日志说「已写 10Hz、a==b、src=teach_follow」、文件龄 0.5s，页面一动不动。
根因是 chain 里还躺着一帧旧姿态（早先测试或旧跟随写的），服务每拍都按那一帧渲染。

**定式**: 两侧同拍写 —— `ar_cmd.json` = 当前姿态；`ar_cmd_chain.json` = `{"n":1,"frames":[当前姿态],"src":"<来源>"}`，
`a == b`（起终相同）避免页面把它当轨迹自己播一遍。

## 2. 单帧 JSON 必须保留**全部字段**, 少一个页面就不画臂

页面按固定 schema 取字段，缺键直接跳过渲染（不报错，只是静默不画）：
`kind`(move/hold) 、`a` / `b`(6 维位姿) 、`b_raw` 、`t` / `t_str` 、`u` 、
`vision` 、`mem` 、`cor` 、`gate` 、`cor_r_mm` —— 合计 26 个键左右。
只写 `{"a":…,"b":…,"kind":"hold"}` 的最小版本，实测页面「右臂消失」。

写法：读现有文件当模板，只覆盖 `a/b/t/u`，其余原样写回；不要自己新建 dict。

## 3. 取证顺序（别先改渲染代码）

```bash
python3 -c "import json,time;d=json.load(open('zmax_data/ss_live/ar_cmd_chain.json'));
print('n',d['n'],'a',[round(x,4) for x in d['frames'][0]['a']],'\u9f84 %.1fs'%(time.time()-d['t']))"
```

1. chain 的 `n` / 帧龄 / `a` 是否等于真机当前位姿；
2. 页面侧关节值（如 `LARM.q`、右臂 q）抽查两次是否在变；
3. 要图像证据就从 MJPEG 流抓一帧：`ffmpeg -i http://127.0.0.1:8802/video -frames:v 1 out.jpg`（抓不到就换页面截图）。

## 4. 「乱动」先排除三个外部写者，再谈算法

- 状态空间开关开着 ⇒ 页面按 `ar_cmd*` 循环播放；不想它自播就只写单帧且 `a==b`。
- 渲染端有周期性微抖（`base + 0.003*sin(ph)` 这类），服务启动参数要带 `--no-jitter`，且 drop-in 文件名排到最后加载（`zzz-*.conf`），否则被别的 drop-in 覆盖。
- 同一个仓库里可能有**两个 AR 端口**（如 8788 页面 / 8797 实例），状态不互通；用户看的是哪个端口，就写那个端口的通道。

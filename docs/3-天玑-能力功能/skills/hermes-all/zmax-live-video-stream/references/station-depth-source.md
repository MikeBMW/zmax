# 工位页深度源（D405）唯一口径

## 源与路径
- Orin `rs_sdk_hd.py` 同时监听 8792/8794，`GET /` 是状态 JSON：`n, age_s, fps, depth_age_s, w, h, depth`；任意 `/depth*` 路径返回 16 位灰度 PNG（实际 Content-Type 为 `image/png`，不是 JPEG）。
- 实测分辨率为 `848x480`（与臂上彩色同源、同比例），原始单位是 **0.1mm**（`2993 -> 0.299m`），不是脚本注释里写的 mm。
- 主机消费文件：`/home/ubuntu/zmax/zmax_data/ss_live/zmax_scene/depth_raw.npy` + `depth_meta.json`；8791 的 depth worker 读这两个文件，再用 `tools/depth_colorize.py` 彩色化给 `8793/8799 /snapshot/depth.jpg`。

## 正确拉取方式（主机侧）
- 脚本：`tools/zmax_depth_pull.py`（安装路径 `/usr/local/bin/zmax-depth-pull.py`），systemd unit `zmax-depth-pull.service` 必须用有 cv2 的解释器，例如 `/home/ubuntu/zmax/gui-venv311/bin/python`；系统 `/usr/bin/python3` 没有 cv2。
- 每轮（约 0.8s）：
  1. `GET http://10.163.149.129:8794/` 读 `depth_age_s`；
  2. `GET http://10.163.149.129:8794/depth.png`，`cv2.imdecode(..., cv2.IMREAD_UNCHANGED)` 得到 `uint16 HxW`；
  3. `valid=(d>0.05)&(d<6.0)` 算 `valid_pct/near_m/median_m/center_m`；
  4. 只有成功才写 tmp 并 `os.replace` 覆盖 `depth_raw.npy` 与 `depth_meta.json`（meta 含 `t/w/h/depth_scale=0.0001/range_m/valid_pct/.../src_stamp_age_s/pull_from`）。
- 拉取失败时**不要改 `depth_meta.json` 的 `t`、不要清零 `src_stamp_age_s`**，让页面如实显示陈旧；否则会把旧图伪装成新图。

## 必踩坑
- **旧 `zmax-depth-pull.py` 的假新鲜 bug**：它 scp 旧 Orin 路径 `tashan@<old orin>:/home/tashan/.zmax/depth/`（在换网后 scp 失败），却仍无条件把 `meta.t=now`、`src_stamp_age_s=0` 写下去。结果是 `depth_raw.npy` mtime 停在旧日期（旧 `640×480` 视角），页面却报 `age_s=0.0`，用户看到的深度图与当前臂相机完全对不上。判据：**同时看 raw 的 mtime、shape 和 meta 的 t**；两者不一致就是生产者/时间戳撒谎。
- 旧容器 `ss-remote-tap` 的 `tools/ros_depth_stream.py` 在 ROS 话题无帧时不会更新 raw；若它和新拉取脚本同时写同一目录会互相覆盖，切换源后要停掉旧容器进程（`docker exec ss-remote-tap pkill -f ros_depth_stream.py`），并确认没有第二个 writer。
- `scp`/`rsync` 会保留源文件 mtime；不能只看「meta mtime 新」判活，必须看 raw 的内容/mtime/帧序是否真的变化。
- 单元解释器坑：旧 unit 用 `/usr/bin/python3`，无法 import cv2，必须改 ExecStart 到 `gui-venv311/bin/python`，`daemon-reload` 后重启并回读 active。
- 深度彩色化：`depth_colorize.py` 量程固定 `(0.15,1.20)m`，超出上限按上限显示（TURBO 高端偏红/暗红）；不要把深红区域误读成“最近”。验证时先看顶部真值带（w/h/帧龄/valid/最近/中位/中心），再和臂相机画面比对平面方向。

## 验收命令
```bash
curl -s http://10.163.149.123:8799/station/status | python3 -c 'import sys,json; d=json.load(sys.stdin)["stats"]["depth"]; print({k:d.get(k) for k in ("online","fps","age_s","dead","dead_s","src_file")})'
curl -s -o /tmp/depth.jpg http://10.163.149.123:8799/snapshot/depth.jpg
file /tmp/depth.jpg   # 848x526 JPEG（含 46px 真值带），顶部文字应显示 848x480、新鲜帧龄
python3 - <<'PY'
import numpy as np, json, time
p='/home/ubuntu/zmax/zmax_data/ss_live/zmax_scene/'
a=np.load(p+'depth_raw.npy'); m=json.load(open(p+'depth_meta.json'))
print(a.shape, a.dtype, 'raw_age_s', round(time.time()-__import__('os').path.getmtime(p+'depth_raw.npy'),1), 'meta', {k:m.get(k) for k in ('w','h','fps','valid_pct','near_m','median_m','center_m','src_stamp_age_s','pull_from')})
PY
```
验收要看到 raw mtime 在几秒内变化、shape 为 `(480,848)`、`frames` 递增、`/snapshot/depth.jpg` 顶部真值带与当前臂相机同步；只回 200 不算通。

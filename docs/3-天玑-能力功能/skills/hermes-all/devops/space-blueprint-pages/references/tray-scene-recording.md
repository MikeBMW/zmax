# /space/tray/scene 场景录制 / 播放 / 停止 / 导出视频

适用于 `tools/space_tray_scene_page.py` 工具栏的 `● 录制` / `▶ 播放` / `■ 停止` / `⬇ 导出视频`。

## 实现口径
- 状态对象 `REC={mr,stream,chunks,blob,url,t0,timer,raf,mime,duration}`；暴露 `window.__REC/__recStart/__recStop/__recPlay/__recDownload` 供浏览器测试。
- 录制源 = `renderer.domElement.captureStream(30)` + `MediaRecorder`；MIME 按 `video/webm;codecs=vp9` → `vp8` → `webm` → `video/mp4` 挑第一个 `MediaRecorder.isTypeSupported` 为真的；`videoBitsPerSecond=6_000_000`，`mr.start(200)` 分片收集 `ondataavailable`。
- 渲染器已带 `preserveDrawingBuffer:true`（不要去掉）；录制期间用 `requestAnimationFrame` 循环 `draw(true)` 强制逐帧重绘，因为页面平时按需/30fps 节流，静止画面没有新帧时 captureStream 会缺帧。停止时同时 `cancelAnimationFrame(REC.raf)` 和 `clearInterval(REC.timer)`。
- `onstop` 里合 `Blob`、`URL.createObjectURL`、记录墙钟 `REC.duration`，并 `stream.getTracks().forEach(t=>t.stop())`；开始新录制前 `revokeObjectURL` 旧 URL 并清 `blob/chunks`。
- 文件只存在浏览器内存（刷新即失）；导出用带时间戳的 `<a download="tray_scene_YYYYMMDD_HHMMSS.webm">`。
- 回放用 `#recOverlay` 浮层内 `<video controls playsinline>`；`▶ 播放` 打开浮层并 `v.play()`，`■ 停止` 录制中则结束录制，浮层打开时则暂停并关闭；浮层里也放 `⬇ 导出视频`。

## 必须避的坑
- **WebM metadata 的 `duration` 常是 `Infinity`**：`loadedmetadata` 时不要直接显示 `v.duration + 's'`；优先 `Number.isFinite(v.duration)&&v.duration>0`，否则用停止时记录的墙钟 `REC.duration`。
- **浮层会挡住工具栏按钮**：测试或使用时先关闭浮层再点工具栏的导出/播放按钮；浮层自己的 `bRecDl2` 也要绑同一个 `_recDownload`。
- **按钮状态必须成组同步**：`_recSync()` 统一控制 `bRec`（录制中显示秒数）、`bRecPlay`/`bRecDl`（仅 `REC.url` 存在且非录制中可点）、`bRecStop`（录制中或浮层打开时可点）。`mr.onstop` 异步完成前不要把 `REC.mr` 清掉太早；`onstop` 完成后再清并 `_recSync()`。
- **headless 浏览器里程序化 `.click()` 不算用户手势**：`v.play()` 可能被 autoplay 策略拒绝导致 `paused=true`；真实用户点击按钮可播放。验收看 `overlay display=flex`、`videoWidth/videoHeight`、`readyState>=1`、Blob `type/size`，并可用 `drawImage(video)` 采样像素确认不是黑帧（实测 1.7s / 80KB / 2560×1062，像素非暗）。
- 录制中不要允许再次开始/播放/导出；`bRec` 录制中可点按停止语义或仅由 `bRecStop` 停止，但不要同时留下两个 recorder。
- `?hmi=1`/`?embed=1` 时 `#btns` 已整体隐藏，录制按钮自动不显示；浮层 HTML 在 `#stage` 外，保持默认 `display:none`，只在点击播放时设为 `flex`。
- 修改后 `python3 -m py_compile tools/space_tray_scene_page.py && sudo systemctl restart zmax-space-8888`，`curl` 页面 200；用 browser 点击录制→等待→停止→播放，检查 console 无错与 `__REC.blob.size>0`。

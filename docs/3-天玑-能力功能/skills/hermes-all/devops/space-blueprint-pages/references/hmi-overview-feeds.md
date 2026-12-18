# HMI 总览多视角 feeds (space_tray_hmi_page.py + scene viewFrame)

## 画面来源
- HMI 总览 (`/space/tray/hmi` 登录后 `#p-ov`) 只有 ① 场景 3D 是 iframe (`/space/tray/scene?hmi=1`)；②③④⑤⑥⑦ 都是父页 `<img>`，由父页 `updateWristFeeds()` 调 iframe 的 `__S.viewFrame(name,W,H)` 取 JPEG dataURL 填充。当前窗口: ①场景3D / ②前视(key=topcam, 48°看黄桌) / ③俯视(top) / ④左腕(wristL) / ⑤右腕(wristR) / ⑥环前(ringF) / ⑦环后(ringB)。**圆柱顶只有一个前视相机，没有后视窗口**；不要再加 HMI 后视窗，也不要保留「顶视」旧标签（用户口径叫「前视」）。
- 画面状态签名 `__S.viewSig()` 必须包含**双臂关节角**（`|q:` + ARMS[k].q）和步进/完成/引力坑；否则点动或保存默认姿态后 sig 未变，HMI 所有小窗停在旧画面。
- `updateWristFeeds(force)`：每 180ms 轮询，sig 没变直接 return；force=true 强制重画。HMI 的 jog/复位/同步姿态后必须 `updateWristFeeds(true)`。
- 放大逻辑：点小窗 `.catcher`/`.vh` → `focusView(el)` 同步加 `.big` 并把 `#views .vw` 按 `NC=VS.length-1` 重排 `gridArea`（大窗 1/1/2/(NC+1)，小窗 2/k/3/(k+1)）；CSS `#views` 列数必须跟小窗数一致（7 窗 = 1 大 + 6 小 → `repeat(6,1fr)`、`.vw.big{grid-column:1/7}`），并在 `focusView` 初始化时用 `#views.style.gridTemplateColumns='repeat('+NC+',1fr)'` 动态兜底，删/加窗不会留空列。
- 新增/删一路视角 = 在 scene `renderViewFrame`/_VCAM 改 key，在 HMI 增删 `.vw.small` + `<img class="camImg" data-cam="KEY">`，并核对 CSS/JS 列数；`updateWristFeeds` 会自动按 data-cam 调 viewFrame；`rearcam` 有单独缓存，其余直接覆盖 src。删窗后窗口编号要重排为连续 ①~⑦。

## 环视相机视角 (⑥ 环前 / ⑦ 环后, key=ringF/ringB)
- 不要手写相机坐标/角度近似：取 `window.__TSC.camRing.userData.camFront / camBack` 的真实世界矩阵。
- 从对象往下找到唯一子 Group 的俯仰组 `cp`（`while(cp.children.length===1 && cp.children[0].isGroup) cp=cp.children[0]`)；`dir = local +X` 经 `cp.matrixWorld` 四元数旋转，`up = local +Z` 同样旋转；相机位置 = 轴心 + dir×13.5 (镜头面 = 机身深25/2+面板1)，`lookAt(pos+dir*1000)`，`fov=58`, `near=5`, `far=30000`。
- 场景中黑车组的相机随车 group 变换，必须用世界矩阵；后相机已带 Rz(π)，所以同一套公式前/后对称。
- 实测：⑦环后看灰桌台面（灰填充占画面大部分属正常物理视角），⑥环前能看到黄桌料盘/双臂；两路输出长度非 0 且随 `viewSig` 刷新。

## 验证套路
- `browser_console` 取各 img 长度/哈希 + `w.__S.viewSig()`；改默认姿态后用 `GET /space/tray/scene/home` 的 saved_at 轮询或直接写文件，等 3~4s 再看 iframe q、②前视/③俯视/④⑤腕部/⑥⑦环前环后图像哈希全部变化，控制面板 `#armR/#armL .j output` 读数同步。
- HMI 测试登录：页面演示门禁任意非空账号密码（默认 operator），点「登 录」后 iframe 才加载 `data-src`。

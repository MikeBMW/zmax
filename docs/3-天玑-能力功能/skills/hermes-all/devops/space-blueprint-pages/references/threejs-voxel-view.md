# three.js 体素视图配方 (space/tensor 实测)

场景: 把 INTACT 的观测张量 `[T=3, C=3, 224, 224]` 画成"每个数值一个方块"的立方体(层数 `LAY=T*C`=9), 四格 = 工程三视图 + 轴视图, 能悬停读出单个数值。
全采样 224×224×9 = 451,584 块在 4060 上无压力; 软件渲染机自动降采样。

## 1. 实例布局 (坐标与索引要对得上)

```js
const W=224,H=224,C=3,T=3,LAY=T*C, DS=2;   // DS=降采样步长, 1=全采样; LAY=3 帧×RGB=9 层
const WX=Math.ceil(W/DS), WY=Math.ceil(H/DS);
const mesh=new THREE.InstancedMesh(
  new THREE.BoxGeometry(0.82*DS, 0.82*DS, 0.82*DS),   // 缝 18%: 见下方"缝必须 ≥1 设备像素"
  new THREE.MeshBasicMaterial(), WX*WY*LAY);
const d=new THREE.Object3D(); let k=0;
for(let y=0;y<H;y+=DS) for(let x=0;x<W;x+=DS) for(let i=0;i<LAY;i++){
  d.position.set(x-(W-1)/2, (H-1)/2-y, (i-(LAY-1)/2)*layerZ);   // 图像 y 轴朝下 → 世界 y 取反
  d.updateMatrix(); mesh.setMatrixAt(k++, d.matrix);
}
mesh.instanceMatrix.needsUpdate=true;
mesh.frustumCulled=false;               // 包围球不清, 大网格会被误裁
```

- 索引反算 (悬停/调试用): `i = id % LAY`(帧号 `⌊i/C⌋`、通道 `i%C`), `x = ((id/LAY)|0) % WX * DS`, `y = ((id/(LAY*WX))|0) * DS` —— 顺序必须与建索引时一致(y 外层、x 中层、层内层), 否则悬停读数张冠李戴。
- `layerZ` **默认 1: 1mm 体素紧贴堆叠成 224×224×LAY 实板**(单帧 RGB 是 3 层、INTACT 输入是 9 层, 厚 9mm), 不是把层拉开成多块平面(默认 60 会被判"三个平面"返工)。几何边长略小于节距(相邻共面会闪), 但 **缝必须 ≥1 设备像素**: 224 列挤在半屏(约 640 CSS px)时 4% 缝只有 0.03px, 亚像素缝会让有的列有缝、有的没有, 表现为"中间的线不均匀"的摩尔纹; 判据 = 固定 `renderer.setPixelRatio(2)`(每列 ~5.7px) + 缝 18%(边长 0.82), 每格边界才完整均匀。「厚向」滑杆 1..40、默认 1, 顶部标 `厚向视觉 ×N`; 只有用户要看清层时才拉大且保持标注。224 宽板上 9mm 只有 4%, 轴视图里就是薄板 —— 这是真实比例, 别偷偷改。

## 2. 颜色 = 通道基色 × 数值

```js
const BASE=[[1,.15,.15],[.15,1,.3],[.2,.45,1]];   // R/G/B 三通道
const col=new THREE.Color();
let k=0;
for(y…) for(x…) for(c…){
  const v=Math.min(1,Math.max(0, img[(y*W+x)*3+c]));
  const t=0.045+0.955*v;                           // 零值留 4.5% 亮度, 保留体素感; 白底改 0.10+0.90v
  col.setRGB(BASE[c][0]*t, BASE[c][1]*t, BASE[c][2]*t, THREE.SRGBColorSpace);
  mesh.setColorAt(k++, col);
}
mesh.instanceColor.needsUpdate=true;
```

切数据/换帧只重跑这段, 不重建几何。白底下零值 0.045 会看着像黑点, 系数抬到 0.10。

## 3. 四格布局 (三视图 + 轴视图, 一块 canvas)

```js
const camF=new THREE.OrthographicCamera(-1,1,1,-1,0.1,6000);  // 主 正视 +Z
const camS=new THREE.OrthographicCamera(-1,1,1,-1,0.1,6000);  // 左 侧视 −X
const camT=new THREE.OrthographicCamera(-1,1,1,-1,0.1,6000);  // 俯 俯视 +Y
const camI=new THREE.OrthographicCamera(-1,1,1,-1,0.1,6000);  // 轴 等轴测

// 两种适配: 方形视图按高度铺满, 224×3 细条按宽度铺满
function fit(cam, aspect, half, zoom, byWidth){
  let hw, hh;
  if (byWidth){ hw=half/zoom;        hh=half/aspect/zoom; }
  else        { hh=half/zoom;        hw=half*aspect/zoom; }
  cam.left=-hw; cam.right=hw; cam.top=hh; cam.bottom=-hh;
  cam.updateProjectionMatrix();
}

function placeCams(w,h){
  const aspect=(w/2)/(h/2);                       // 单格的宽高比
  camF.position.set(0,0,dist);  camF.up.set(0,1,0);  camF.lookAt(0,0,0);
  fit(camF, aspect, 118, zoomF, false);           // 方形 → 按高
  camS.position.set(-dist,0,0); camS.up.set(0,1,0);  camS.lookAt(0,0,0);
  fit(camS, aspect, 118, zoomS, true);            // 竖细条 → 按宽
  camT.position.set(0,dist,0);  camT.up.set(0,0,-1); camT.lookAt(0,0,0);
  fit(camT, aspect, 118, zoomT, true);            // 横细条 → 按宽
  const cp=Math.cos(pitch), sp=Math.sin(pitch);
  camI.position.set(dist*cp*Math.cos(yaw), dist*sp, dist*cp*Math.sin(yaw));
  camI.lookAt(0,0,0);
  fit(camI, aspect, 150, zoomI, false);           // 等轴测整块 → 按高
}

renderer.setScissorTest(true);
const qw=Math.floor(w/2), qh=Math.floor(h/2);
// WebGL 视口 y 从底部算: 左上=主, 右上=左, 左下=俯, 右下=轴
for (const [x,y,cam] of [[0,qh,camF],[qw,qh,camS],[0,0,camT],[qw,0,camI]]){
  renderer.setViewport(x,y,qw,qh); renderer.setScissor(x,y,qw,qh);
  renderer.render(scene,cam);
}
```

- 🔴 **每格独立适配策略**: 半屏格在 1280×~480 的窗口里 aspect≈2.6。方形主视图若按宽度适配(半边 640px 铺 224mm), 垂直视野只剩 ~90 世界单位 ⇒ 224 高的板被裁到只剩中间 40 行, 看着像"扁的"; 反过来 224×3 的细条若按高度适配, 厚度只有 2px。定式: 方形(主/轴)按高, 细条(左/俯)按宽。
- 🔴 `setViewport/setScissor` 吃 **CSS 像素**: 用 `dom.width/2`(设备像素)在 dpr=1 时没事, `setPixelRatio(2)` 后左视图宽度翻倍吃满整块画布、右视图整片消失且无报错。判据: `renderer.domElement.width / clientWidth` 是否 2:1。
- 主视图严格正视(四格里不再用微俯 8°: 那是双视图时代为了看见层; 三视图要的是标准投影); 轴视图 = 等轴测, 拖拽改 yaw/pitch, 滚轮改 zoom。
- 半球/环境光对 `MeshBasicMaterial` 无用(不吃光照), 光靠 instanceColor 就够。
- 🔴 **import 说明符必须带 `./`**: `import * as THREE from 'three.module.js'` 是 bare specifier, 模块根本不加载 —— 页面全空、`js_errors` 只有一条**空消息** exception、`performance.getEntriesByType('resource')` 里连 three.module.js 都没有。先查资源列表: 空 ⇒ 说明符/路径问题, 不是 WebGL 问题。

## 4. 交互

- 悬停: 只在轴视图格做; `raycaster.setFromCamera(ndc, camI)`, NDC 按**该格**算 `x_local=(e.clientX-rect.left)-rect.width/2`, `ndc.x=x_local/(rect.width/2)*2-1`;
  命中后读 `hit.instanceId` 反算 (x,y,c), 显示 `x=… y=… R/G/B=…`; 未命中就清成 `—`。
- 拖动只在轴视图格生效(其余格 `cell!==3` 直接 return), 否则用户想平移主视图会把等轴测转飞。
- 阈值滑杆: 数值 < 阈值的实例改成极暗(不是隐藏), 保留立方体轮廓 —— 隐藏会让用户以为数据缺了。
- 导出要点: `WebGLRenderer({preserveDrawingBuffer:true})` 才能 `toDataURL` 拿到画面。

## 5. 性能与降采样 (诚实口径)

```js
const gl=renderer.getContext(), ext=gl.getExtension('WEBGL_debug_renderer_info');
const gpu=ext? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : '';
const DS=/SwiftShader|llvmpipe|Software/i.test(gpu) ? 2 : 1;
```

- 页面 meta 必须写全: `输入 [3帧×RGB] = 224×224×9 mm(1 体素=1mm) · 生成时间 · 采样 1/DS(WX×WY×9, N 块) · 厚向视觉 ×Z`; 不写数据源名和帧号(那些控件已被要求删掉);
- 真 GPU: 150,528 块 → `renderer.info.render.calls=1`(每格都有一次 render, 四格合计 4), triangles≈451k(DS=2 时);
- 软件渲染 (SwiftShader) 下 DS=1 初始化要几秒、四格每帧四次渲染明显掉帧 ⇒ 自动降级并标注, 不要静默。

## 6. 自查断言 (比截图可靠)

页面里留 `window.__T={renderer,camF,camS,camT,camI,mesh,state}`; `browser_console` 执行:

```js
(()=>{const t=window.__T; return t ? {
  state:t.state, calls:t.renderer.info.render.calls,
  tris:t.renderer.info.render.triangles,
  near:t.camI.near, far:t.camI.far,
  meta:document.getElementById('meta').textContent} : 'not ready';})()
```

- `not ready` → 模块没执行完(import 失败/异常), 先查 `performance.getEntriesByType('resource')`;
- `calls=0` → canvas 没进 DOM 或相机看不到东西;
- `near>far` → 构造参数少传了一个(黑屏且无报错);
- `tris=0` 而 `calls≥1` → 实例矩阵全为 0 / 被 `frustumCulled` 裁掉;
- `meta` 还是 `—` → 初始化没跑完, 别急着截图。

## 7. 数据源

- 固定一张**满量程**张量, 不做数据源下拉: 稀疏合成图中间那块白块会被当成页面装饰要求删掉(它是数据), 而"渐变/随机"这种档位名他会问"啥意思?删掉"。合成观测(与 `debug_single_step.py` 同口径, 0/1 未归一化)只在排查数据时临时用, 交付页不放;
- 换数据必须重算底部统计(非零数 / min / max), 否则统计和画面对不上。

## 8. 交付形态(老倪的验收线)

- 白底浅色主题, 四格 2×2, 标签写 `主视图 · 正视 / 左视图 · 侧视 / 俯视图 · 俯视 / 轴视图 · 等轴测(拖动旋转)`;
- 控件只留 厚向 / 阈值 / 自动旋转 / 重置视角 / 导出 PNG;
- 回答时说清"9mm 厚在 224mm 宽下只有 4%, 轴视图就是薄板, 这是真实比例", 并指出厚向滑杆可放大观察 —— 他会追问厚度看不出来。层数口径只认 `[T,C,H,W]`=9, 说成 6 要当场拿 `HISTORY_SIZE=3` 纠正。

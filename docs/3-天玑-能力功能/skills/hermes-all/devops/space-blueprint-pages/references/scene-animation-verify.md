# 场景页搬运仿真的挂载与逐帧验收

配套 SKILL.md「组合场景页上的搬运仿真」。这里只放代码骨架和断言顺序, 数值按现场改。

## 1. 工件挂进旋转载具 (mountTo)

载具(方盘)常被整组转过 90°(横放)。工件作为子节点会**继承父级旋转**, 直接把世界差当局部坐标写进
`position` 会出现“长边被转到另一轴、一排互相叠、两头顶出盘沿”。统一用这一个函数, 建时 / 被抓回 / 放进目标盘都走它:

```js
function mountTo(obj, pan, wx, wy, wz){
  if(obj.parent!==pan) pan.attach(obj);          // attach 保留世界变换, 之后整体覆盖
  const rz=pan.rotation.z||0, c=Math.cos(rz), s=Math.sin(rz);
  obj.rotation.set(0,0,-rz);                     // 抵消父级旋转, 工件保持世界轴对齐
  const dx=wx-pan.position.x, dy=wy-pan.position.y;
  obj.position.set(dx*c+dy*s, -dx*s+dy*c, wz-pan.position.z);   // R(-rz)·(world-pan.pos)
}
function attachPan(o){ mountTo(o.mesh, o.panMesh, ...(o.startWorld||o.from)); }
function dropToPan(o){ mountTo(o.mesh, o.dstPan, ...o.to); }
function attachScene(o){                          // 被夹起 / 放进料盘
  if(o.mesh.parent!==scene) scene.attach(o.mesh);
  o.mesh.rotation.set(0,0,0);
}
```

`startWorld` / `to` 一律取**规划里的真值坐标**(`mod.xyz` / `slot.xyz`), 不要读 mesh 当前位置 —— 父级化以后
`mesh.position` 是局部的。

选型自检: 工件长边 L 与排布方向垂直才放得下。例: 盘 315×230 横放, 12 件按 22.58 沿 315 边排 (271), 每件长边
149.7 跨 230 边 (含 40 余量) ⇒ 成立; 长边若沿排布方向, 12×149.7 必然重叠顶出。

## 2. 开口载具 (看不见内容物时)

实心盒会把齐平嵌入的工件整个包住。料盘画成: 底板 2mm + 四壁 4mm, 工件顶面 = 盘沿:

```js
const bt=box(L,W,2,M.trayIn); bt.position.z=-T/2+1; g.add(bt);
const w=4;
[[L,w,0,(W-w)/2],[L,w,0,-(W-w)/2],[w,L-2*w,(L-w)/2,0],[w,L-2*w,-(L-w)/2,0]]
  .forEach(([lx,ly,x,y])=>{const m=box(lx,ly,T,M.tray); m.position.set(x,y,0); g.add(m);});
```

## 3. 建组就打标签, 别在验证里反推

```js
// 建 pan / tray 组时
g.userData.kind='pan';   // 或 'tray'
```

验证脚本只认 `userData.kind`。用「子节点里 mesh 数 ≥4 当方盘、≤3 当料盘」这类启发式会在载具几何一改就失效
(实心盘 2 个 mesh → 开口盘 5 个 mesh, 料盘立刻被认成方盘, 断言整片变红而场景其实没错)。

## 4. 逐 step 驱动 + 世界坐标双重判定

实时播放不是验证手段(慢、还可能把标签页拖崩)。把 keyframe 下标按 step 建索引, 直接跳步:

```js
const kfOf={}; sd.kf.forEach((k,i)=>{ if(kfOf[k.step]===undefined) kfOf[k.step]=i; });
for(let st=1; st<=sd.plan.n; st++){
  sd.k=kfOf[st]; S.setMods(sd, sd.k, 0.5, null);   // tcp=null: 手里的那件停在 from
  assert(chk().length===0);
}
```

判定两条并列 (a 优先, b 兜住尚未父级化的件):

```js
const anc=o=>{let a=o.parent,n=0;while(a&&n<6){if(carrier.has(a))return a;a=a.parent;n++;}return null;};
// a) 祖先里有 pan/tray 组 → 通过
// b) 否则取 getWorldPosition, 必须在**它自己该去的那只载具**范围内
//    (|dx|<载具半宽+6, |dy|<载具半长+6, |dz|<载具高/2+7) → 通过; 否则算游离
```

🔴 **b 不能退化成"落在任意一只盘里"**: 36 只盘铺满桌面和两台架子车, 网格一样密,
宽松判定对“被顶出盘沿 / 摆到隔壁盘”几乎恒真 ⇒ 脚本报 `游离 0`, 人一眼看到满屏绿。判据宽一寸, 结论假一尺。

数工件时用 `scene.traverse` 找绿色 mesh 再上溯模块组; **不要 `pan.children.forEach`** ——
模块组是盘的子节点、绿色 mesh 是孙节点, 只遍历直接子级根本进不了循环体, `maxdx/maxdy` 全停在 0,
还会误以为“全部位置完美重合”。第一个 0 就该怀疑是没采样到, 而不是位置对。

`tcp=null` 时被夹在手里的那一件会停在 `from`(通常仍在盘/料盘内), 所以“游离数 = 0”是可达的; 若出现 1 件常年游离,
先确认它不是正在搬运的那件。

末态还要单独断言: 全部工件都在盘里 (`inPan + inTray + free == 总数`)、料盘拆完 `visible=false`、
方盘回位。`finishSide()` 这类收尾函数在手动驱动时不会跑, 想验末态要么真播一次, 要么在驱动后手动调它。

## 5. 服务端 IK 缓存的刷新口径

IK 预解结果落在数据目录 (`zmax_data/space_tray_scene_ik.json`), 服务端按**页面模块与 IK 模块的 mtime** 判缓存是否过期。
改过页面模块之后再开页, 第一次 `ik.json` 请求会现算十几秒, 页面此时显示 `IK 未就绪` —— 这是缓存未生成, 不是算不出来:

```bash
curl -s -o /dev/null -w '%{http_code} %{time_total}s\n' http://127.0.0.1:8888/space/tray/scene/ik.json   # 预热(十几秒)
curl -s -o /dev/null -w '%{http_code} %{time_total}s\n' http://127.0.0.1:8888/space/tray/scene/ik.json   # 再打应 <0.01s
```

预热后再让用户刷新页面。残差写在 `errMax`, 交付报 `R/L 各自残差 + 点数`。

## 6. 取景与截图

页面每帧按自己的 `place()`(yaw/pitch/dist + TARGET) 重摆相机, 直接从 console 改 `cam.position` 会被下一帧覆盖。
在 `window.__S` 上暴露一个视图钩子, 内部改状态量再摆位:

```js
setView:(t,yaw,pitch,dist)=>{ TARGET.set(t[0],t[1],t[2]); V.yaw=yaw*Math.PI/180;
                              V.pitch=pitch*Math.PI/180; V.dist=dist; place(); draw(); }
// 近景看一只盘:   S.setView([255,-825,170], -68, 6, 760)
// 塔顶看槽位:     S.setView([650,50,60],    -90, 60, 900)
```

用它拍三种证据: 近景(看清槽里有没有件)、侧视(盘壁实心无绿 ⇒ 没顶出)、整图(分组间距能分清)。
别在 `cam.position` 上反复试, 也别指望轮播/截图工具帮你定角。

## 7. 浏览器驱动纪律: 一条 eval 只做一件事

- 一次 `browser_console` eval 打满整条链 (①视觉引导→②上料→③换盘→④上车→⑤换车→⑥下车 + 断言) 必然超时;
  超时后页面会退回 `about:blank` (`location.href==='about:blank'`, `getElementById('stat')` 变 null),
  之前注入的 `window.__PROBE` 也一起没了 ⇒ 必须重新 `browser_navigate` 并重贴探针, 那轮的耗时全白费。
- 定式: **一次 eval = 一个动作 + 它自己的断言**, 控制在 20s 内; 加速用倍速按钮连点
  (`for(i<4) bSpd.click()`, 序列是 1/2/4/6/8/16/32/64), 等待用
  `for(i<26){ await sleep(250); if(/^完成|急停|卡住/.test(statText())) break; }`, 别用长 sleep。
- 探针函数挂 `window` 也会随导航/硬刷丢失 ⇒ 要么每条 eval 内联, 要么在 eval 开头判断 `typeof` 后重定义。
- 读状态用**元素文本** (`#stat` / `#cnt` / `location.href`) 而不是页面内部函数: 页面脚本是 module 作用域,
  函数不挂到 window (见 SKILL.md「页面模块脚本里的函数在 console 里拿不到」), 直接调会报 not defined 而被误判成功能没实现。

## 8. 三条现场断言 (照抄即用)

**容器件数** (每只 tray 24/30 件):
```js
const w=g.getWorldPosition(g.position.clone()); let n=0;
DB.scene.traverse(m=>{ if(!(m.isGroup&&m.children.filter(c=>c.isMesh).length===4)) return;
  const p=m.getWorldPosition(m.position.clone());
  if(Math.abs(p.x-w.x)<=282 && Math.abs(p.y-w.y)<=198 && Math.abs(p.z-w.z)<=45) n++; });
```
🔴 **这招不能用来数方盘**: 架子车上 32 只盘彼此净距 <165mm, ±165 的窗口会把邻盘的件一起数进来
(实测每只盘读数都是 24 = 邻居也算), 得不出“哪只盘多/少了”。方盘计数用页面自带看板的分桶 (`#cnt`),
或先按该盘**旋转后的真实投影半尺寸**收紧窗口。

**悬空** (件不许停在空中): 对每件求最近支撑面 —— 台面 z=0 (件心 5) / 料盘 `w.z+10` / 方盘 `w.z+11` /
架子车层板 `pos.z + L - 750 + 5`; `gap = p.z - top > 3` 记一笔, **期望计数 0**。

**末态守恒**: 总件 = 432 且分桶自洽 (方盘 + 料盘 + 架子车 + 隐藏 + 其他)。
读到 433 或“多出来一个”时, 先逐盘数是不是某只盘 13 件 (= 规划把件塞进了满盘), 不要先怀疑重复建模 ——
建 mesh 的地方通常只有一处。

读任何计数前 `await sleep(1500)`: 看板 700ms、悬空扇扫 250ms 各跑几拍, 否则拿到的是上一拍的旧值,
“少 1 件/多 1 件”很可能只是采样滞后。

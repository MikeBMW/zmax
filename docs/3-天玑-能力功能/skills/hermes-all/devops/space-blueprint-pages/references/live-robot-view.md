# 活姿态机器人三视图 (space/arm 类页面)

目标: 把 8797 场景里那条真机臂，按**当前关节角**画成三视图 + 轴测，并让页面 4s 跟随真机。

## 1. 数据源

| 用途 | 接口 | 关键字段 |
|---|---|---|
| 外形 | `GET http://127.0.0.1:8797/api/urdf` | `links[{name,pts[N][3]}]`(link 系, 米)、`joints[{parent,child,xyz,rpy,axis,type}]`、`base`、`tip` |
| 姿势 | `GET http://127.0.0.1:8797/api/tcp` | `joints[6]`(rad)、`x/y/z`(**米**)、`quat`、`age_s`、`stale` |

URDF 里共 7 条 link(base + link1..6) + 9 个 joint(fixed + j1..j6 + tool0/tool1 固定关节)。点云只有 link 几何，**tool0→tool1 段没有点云**。

## 2. 8888 服务端代理(避免浏览器跨域)

```python
AR = os.environ.get("ZMAX_AR_BASE", "http://127.0.0.1:8797")
_cache = {"t": 0.0, "urdf": None}

def get_urdf():                       # 形状不变, 60s 缓存足够
    if _cache["urdf"] and time.time() - _cache["t"] < 60: return _cache["urdf"]
    d = json.loads(urllib.request.urlopen(AR + "/api/urdf", timeout=8).read().decode())
    _cache.update(t=time.time(), urdf=d); return d

def get_pose():                       # 实时, 不缓存
    d = json.loads(urllib.request.urlopen(AR + "/api/tcp", timeout=5).read().decode())
    return {"ok": d.get("ok"), "joints": d.get("joints"),
            "tcp": [d.get("x"), d.get("y"), d.get("z")], "quat": d.get("quat"),
            "age_s": d.get("age_s"), "stale": d.get("stale")}
```

路由: `/space/arm`(HTML) + `/space/arm/urdf.json` + `/space/arm/pose.json`，异常回 502 JSON 而不是把页面拖黑。

## 3. 正运动学(与 tcp-ar.html 同源)

```js
function _m3mul(a,b){ /* 3x3 */ }
function _mv(a,v){ /* R·v */ }
function _rpy2R(r,p,y){ /* Rz(y)·Ry(p)·Rx(r) */ }
function _axisRot(ax,q){ /* Rodrigues */ }
function urdfFK(joints){
  const I=[[1,0,0],[0,1,0],[0,0,1]], M={world:{R:I,t:[0,0,0]}}; let qi=0;
  for(const j of URDF.joints){
    const par=M[j.parent]||{R:I,t:[0,0,0]};
    let R=_rpy2R(...j.rpy);
    if(j.type==='revolute'||j.type==='continuous'){ R=_m3mul(R,_axisRot(j.axis,joints[qi++]??0)); }
    const pt=_mv(par.R,j.xyz);
    M[j.child]={R:_m3mul(par.R,R), t:[pt[0]+par.t[0],pt[1]+par.t[1],pt[2]+par.t[2]]};
  }
  return M;
}
```

变换每条 link 的点: `p_base = M[link].R · p + M[link].t`。同时保留 `M['tool0'].t`(法兰) 给工具段虚线用。

## 4. 投影与凸包

- 主视 `[x,z]`、俯视 `[x,y]`、左视 `[y,z]`(米 → 像素统一乘 s)
- 每条 link 的点投影后取 2D 凸包(单调链)再 `fill+stroke`，得到实体剪影；同一套凸包也用在轴测(`P=(x-y)cos30,(x+y)sin30-z`)。用大圆点堆会在轴测糊成一团
- 取景范围 = 全部投影点 ∪ {原点}；俯视再把底盘 600×800 的虚线框纳入，轴测也画底盘
- 法兰→TCP 用 `setLineDash([5,3])` 红虚线，末端画 TCP 实心点；工具段不在点云里，**必须**补这段线

## 5. 校验(做完必做一次)

Python 复算 FK，与遥测比: tool1 与 `/api/tcp` 的 x/y/z 应在 **3mm 内**。例: q=[0.1602,−0.0627,−2.5433,1.4469,0.4351,−0.6976] → FK tool1 (664.6,−26.3,295.4) vs 遥测 (663.9,−29.3,293.5)。差得多说明单位或关节顺序错了。

## 6. 页面交互

- 顶栏显示 `q = …deg` 与 `TCP (x,y,z) mm`，`document.title` 同步，便于截图留证
- 4s `setInterval` 拉一次 pose(页面隐藏时跳过) + 「🔄 重新取姿态」按钮 + 「📋 复制整图」四联图
- 窗口 resize 重绘；`setup(id)` 依旧按宿主面板取尺寸(见 SKILL.md 右键复制那小节)

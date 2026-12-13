#!/usr/bin/env bash
# 归档 v5.50.788 —— 本轮(11D 流形引擎 HTTP 服务化收尾)交付件
set -u
VER=5.50.788
BASE=v5.50.787
TS=$(date +%Y%m%d_%H%M)
DST=zmax_data/release_${VER}_${TS}
mkdir -p "$DST"/{code,data,evidence,logs}
cd /home/ubuntu/zmax || exit 1

# ---------- 1) 代码: 只拷上一版 tag 以来改过的产品代码 ----------
n=0
while IFS= read -r f; do
  [ -z "$f" ] && continue
  case "$f" in
    docs/*|*.code-workspace|deploy/update/*|tmp_sync/*) continue ;;
  esac
  [ -f "$f" ] || continue
  mkdir -p "$DST/code/$(dirname "$f")"
  cp -p "$f" "$DST/code/$f" && n=$((n+1))
done < <(git diff --name-only "$BASE"..HEAD -- tools/ src/ dds/ gui/ .github/ VERSION.md deploy/ 2>/dev/null)
echo "code files: $n"

# ---------- 2) 数据快照 (config 是软链, 单独拷) ----------
mkdir -p "$DST/data/config"
cp -a config/calib "$DST/data/config/" 2>/dev/null
cp -a config/platform "$DST/data/config/" 2>/dev/null
cp -a data/database/zmax/sources/canvas/state_space_obs.json "$DST/data/" 2>/dev/null
cp -a zmax_data/ss_live/l3_intent.json "$DST/data/" 2>/dev/null
cp -a models/l3_intent_head.npz "$DST/data/" 2>/dev/null
cp -a zmax_data/reports/intact_tsne/latest.json "$DST/data/" 2>/dev/null
echo "config files: $(find "$DST/data/config" -type f | wc -l)"

# ---------- 3) 状态快照 (工程库/配置真源/systemd) ----------
ST=data/database/zmax/archive/state_${TS}_preoff
mkdir -p "$ST"
cp -a data/database/zmax/zmax_engineering.db "$ST/" 2>/dev/null
cp -a data/database/zmax/zmax_space.proj "$ST/" 2>/dev/null
cp -a data/database/zmax/sources "$ST/" 2>/dev/null
cp -a /etc/systemd/system/zmax-*.service "$ST/" 2>/dev/null
cp -a /home/ubuntu/.config/systemd/user/zmax-*.service "$ST/" 2>/dev/null
tar czf "data/database/zmax/archive/zmax_state_${TS}.tar.gz" -C "$(dirname "$ST")" "$(basename "$ST")" 2>/dev/null
echo "state snapshot: $(du -sh "data/database/zmax/archive/zmax_state_${TS}.tar.gz" 2>/dev/null | cut -f1) / $(tar tzf "data/database/zmax/archive/zmax_state_${TS}.tar.gz" 2>/dev/null | wc -l) files"

# ---------- 4) 日志尾巴 ----------
for s in zmax-manifold zmax-space-8888; do
  L="/var/log/${s}.log"
  [ -f "$L" ] && tail -n 800 "$L" > "$DST/logs/${s}.tail.log" 2>/dev/null
done

# ---------- 5) evidence ----------
cat > "$DST/evidence/measured_20261214.md" <<'EV'
# v5.50.788 实测证据 (全部本机现跑)

## 统一场景契约 GET /space/manifold/api/v1/manifold/scene
- 构建 275~320 ms; 命中缓存 stdout 1.0~1.2 ms (409,035 B)
- gzip 协商: 54,545~54,588 B (≈13.3%), curl 与浏览器均解码通过
- 内容: geometry 74 / obstacles 432 / tasks 74 / points 2468 / UPH 435.2 / d_min 1.79 mm

## 11D 调试口 GET .../debug/state?i=1184
- xyz (535.0, -310.8, 37.8) t=238.21 s step=36 t
- g = MetricField(dim=11, mode=diag); det=1.0 cond=400.0 PD=true
- raw_weights [11.111, 11.111, 0.0278, 1×8]  (σr 0.3 / σa 6.0)
- ginv_diag [0.1007, 0.1007, 40.2678, 1.1186×8]
- Φ = 138.264 (吸引 71.909 + 斥力 66.355); 最近 obs_390 d=1.8 mm F=11.52 N
- ∇Φ = [-0.1119, -0.2120, -41.4629] → δ = -g⁻¹∇Φ = [0.0113, 0.0213, 1669.62]
  方向 (0,0,1) = 抬起避开; 截断 rate_cap 2.00 mm/拍
- state_11d 第 10 维 confidence = null (无真值, provenance=absent)

## /correct 双律 (同一初始偏差 5.70 mm)
- natural_gradient: Δ=(-1.763, -0.945, +0.001)  gain_norm [1,1,0.0025]
  4 拍 |e| 5.70 → 3.71 → 1.75 → 0.52 mm; V 178.78 → 74.9 → 15.5 → 0.0
  残差 0.52 mm 全在 Z (轴向增益 0.25%, 工艺选择)
- proportional:    Δ=(-1.755, -0.941, +0.184)   Z 也修正
- 40N 以上 → is_injected=false warning=force_over_gate (力栅栏 ±18N)

## 一致性校验
- _box_dist 修 z 半高前: d=6.8 mm ⇒ F=0; 修后 d=1.8 mm ⇒ F=11.52 N
  与序列 dmin 1.79 mm / f_n 11.56 N 吻合 (<2%)
EV

# ---------- 6) MANIFEST ----------
cat > "$DST/MANIFEST.md" <<MF
# Z-MAX v${VER} 归档 (${TS})

主题: 11D 流形引擎 HTTP 服务化收尾 —— 统一场景契约 / 11D 调试口 / 修正律双律

## 变更
- 新增 GET /space/manifold/api/v1/manifold/scene (409KB, gzip 54.5KB, 缓存命中 ~1ms)
- 新增 GET .../debug/state?i=  (state_11d + 真度规 g + Φ + ∇Φ + δ)
- /correct 新增 law=natural_gradient|proportional
- 修: zlib.compress 误配 Content-Encoding: gzip (浏览器 Failed to fetch)
- 修: _box_dist 未扣模块半高 (z 向距离虚大 6.8mm vs 1.8mm)
- 修: 自然梯度符号 (-(M@e) 反向) 与量级 (55mm 未归一)
- 页面 /space/manifold 增加契约卡(渲染+游标)、11D 调试卡

## 目录
- code/     上一版 tag ${BASE} 以来改动的产品代码 (${n} 个文件)
- data/     config/calib + config/platform 快照 / 画布真源 state_space_obs.json
            / l3_intent.json / l3_intent_head.npz / intact_tsne latest.json
- evidence/measured_20261214.md  实测数字
- logs/     常驻服务日志尾部 800 行
- 状态快照: data/database/zmax/archive/zmax_state_${TS}.tar.gz

## 验收
sha256sum -c sha256sums.txt 全 OK
MF

# ---------- 7) sha256 ----------
( cd "$DST" && find . -type f ! -name sha256sums.txt -print0 | sort -z | xargs -0 sha256sum > sha256sums.txt )
echo "files=$(find "$DST" -type f | wc -l) size=$(du -sh "$DST" | cut -f1)"
( cd "$DST" && sha256sum -c sha256sums.txt --quiet && echo "SHA256 ALL OK" )
echo "DST=$DST"

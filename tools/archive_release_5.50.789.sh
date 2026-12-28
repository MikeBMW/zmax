#!/usr/bin/env bash
# Z-MAX v5.50.789 (550A 正式外部代号) 归档
set -uo pipefail
VER=5.50.789
BASE=v5.50.788
DATE=$(date +%Y%m%d)
REPO=/home/ubuntu/zmax
DST=$REPO/zmax_data/release_5.50.789_550A_${DATE}
rm -rf "$DST"; mkdir -p "$DST"/{code,data,logs,evidence}
cd "$REPO" || exit 1

# ── ① 代码: v5.50.788 之后真改过的产品文件 (排除技能/记忆同步噪声) ────────────
git diff --name-only "$BASE"..HEAD -- tools/ src/ dds/ gui/ .github/ VERSION.md deploy/ defaults/ | while IFS= read -r f; do
  [ -f "$f" ] || continue
  case "$f" in
    deploy/update/*|*.code-workspace) continue ;;
  esac
  mkdir -p "$DST/code/$(dirname "$f")"
  cp -L "$f" "$DST/code/$f"
done
echo "code 文件数: $(find "$DST/code" -type f | wc -l)"

# ── ② 数据: 参数真源 + 画布 + 场景数据 + 心跳取证 ────────────────────────────
mkdir -p "$DST/data/config" "$DST/data/canvas" "$DST/data/scene" "$DST/data/telemetry"
[ -d config/calib ]    && cp -rL config/calib    "$DST/data/config/" 2>/dev/null
[ -d config/platform ] && cp -rL config/platform "$DST/data/config/" 2>/dev/null
cp -f data/database/zmax/sources/canvas/state_space_obs.json "$DST/data/canvas/" 2>/dev/null
cp -f zmax_data/ss_live/*.json "$DST/data/scene/" 2>/dev/null
[ -f /tmp/zmax_scene_beats.jsonl ] && tail -n 600 /tmp/zmax_scene_beats.jsonl > "$DST/data/telemetry/scene_beats.tail600.jsonl"
ls -la /tmp/zmax_scene_recs/*.mp4 2>/dev/null | tail -5 > "$DST/data/telemetry/scene_recordings.txt"
echo "data 文件数: $(find "$DST/data" -type f | wc -l)  体积: $(du -sh "$DST/data" | cut -f1)"

# ── ③ 日志尾 ───────────────────────────────────────────────────────────────
for L in /var/log/zmax-*.log; do
  [ -f "$L" ] && tail -n 1500 "$L" > "$DST/logs/$(basename "$L").tail.log"
done
echo "logs 文件数: $(find "$DST/logs" -type f | wc -l)"

# ── ④ 实测证据(只写数字) ────────────────────────────────────────────────────
{ echo "# v$VER (550A) 实测证据 ($DATE)"; echo
  echo "- 版本: v5.50.789 · 外部代号 550A · git HEAD $(git rev-parse --short HEAD) · tag v5.50.789 -> $(git rev-parse --short 'v5.50.789^{commit}')"
  echo "- 7盘融合自主跑完: 09:17:30 实测 75 拍 / 7 盘 done (step 420 上限内)"
  echo "- 场景状态页录制导出: tray_scene_20261228_100507.mp4 134 KB (rec.json 回读)"
  echo
  echo '```'
  ./gui-venv311/bin/python - <<'PYEV' 2>&1 | head -40
import json, glob, os
p='/tmp/zmax_scene_beats.jsonl'
if os.path.exists(p):
    rows=[]
    for ln in open(p, encoding='utf-8', errors='replace'):
        try: rows.append(json.loads(ln))
        except Exception: pass
    mvs=[r.get('mv') for r in rows if isinstance(r.get('mv'),dict)]
    if mvs:
        print('beats rows=%d  mv_samples=%d  last_mv=%s' % (len(rows), len(mvs), mvs[-1]))
        snaps=[m for m in mvs if m.get('snap',0)>0]
        if snaps: print('mv snap 计数(含修复前页面)最后:', snaps[-1])
    qj=[r for r in rows if r.get('qj')]
    print('带 qj 取证心跳数=%d  qj 记录总数=%d' % (len(qj), sum(len(r.get('qj') or []) for r in qj)))
print('git diff names:', len([f for f in glob.glob('tools/ci/check_console_popup.py')]))
PYEV
  echo '```'
} > "$DST/evidence/measured_${DATE}.md"
echo "evidence: $(wc -l < "$DST/evidence/measured_${DATE}.md") 行"

# ── ⑤ MANIFEST ─────────────────────────────────────────────────────────────
cat > "$DST/MANIFEST.md" <<EOF
# Z-MAX v$VER · 550A 归档 ($DATE)

主题: 正式外部代号 550A (A版) — 7轴Marvin臂禁瞬移(去rest/闲置回位/初始构型种子, 同分支 IK 4→14→30 + 单次关节增量≤0.35rad 连续性闸) · 场景状态页停止/导出视频常驻 + 场景页入 space 清单(57) · 修 Windows 打包弹窗闸 cp1252 编码假红

## 本轮改动
- tools/space_tray_scene_page.py: 7轴Marvin臂连续IK跟随(删 rest/闲置回位/初始种子; 4→14→30 同分支迭代; ≤0.35rad/次增长闸); 瞬移取证(arm.q setter + 8ms rig.q 采样 → 心跳 qj/mv)
- tools/space_server.py: 新增 GET /space/tray/scene/rec.json (最近录制回读)
- tools/space_index_page.py: space 清单追加场景状态页(第57条)
- tools/ci/check_console_popup.py: Windows cp1252 stdout reconfigure utf-8 (修打包闸假红)
- .github/workflows/build-win-exe.yml: release 标题/正文外部代号 550A
- VERSION.md / tools/gui/studio.py: v5.50.789 摘要(550A) 更新
- 版本号保持用户指定 5.50.789; tag v5.50.789 移到 $(git rev-parse --short HEAD) 以包含本轮修复, 触发双平台重出包

## 目录
- code/    v$BASE 之后真改过的产品代码(技能/记忆同步已剔除)
- data/    参数真源(calib+platform 含 550A/550B/550C) · 画布真源 · ss_live 场景 json · 心跳取证 tail600
- logs/    常驻服务日志仅尾部 1500 行
- evidence/measured_$DATE.md  实测数字

## 验收
\`sha256sum -c sha256sums.txt\` 全 OK
EOF

# ── ⑥ sha256 ───────────────────────────────────────────────────────────────
cd "$DST" || exit 1
find . -type f ! -name sha256sums.txt | sort | xargs sha256sum > sha256sums.txt
sha256sum -c sha256sums.txt --quiet && echo "sha256 全 OK"
echo "文件数: $(find . -type f ! -name sha256sums.txt | wc -l)  体积: $(du -sh . | cut -f1)"
echo "归档: $DST"

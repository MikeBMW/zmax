#!/usr/bin/env bash
# rebuild_agent_pack.sh — 按「当前代码树 + 本机现役技能」重建 8888 服务站的 agent 技能包并发布。
#
# 为什么需要: 服务站首页「技能包 · 版本 X」来自 /agent/VERSION；只改 VERSION 文本或只改 html = 假升级。
# 版本号不手填: 取 tools/gui/update_checker.py 的 CURRENT_VERSION（与 hub/控制台同一真源）。
#
# 用法:
#   bash rebuild_agent_pack.sh
#   ROOT=/path/repo WEB=/path/console/agent bash rebuild_agent_pack.sh
#
# 环境变量: ROOT 代码仓根(默认 /home/intel/zmax_550c) · AG 包目录(默认 $HOME/zmax_agent)
#           WEB 对外 agent 目录(默认 /home/intel/zmax_web/console/agent) · IDX 服务站首页
#
# 末尾四道验收任一不过则非 0 退出 —— 不要当作“已发布”。
set -euo pipefail

ROOT="${ROOT:-/home/intel/zmax_550c}"
AG="${AG:-$HOME/zmax_agent}"
WEB="${WEB:-/home/intel/zmax_web/console/agent}"
IDX="${IDX:-$(dirname "$WEB")/index.html}"
SRC_PKG="$AG/zmax_agent"

ver=$(grep -m1 'CURRENT_VERSION' "$ROOT/tools/gui/update_checker.py" | sed -E 's/.*=[[:space:]]*["'"'"']?[vV]?([0-9][0-9.]*).*/\1/')
[ -n "$ver" ] || { echo "!! 读不到 CURRENT_VERSION"; exit 1; }
old=$(tr -d '[:space:]' < "$WEB/VERSION" 2>/dev/null || true)
echo "== 目标版本 $ver (对外目录当前: ${old:-无})"
[ -d "$SRC_PKG" ] || { echo "!! 缺包源目录 $SRC_PKG"; exit 1; }

TS=$(date +%Y%m%d_%H%M%S)
echo "== 0) 备份"
cp -a "$SRC_PKG" "$SRC_PKG.bak_$TS"
[ -d "$WEB" ] && cp -a "$WEB" "$WEB.bak_$TS"
[ -f "$IDX" ] && cp -a "$IDX" "$IDX.bak-$TS"

echo "== 1) 版本号 + manifest"
printf '%s\n' "$ver" > "$SRC_PKG/VERSION"
python3 - "$SRC_PKG" "$ver" <<'PY'
import json, os, sys, time
pkg, ver = sys.argv[1], sys.argv[2]
p = os.path.join(pkg, "manifest.json")
d = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
d.update({"version": ver, "built": time.strftime("%Y-%m-%d %H:%M:%S"), "has_hermes": True})
json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("   manifest:", d.get("version"), d.get("built"))
PY

echo "== 2) 技能与记忆: 从本机现役全量覆盖 (不用包里旧快照)"
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
rm -rf "$SRC_PKG/.hermes/skills" "$SRC_PKG/.hermes/memories"
mkdir -p "$SRC_PKG/.hermes"
cp -a "$HERMES_HOME/skills" "$SRC_PKG/.hermes/skills"
cp -a "$HERMES_HOME/memories" "$SRC_PKG/.hermes/memories"
echo "   skills: $(find "$SRC_PKG/.hermes/skills" -name SKILL.md | wc -l) 个 / $(du -sh "$SRC_PKG/.hermes/skills" | cut -f1)"

echo "== 3) 包内源码/配置: 同名文件用当前树覆盖"
cd "$SRC_PKG"
n=0
while IFS= read -r f; do
  if [ -f "$ROOT/$f" ]; then cp -f "$ROOT/$f" "$f"; n=$((n+1)); fi
done < <(find src tools config -type f ! -path '*__pycache__*' 2>/dev/null)
echo "   覆盖 $n 个文件"

echo "== 4) 重打包"
cd "$AG"
tar -czf "zmax-agent-$ver.tar.gz" zmax_agent
sha256sum "zmax-agent-$ver.tar.gz" > "zmax-agent-$ver.tar.gz.sha256"
ls -l "zmax-agent-$ver.tar.gz"

echo "== 5) 发布 (删旧包)"
mkdir -p "$WEB"
cp -f "zmax-agent-$ver.tar.gz" "zmax-agent-$ver.tar.gz.sha256" "$WEB/"
printf '%s\n' "$ver" > "$WEB/VERSION"
cp -f "$SRC_PKG/manifest.json" "$WEB/manifest.json"
if [ -n "$old" ] && [ "$old" != "$ver" ]; then
  rm -f "$WEB/zmax-agent-$old.tar.gz" "$WEB/zmax-agent-$old.tar.gz.sha256"
  if [ -f "$IDX" ]; then
    sed -i "s/$old/$ver/g" "$IDX"
    echo "   首页 $old -> $ver: $(grep -o "$ver" "$IDX" | wc -l) 处"
  fi
fi

echo "== 6) 验收 (四道)"
fail=0
got=$(curl -s -m 5 http://127.0.0.1:8888/agent/VERSION | tr -d '[:space:]')
[ "$got" = "$ver" ] && echo "   ✓ /agent/VERSION = $got" || { echo "   ✗ /agent/VERSION = $got"; fail=1; }
code=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "http://127.0.0.1:8888/agent/zmax-agent-$ver.tar.gz")
[ "$code" = "200" ] && echo "   ✓ 包可下载 (200)" || { echo "   ✗ 包下载 $code"; fail=1; }
(cd "$WEB" && sha256sum -c "zmax-agent-$ver.tar.gz.sha256" >/dev/null) && echo "   ✓ sha256 OK" || { echo "   ✗ sha256 校验失败"; fail=1; }
inf=$(tar -xzOf "$AG/zmax-agent-$ver.tar.gz" zmax_agent/config/space_intents.json 2>/dev/null | grep -o '"version"[[:space:]]*:[[:space:]]*"[0-9.]*"' | grep -o '[0-9][0-9.]*')
[ "$inf" = "$ver" ] && echo "   ✓ 包内 config version = $inf" || { echo "   ✗ 包内 config version = ${inf:-读不到}"; fail=1; }

echo "== $([ $fail -eq 0 ] && echo '全部通过' || echo '有失败项')  (备份后缀 $TS)"
exit $fail

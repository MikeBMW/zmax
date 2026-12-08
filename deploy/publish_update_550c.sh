#!/usr/bin/env bash
# publish_update_550c.sh — 把 space 三视图 + 升级站(/update/ + /agent/catalog.json) 推到 550C
#
# 做的事 (幂等, 可重复跑):
#   1) 代码: tools/space_server.py + space_*_page.py + zmax_read_all.py + make_update_bundle.py
#            + server/services.json  →  /home/intel/zmax_550c/
#   2) 升级页与包: deploy/update/<最新版>/  →  同一个仓库树 (由 space_server 现读现发)
#   3) systemd zmax-space-8817: ExecStart 改成 space_server.py (旧名保留转发壳也不影响)
#   4) nginx 8888: /space/ · /update/ · /agent/ 三条 location 全部反代到 127.0.0.1:8817
#   5) 验收: 8817 本机 / 8888 外侧 逐个回读 (页面/清单/zip 字节数/人名检查)
#
# 用法:
#   bash deploy/publish_update_550c.sh                    # 默认 intel@10.163.149.123
#   ZMAX_550C=intel@192.168.23.70 bash deploy/publish_update_550c.sh
set -uo pipefail

DST="${ZMAX_550C:-intel@10.163.149.123}"
REPO_LOCAL="$(cd "$(dirname "$0")/.." && pwd)"
REPO_REMOTE="/home/intel/zmax_550c"
PORT=8817
UNIT=/etc/systemd/system/zmax-space-8817.service
NGX=/etc/nginx/conf.d/zmax-console.conf
ok=0; bad=0
say() { printf "%-8s %s\n" "$1" "$2"; }

echo "== 目标: $DST:$REPO_REMOTE  (本地 $REPO_LOCAL)"
if ! timeout 6 ssh -o ConnectTimeout=5 -o BatchMode=yes "$DST" 'echo up' >/dev/null 2>&1; then
  say FAIL "连不上 $DST (WiFi 换段 / USB 网卡没插 / 对端关机)—— 本机已就绪, 链路通了再跑这条"
  exit 2
fi

VER=$(ls -d "$REPO_LOCAL"/deploy/update/v* 2>/dev/null | sed 's#.*/v##' | sort -V | tail -1)
[ -z "${VER:-}" ] && { say FAIL "本地没有 deploy/update/v* 产物, 先跑 python3 tools/make_update_bundle.py"; exit 3; }
say STEP "版本产物 v$VER"

# ── 1) 代码 ─────────────────────────────────────────────────────────────────
TOOLS="tools/space_server.py tools/space_index_page.py tools/space_tray_server.py tools/zmax_read_all.py tools/make_update_bundle.py"
for f in "$REPO_LOCAL"/tools/space_*_page.py; do TOOLS="$TOOLS tools/$(basename "$f")"; done
timeout 150 rsync -a --timeout=20 $(for f in $TOOLS; do echo "$REPO_LOCAL/$f"; done) "$DST:$REPO_REMOTE/tools/" \
  || { say FAIL "rsync tools/*"; bad=$((bad+1)); }
timeout 60 rsync -a --timeout=20 "$REPO_LOCAL/server/services.json" "$DST:$REPO_REMOTE/server/services.json" \
  || { say FAIL "rsync server/services.json"; bad=$((bad+1)); }
timeout 120 rsync -a --timeout=20 "$REPO_LOCAL/deploy/update/v$VER/" "$DST:$REPO_REMOTE/deploy/update/v$VER/" || { say FAIL "rsync update bundle"; bad=$((bad+1)); }

# 回读 md5 逐个核对 (scp/rsync 多文件会部分失败而不报错)
for f in $TOOLS server/services.json; do
  if [ ! -f "$REPO_LOCAL/$f" ]; then continue; fi
  a=$(md5sum "$REPO_LOCAL/$f" | cut -d' ' -f1)
  b=$(timeout 15 ssh -o ConnectTimeout=5 "$DST" "md5sum $REPO_REMOTE/$f 2>/dev/null | cut -d' ' -f1")
  if [ "$a" = "$b" ]; then ok=$((ok+1)); else say FAIL "md5 不一致 $f ($a vs ${b:-缺失})"; bad=$((bad+1)); fi
done
say DONE "代码 md5 一致 $ok 个"

# ── 2) systemd unit ─────────────────────────────────────────────────────────
timeout 30 ssh -o ConnectTimeout=8 "$DST" "sudo -n bash -s" <<EOF
set -e
if [ -f $UNIT ]; then
  sudo -n sed -i 's#space_tray_server\.py#space_server.py#g' $UNIT
  sudo -n sed -i 's#--port 8801#--port $PORT#g' $UNIT
  systemctl daemon-reload
  systemctl enable zmax-space-8817 >/dev/null 2>&1 || true
  systemctl restart zmax-space-8817
  sleep 1
  systemctl is-active zmax-space-8817
  grep -m1 ExecStart $UNIT
else
  echo "NO_UNIT"
fi
EOF

# ── 3) nginx 三条 location (幂等插入) ───────────────────────────────────────
timeout 30 ssh -o ConnectTimeout=8 "$DST" "sudo -n bash -s" <<EOF
set -e
cp -n $NGX $NGX.bak-\$(date +%Y%m%d) 2>/dev/null || true
python3 - <<'PY'
import re
p = "$NGX"; s = open(p, encoding="utf-8").read()
want = """    location ^~ /space/ { proxy_pass http://127.0.0.1:%d; proxy_set_header Host \$http_host; }
    location ^~ /update/ { proxy_pass http://127.0.0.1:%d; proxy_set_header Host \$http_host; }
    location ^~ /agent/ { proxy_pass http://127.0.0.1:%d; proxy_set_header Host \$http_host; }
""" % ($PORT, $PORT, $PORT)
# 干掉旧的三条 (可能只配了 /space/)
s = re.sub(r"[ \t]*location \^~ /(space|update|agent)/ \{[^}]*\}\n", "", s)
m = re.search(r"server\s*\{", s)
if not m:
    raise SystemExit("no server block")
s = s[:m.end()] + "\n" + want + s[m.end():]
open(p, "w", encoding="utf-8").write(s)
print("nginx locations installed")
PY
nginx -t && systemctl reload nginx && echo NGINX_OK
EOF

# ── 4) 验收 ─────────────────────────────────────────────────────────────────
H="${DST#*@}"
say CHK "8817 直连"
for u in /healthz /space/ /update/ /agent/catalog.json; do
  code=$(timeout 15 ssh -o ConnectTimeout=6 "$DST" "curl -s -m5 -o /dev/null -w '%{http_code} %{size_download}' http://127.0.0.1:$PORT$u")
  say "  8817$u" "$code"
done
say CHK "8888 外侧"
for u in /space/ /space/list.json /update/ /update/manifest.json /agent/catalog.json /agent/services.json; do
  code=$(curl -s -m6 -o /tmp/p550c.out -w '%{http_code} %{size_download}' "http://$H:8888$u")
  say "  8888$u" "$code"
done
zl=$(curl -s -m8 -I "http://$H:8888/update/skills.zip" | tr -d '\r' | awk -F': ' 'tolower($1)=="content-length"{print $2}')
say "  skills.zip" "${zl:-无 content-length} B"
ni=$(curl -s -m6 "http://$H:8888/update/" | grep -c 老倪 || true)
say "  人名检查" "命中 $ni (必须 0)"
cnt=$(curl -s -m6 "http://$H:8888/agent/catalog.json" | python3 -c "import sys,json;d=json.load(sys.stdin);print(d['version'],d['counts'])" 2>/dev/null)
say "  catalog" "${cnt:-读不到}"

echo
if [ "$bad" -eq 0 ]; then say RESULT "550C 已更新 ✅ (代码 $ok 个 md5 一致)"; else say RESULT "有 $bad 处失败, 看上面 FAIL"; fi
echo "Windows 读全量:  http://$H:8888/agent/catalog.json   或  python tools/zmax_read_all.py http://$H:8888"
exit $([ "$bad" -eq 0 ] && echo 0 || echo 1)

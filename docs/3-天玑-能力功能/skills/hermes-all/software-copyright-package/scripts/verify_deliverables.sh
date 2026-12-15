#!/usr/bin/env bash
# 验收软著四件套：转 PDF → 数页 → 校验 docx 包 → 抽页备查
# 用法: bash verify_deliverables.sh <目录> [抽检页...]
set -u
DIR="${1:?用法: verify_deliverables.sh <目录> [页号...]}"
shift || true
PAGES="${*:-1}"
TMP=$(mktemp -d)

shopt -s nullglob
for f in "$DIR"/*.docx "$DIR"/*.pptx; do
  soffice --headless --convert-to pdf --outdir "$TMP" "$f" >/dev/null 2>&1 || echo "CONVERT FAIL: $f"
done

for p in "$TMP"/*.pdf; do
  n=$(pdfinfo "$p" | awk '/^Pages:/{print $2}')
  printf "%-56s %3s 页\n" "$(basename "$p")" "$n"
done

# 源程序材料: 页数应为 ceil(行数/50)
for f in "$DIR"/*源程序*.docx; do
  [ -f "$f" ] || continue
  lines=$(python3 -c "
import sys,zipfile,re
z=zipfile.ZipFile('$f'); x=z.read('word/document.xml').decode('utf-8')
print(len(re.findall(r'<w:p[ >]', x)))")
  echo "源程序 docx 段落数=$lines （应为页数×50）"
done

VAL=/home/ubuntu/.hermes/skills/productivity/docx/scripts/docx_validate.py
for f in "$DIR"/*.docx; do
  [ -f "$f" ] || continue
  [ -f "$VAL" ] || break
  printf "%-56s " "$(basename "$f")"
  python3 "$VAL" "$f" 2>&1 | tail -1
done

for p in $PAGES; do
  for pdf in "$TMP"/*.pdf; do
    pdftoppm -f "$p" -l "$p" -r 60 -png "$pdf" "$TMP/$(basename "$pdf" .pdf)_p$p" 2>/dev/null
  done
done
ls "$TMP"/*.png 2>/dev/null | sed 's/^/抽检图: /'
echo "临时目录: $TMP"

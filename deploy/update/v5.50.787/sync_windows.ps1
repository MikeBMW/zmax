# sync_windows.ps1 — Z-MAX 同步升级到 v5.50.787 (生成于 2026-12-08 08:27:23)
# 用法: 右键"使用 PowerShell 运行", 或在 D:\zmax 下执行:
#   powershell -ExecutionPolicy Bypass -File .\update\sync_windows.ps1
param(
  [string]$Hub = $(if ($env:ZMAX_HUB) { $env:ZMAX_HUB } else { "http://192.168.23.70:8888" })
)
$ErrorActionPreference = "Stop"
$Version = "v5.50.787"
$Repo    = if ($env:ZMAX_REPO) { $env:ZMAX_REPO } else { "D:\zmax" }
$Stamp   = Get-Date -Format "yyyyMMdd_HHmm"

Write-Host "== Z-MAX 升级 -> $Version ==" -ForegroundColor Cyan
Write-Host "仓库: $Repo"

# 0) 读清单 (确认 550C 上的版本与哈希)
$man = (Invoke-WebRequest -UseBasicParsing "$Hub/update/manifest.json").Content | ConvertFrom-Json
Write-Host ("远端版本: v" + $man.version + "  提交: " + $man.commit_short)
if ("v" + $man.version -ne $Version) { Write-Warning "远端版本 ($($man.version)) 与脚本目标 ($Version) 不一致, 继续按远端走" }

# 1) 备份
$Bak = "D:\zmax_bak_$Stamp"
if (Test-Path $Repo) {
  Write-Host "备份 -> $Bak"
  robocopy $Repo $Bak /E /NFL /NDL /NJH /NJS /XD .git node_modules __pycache__ .venv | Out-Null
}

# 2) 代码: git 拉 tag
Push-Location $Repo
git fetch --tags
git checkout $Version
git pull --ff-only
Pop-Location

# 3) 技能 + 记忆, 关键小数据 (软链已在包内解引用)
$tmp = Join-Path $env:TEMP "zmax_upd_$Stamp"
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
foreach ($f in @("skills.zip", "data_core.zip", "SHA256SUMS")) {
  Invoke-WebRequest -UseBasicParsing "$Hub/update/$f" -OutFile (Join-Path $tmp $f)
}
# 校验
$sums = Get-Content (Join-Path $tmp "SHA256SUMS")
foreach ($line in $sums) {
  if ($line -match "^\s*([0-9a-f]{64})\s+(.+)$") {
    $want = $Matches[1]; $name = $Matches[2].Trim()
    $p = Join-Path $tmp $name
    if (Test-Path $p) {
      $got = (Get-FileHash -Algorithm SHA256 $p).Hash.ToLower()
      if ($got -ne $want) { throw "校验失败: $name" }
      Write-Host "  ok  $name"
    }
  }
}
Expand-Archive -Force (Join-Path $tmp "skills.zip")     (Join-Path $Repo "update\_skills")
Expand-Archive -Force (Join-Path $tmp "data_core.zip")  $Repo
Write-Host "技能已解到 $Repo\update\_skills (按需合并到 docs\skills / .hermes)"

# 4) 自检
Set-Location $Repo
python tools\canvas_selfheal.py

# 5) 全量目录(机器读): 服务 + space 页 + 包地址 + 校验值
Write-Host ""
$cat = $null
try { $cat = (Invoke-WebRequest -UseBasicParsing "$Hub/agent/catalog.json").Content | ConvertFrom-Json }
catch { Write-Warning "catalog 不可用(服务端还没这条路由): $($_.Exception.Message)" }
if ($cat) {
  Write-Host ("目录: v{0} · 服务 {1} 个 · space 页 {2} 个 · 包 {3} 个 · 生成 {4}" -f `
    $cat.version, $cat.counts.services, $cat.counts.space, $cat.counts.payloads, $cat.generated_at) -ForegroundColor Cyan
  Write-Host "服务 (id / 端口 / 直连):"
  $cat.services | ForEach-Object { Write-Host ("  {0,-12} {1,6}  {2}  {3}" -f $_.id, $_.port, $_.url, $_.name) }
  Write-Host ("space 页: " + (($cat.space | ForEach-Object { $_.key }) -join ", "))
} else {
  Write-Host "服务应全部起来 (端口):" -ForegroundColor Cyan
  $man.services | ForEach-Object { Write-Host ("  {0,-12} {1,6}  {2}" -f $_.id, $_.port, $_.name) }
}
Write-Host ""
Write-Host "启动控制台: $Repo\ZMAX启动控制台.bat" -ForegroundColor Green
Write-Host "回滚: git checkout v5.50.786 ; 备份在 $Bak" -ForegroundColor Yellow

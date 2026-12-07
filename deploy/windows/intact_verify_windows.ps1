# INTACT-JEPA 在 Windows 上的安装 + 验证 (一键)
#
# 用法（在 Windows 上，PowerShell，普通权限即可）:
#   powershell -ExecutionPolicy Bypass -File D:\zmax\deploy\windows\intact_verify_windows.ps1
#
# 可选参数:
#   -Repo  D:\INTACT-JEPA            克隆/已存在的代码目录 (默认 D:\INTACT-JEPA)
#   -Cache D:\zmax_data\stable-wm-cache   STABLEWM_HOME 缓存根 (放 datasets/ 与 checkpoints/)
#   -Cpu                             只装 CPU 版 torch (无 N 卡/只想验 import)
#   -Quick                           只验 venv+torch+import, 跳过 pytest 与 preflight
#
# 官方口径是 Ubuntu 22.04 + py3.10 + torch2.6 + cu124。Windows 上跑这套的已知差别:
#   · MUJOCO_GL=egl 在 Windows 不存在 ⇒ 本脚本设 MUJOCO_GL=glfw, 并清掉 PYOPENGL_PLATFORM
#   · hdf5plugin / lancedb / mujoco 都有 win_amd64 wheel; 若 pip 想源码编译说明 wheel 缺 → 见文末 fallback
#   · preflight 会核 CUDA/包版本/权重清单/哈希; 没有 datasets 与 checkpoints 时它应当报"缺", 那不算环境坏

param(
    [string]$Repo  = "D:\INTACT-JEPA",
    [string]$Cache = "",
    [switch]$Cpu,
    [switch]$Quick
)

$ErrorActionPreference = "Stop"
$report = Join-Path $PSScriptRoot "intact_verify_report.txt"
function Log($m) { $line = "[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $m; Write-Host $line; Add-Content -Path $report -Value $line -Encoding UTF8 }
function Fail($m) { Log "FAIL: $m"; Log "报告: $report"; exit 1 }

Set-Content -Path $report -Value ("INTACT-JEPA Windows 验证 " + (Get-Date)) -Encoding UTF8

# ---------- 1. 机器基线 ----------
Log "== 1/6 机器基线"
Log ("OS: " + (Get-CimInstance Win32_OperatingSystem).Caption + " " + [Environment]::OSVersion.Version)
Log ("CPU/RAM: " + (Get-CimInstance Win32_ComputerSystem).NumberOfLogicalProcessors + " 核 / " + [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB,1) + " GB")
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($smi) {
    $q = & nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader 2>$null
    Log ("GPU: " + ($q -join " | "))
} else {
    if (-not $Cpu) { Fail "没有 nvidia-smi: 无 N 卡或驱动未装。只想验 import 请加 -Cpu" }
    Log "GPU: 无 (CPU 模式)"
}
foreach ($t in @("git","uv","python")) {
    $c = Get-Command $t -ErrorAction SilentlyContinue
    if ($c) { Log ("$t -> " + $c.Source) } else { Log "$t -> 缺失" }
}

# ---------- 2. 代码 ----------
Log "== 2/6 代码目录 $Repo"
if (-not (Test-Path (Join-Path $Repo "scripts\install.sh"))) {
    if (Get-Command git -ErrorAction SilentlyContinue) {
        Log "克隆 https://github.com/zju3dv/INTACT-JEPA.git"
        & git clone --depth 1 https://github.com/zju3dv/INTACT-JEPA.git $Repo
        if ($LASTEXITCODE -ne 0) { Fail "git clone 失败 (网络/代理)" }
    } else { Fail "没有 git 且 $Repo 不存在" }
}
Log ("HEAD: " + (& git -C $Repo log -1 --format="%h %ad %s" --date=short))
$dirty = (& git -C $Repo status --porcelain | Measure-Object -Line).Lines
Log ("工作区未提交文件: " + $dirty)

# ---------- 3. venv + torch ----------
Log "== 3/6 建 venv (Python 3.10) 并装 torch"
$py = Join-Path $Repo ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        & uv venv --python 3.10 (Join-Path $Repo ".venv")
    } else {
        $p310 = Get-Command python -ErrorAction SilentlyContinue
        if (-not $p310) { Fail "既没有 uv 也没有 python: 先装 https://docs.astral.sh/uv/  (winget install astral-sh.uv)" }
        $ver = (& python -c "import sys;print('%d.%d'%sys.version_info[:2])")
        if ($ver -ne "3.10") { Fail "需要 Python 3.10, 当前 $ver。装 uv 后重跑本脚本 (uv 会自动取 3.10)" }
        & python -m venv (Join-Path $Repo ".venv")
        & $py -m pip install --upgrade pip setuptools wheel
    }
}
if (-not (Test-Path $py)) { Fail "venv 创建失败" }
$idx = if ($Cpu) { "https://download.pytorch.org/whl/cpu" } else { "https://download.pytorch.org/whl/cu124" }
Log "torch 索引: $idx"
& $py -m pip install --only-binary=:all: torch==2.6.0 torchvision==0.21.0 --index-url $idx
if ($LASTEXITCODE -ne 0) { Fail "torch 安装失败 (索引不通就换国内镜像, 见本文件末尾)" }
& $py -m pip install --only-binary=:all: -r (Join-Path $Repo "requirements-dev.txt")
if ($LASTEXITCODE -ne 0) { Fail "requirements-dev.txt 安装失败: 若报某包需编译(缺 MSVC), 把该包单独 --only-binary 试, 仍失败记下包名报我" }
& $py -m pip check

# ---------- 4. 运行时口径 (Windows 差异都在这里) ----------
Log "== 4/6 环境变量口径"
$env:MUJOCO_GL = "glfw"                 # Windows 无 EGL
Remove-Item Env:PYOPENGL_PLATFORM -ErrorAction SilentlyContinue
if ($Cache -ne "") {
    $env:STABLEWM_HOME = $Cache
    Log "STABLEWM_HOME=$Cache"
} elseif (Test-Path (Join-Path $PSScriptRoot "..\..\zmax_data\stable-wm-cache")) {
    $env:STABLEWM_HOME = (Resolve-Path (Join-Path $PSScriptRoot "..\..\zmax_data\stable-wm-cache")).Path
} else {
    Log "STABLEWM_HOME 未设置 (preflight 会因缺权重/数据报告, 属预期)"
}
if ($env:STABLEWM_HOME) { $env:LOCAL_DATASET_DIR = $env:STABLEWM_HOME }
Log ("MUJOCO_GL=" + $env:MUJOCO_GL + "  STABLEWM_HOME=" + $env:STABLEWM_HOME)

# ---------- 5. 真跑 ----------
Log "== 5/6 自证 (import / cuda / 形状)"
& $py -c "import sys,torch,torchvision;print('py',sys.version.split()[0]);print('torch',torch.__version__);print('tv',torchvision.__version__);print('cuda_available',torch.cuda.is_available());print('cuda_ver',torch.version.cuda);print('device',torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu')"
if ($LASTEXITCODE -ne 0) { Fail "torch import 失败" }
& $py -c "import stable_worldmodel,stable_pretraining,hydra,mujoco,h5py,lancedb;print('deps OK', stable_worldmodel.__version__ if hasattr(stable_worldmodel,'__version__') else '?')"
if ($LASTEXITCODE -ne 0) { Fail "关键依赖 import 失败 (看上面 ModuleNotFoundError 的包名)" }

if (-not $Quick) {
    Log "== 6/6 pytest + 官方 preflight"
    Push-Location $Repo
    & $py -m pytest -q tests
    $pt = $LASTEXITCODE
    Log "pytest 退出码: $pt"
    & $py scripts\preflight_check.py train-single --task pusht --train-seed 3072
    $pf = $LASTEXITCODE
    Log "preflight 退出码: $pf"
    Pop-Location
    if ($pt -ne 0 -or $pf -ne 0) {
        Log "结论: 环境装上了, 但 pytest/preflight 有红。preflight 报缺 datasets/checkpoints 属正常(Windows 上通常没搬数据); 报包版本/CUDA 不符才是真问题"
    } else {
        Log "结论: 全绿 (CUDA + 包版本 + 权重清单 + 哈希 都过)"
    }
} else {
    Log "== 6/6 已跳过 pytest/preflight (-Quick)"
}

Log "完成。报告: $report"
Log "下一步(要真跑评测时): set MUJOCO_GL=glfw; 官方 eval 走 scripts\eval_official.sh 的等价命令 (Windows 用 bash 版需 Git Bash 或 WSL)"

param(
    [switch]$WithOptionalVision,
    [switch]$WithBrowser
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$VenvDir = Join-Path $RepoRoot ".venv-win"

Write-Host "[magi-setup] Creating Windows venv (reusing system PySide6/pytest) at $VenvDir..."
if (-not (Test-Path $VenvDir)) {
    python -m venv --system-site-packages $VenvDir
}

$Pip = Join-Path $VenvDir "Scripts\pip.exe"
$Py = Join-Path $VenvDir "Scripts\python.exe"

& $Py -m pip install --upgrade pip setuptools
& $Pip install --no-build-isolation -e "$RepoRoot\shared" -e "$RepoRoot\magi-win"

if ($WithOptionalVision) {
    & $Pip install rapidocr-onnxruntime screen-brightness-control
}

if ($WithBrowser) {
    & $Pip install playwright
    & $Py -m playwright install chromium
}

$WslCfg = Join-Path $env:USERPROFILE ".wslconfig"
if (-not (Test-Path $WslCfg)) {
    Write-Host "[magi-setup] Tip: copy $RepoRoot\config\wslconfig.recommended to $WslCfg to cap WSL2 RAM at 7GB."
}

Write-Host "[magi-setup] Windows environment ready!"

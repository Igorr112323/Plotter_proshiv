<#
.SYNOPSIS
  Сборка InkFlow Studio под Windows x64: тесты -> frontend -> PyInstaller -> .exe + portable .zip (+ Inno Setup).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts/build_windows.ps1
  powershell -ExecutionPolicy Bypass -File scripts/build_windows.ps1 -SkipTests -Installer
#>
param(
    [switch]$SkipTests,
    [switch]$SkipFrontendInstall,
    [switch]$Installer
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root

Write-Host "==> InkFlow Studio · Windows x64 build" -ForegroundColor Cyan

# 1. Python environment
$Python = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } elseif (Get-Command py -ErrorAction SilentlyContinue) { 'py -3.11' } else { throw 'Python 3.11+ не найден в PATH' }

if (-not (Test-Path '.venv-build')) {
    Write-Host "==> Создание .venv-build"
    Invoke-Expression "$Python -m venv .venv-build"
}
$VenvPython = Join-Path $Root '.venv-build\Scripts\python.exe'
& $VenvPython -m pip install --upgrade pip | Out-Host
& $VenvPython -m pip install -r requirements-dev.txt | Out-Host

# 2. Backend lint & tests
if (-not $SkipTests) {
    Write-Host "==> Ruff + Pytest (backend)" -ForegroundColor Cyan
    & $VenvPython -m ruff check backend tests
    if ($LASTEXITCODE -ne 0) { throw 'Ruff провален' }
    & $VenvPython -m pytest
    if ($LASTEXITCODE -ne 0) { throw 'Pytest провален' }
}

# 3. Frontend lint, tests & production build
Write-Host "==> Frontend (React + Vite)" -ForegroundColor Cyan
Push-Location (Join-Path $Root 'frontend')
try {
    if (-not $SkipFrontendInstall) {
        npm ci
        if ($LASTEXITCODE -ne 0) { throw 'npm ci провален' }
    }
    if (-not $SkipTests) {
        npm run lint
        if ($LASTEXITCODE -ne 0) { throw 'ESLint провален' }
        npm test
        if ($LASTEXITCODE -ne 0) { throw 'Vitest провален' }
    }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'Vite build провален' }
}
finally {
    Pop-Location
}

# 4. PyInstaller (.exe + onedir)
Write-Host "==> PyInstaller" -ForegroundColor Cyan
& $VenvPython -m PyInstaller --noconfirm --clean InkFlowStudio.spec
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller провален' }

# 5. Smoke test of the frozen executable (windowed binary -> JSON report)
Write-Host "==> Smoke-тест собранного .exe" -ForegroundColor Cyan
$SmokeOut = Join-Path $Root 'dist\smoke-result.json'
if (Test-Path $SmokeOut) { Remove-Item $SmokeOut -Force }
$Proc = Start-Process -FilePath (Join-Path $Root 'dist\InkFlowStudio\InkFlowStudio.exe') `
    -ArgumentList @('--smoke', '--smoke-out', "`"$SmokeOut`"") -PassThru
if (-not $Proc.WaitForExit(60000)) {
    $Proc.Kill()
    throw 'Smoke-тест .exe превысил 60 секунд и был остановлен'
}
if (Test-Path $SmokeOut) { Get-Content $SmokeOut -Raw | Write-Host }
if ($Proc.ExitCode -ne 0 -or -not (Test-Path $SmokeOut)) {
    throw "Smoke-тест .exe провален (ExitCode=$($Proc.ExitCode))"
}
$Report = Get-Content $SmokeOut -Raw | ConvertFrom-Json
if (-not $Report.frontend_ok) { throw 'Frontend внутри .exe не отдаётся' }
Write-Host "    Smoke OK: $($Report.health.app_name) v$($Report.health.version)" -ForegroundColor Green

# 6. Portable ZIP
$ZipPath = Join-Path $Root 'dist\InkFlowStudio-portable-win-x64.zip'
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
Compress-Archive -Path (Join-Path $Root 'dist\InkFlowStudio\*') -DestinationPath $ZipPath -CompressionLevel Optimal

Write-Host ""
Write-Host "Готово:" -ForegroundColor Green
Write-Host "  Single-file : dist\InkFlowStudio.exe"
Write-Host "  Portable ZIP: dist\InkFlowStudio-portable-win-x64.zip"

# 7. Optional Inno Setup installer
if ($Installer) {
    $Iscc = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $Iscc) { throw 'Inno Setup 6 (ISCC.exe) не найден. Установите Inno Setup или опустите -Installer.' }
    & $Iscc (Join-Path $Root 'packaging\installer.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup провален' }
    Write-Host "  Installer   : dist\InkFlowStudio-Setup.exe" -ForegroundColor Green
}

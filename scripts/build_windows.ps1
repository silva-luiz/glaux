# Glaux - builds the Windows installer: dist\GlauxSetup-<version>.exe
#   powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
# Needs: scripts\setup_windows.ps1 already run (converted translation models) and Inno Setup 6
# (winget install JRSoftware.InnoSetup).
$ErrorActionPreference = "Stop"
$Version = "1.0.0"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
$Py = ".venv\Scripts\python.exe"

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what falhou (código $LASTEXITCODE)." } }

$Iscc = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) { throw "Inno Setup 6 não encontrado. Instale com: winget install JRSoftware.InnoSetup" }
if (-not (Test-Path $Py)) { throw "Ambiente .venv não encontrado. Rode scripts\setup_windows.ps1 primeiro." }

Step "Instalando ferramentas de build"
& $Py -m pip install --quiet -r requirements-dev.txt; Check "pip install"

Step "Preparando modelos"
& $Py scripts\fetch_models.py; Check "Preparação dos modelos"

Step "Rodando testes"
& $Py -m pytest tests -q; Check "Testes"

Step "Empacotando o app (PyInstaller)"
& $Py -m PyInstaller glaux.spec --noconfirm; Check "PyInstaller"

Step "Gerando o instalador (Inno Setup)"
& $Iscc /Q "/DAppVersion=$Version" installer\glaux.iss; Check "Inno Setup"

$Setup = Get-Item "dist\GlauxSetup-$Version.exe"
Step ("Pronto: {0} ({1:N0} MB)" -f $Setup.FullName, ($Setup.Length / 1MB))

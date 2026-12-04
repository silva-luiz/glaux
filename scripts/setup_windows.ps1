# Glaux - one-shot setup for Windows.
#   powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
# Safe to re-run: every step is skipped when already done.
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

# Translation models: Hugging Face id -> folder under models/
$Models = [ordered]@{
    "Helsinki-NLP/opus-mt-tc-big-en-pt"  = "models\opus-mt-en-ptbr"   # English -> Portuguese
    "Helsinki-NLP/opus-mt-tc-big-itc-itc" = "models\opus-mt-itc-ptbr"  # Spanish/French -> Portuguese
}

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

# 1. Python
Step "Checking Python"
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { throw "Python not found. Install Python 3.10+ from https://www.python.org/downloads/ (tick 'Add python.exe to PATH')." }
$ver = & python -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"
if ([version]$ver -lt [version]"3.10") { throw "Python $ver found; Glaux needs 3.10 or newer." }
Write-Host "Python $ver"

# 2. App environment
Step "Creating the app environment (.venv) and installing dependencies"
if (-not (Test-Path ".venv\Scripts\python.exe")) { python -m venv .venv }
& .venv\Scripts\python.exe -m pip install --quiet --upgrade pip
& .venv\Scripts\python.exe -m pip install --quiet -r requirements.txt

# 3. Translation models (one-time conversion to CTranslate2; needs PyTorch only while converting)
$missing = $Models.GetEnumerator() | Where-Object { -not (Test-Path (Join-Path $_.Value "model.bin")) }
if ($missing) {
    Step "Converting translation models (one time, downloads ~2.5 GB, takes 10-30 min)"
    # A short path is used on purpose: PyTorch's install exceeds Windows' 260-char path limit in deep folders.
    # Hugging Face's newer "Xet" downloader can stall at 0 bytes; the classic HTTP download is reliable.
    $env:HF_HUB_DISABLE_XET = "1"
    $cv = Join-Path $Root "_cv"
    if (-not (Test-Path "$cv\Scripts\python.exe")) { python -m venv $cv }
    & "$cv\Scripts\python.exe" -m pip install --quiet --upgrade pip
    & "$cv\Scripts\python.exe" -m pip install --quiet torch --index-url https://download.pytorch.org/whl/cpu
    & "$cv\Scripts\python.exe" -m pip install --quiet numpy transformers sentencepiece sacremoses ctranslate2
    foreach ($m in $missing) {
        Write-Host "Converting $($m.Key) -> $($m.Value)"
        & "$cv\Scripts\ct2-transformers-converter.exe" --model $m.Key --output_dir $m.Value `
            --quantization int8 --copy_files source.spm target.spm --force
        if ($LASTEXITCODE -ne 0) { throw "Conversion of $($m.Key) failed." }
    }
    Remove-Item -Recurse -Force $cv
} else {
    Step "Translation models already installed"
}

# 4. Icon and shortcuts
Step "Creating icon and shortcuts"
if (-not (Test-Path "assets\glaux.ico")) { & .venv\Scripts\python.exe make_icon.py }
& powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "create_windows_shortcuts.ps1")

Step "Done! Open 'Glaux' from the Desktop or the Start menu."
Write-Host "The speech model (~500 MB) downloads automatically the first time Glaux starts."

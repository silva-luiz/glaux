# Glaux - publishes a release to Cloudflare R2 and prints the public download links.
#   powershell -ExecutionPolicy Bypass -File scripts\upload_release.ps1 [-Version 1.1.0] [-BaseUrl https://...] [-File path ...]
# Default files: dist\GlauxSetup-<version>.exe and dist\Glaux-Guia-de-Instalacao-<version>.pdf.
# Needs: rclone (winget install Rclone.Rclone) and the R2 credentials in the user's environment
# (R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY). They are never written to disk or printed.
param(
    [string]$Version = "1.1.0",
    [string]$BaseUrl = "https://pub-84298af65514464ab82a8a3940f3e940.r2.dev",
    [string[]]$File,
    [string]$Bucket = "glaux-downloads",
    [switch]$Delete  # remove the given files from the bucket instead of uploading (used for test files)
)
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

# --- credentials: from this process, or from the user's saved variables ---------------------------
$creds = @{}
foreach ($name in "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY") {
    $value = [Environment]::GetEnvironmentVariable($name, "Process")
    if (-not $value) { $value = [Environment]::GetEnvironmentVariable($name, "User") }
    if (-not $value) { throw "Variável $name não definida. Veja a seção 'Publicar uma versão' do README." }
    $creds[$name] = $value
}

# --- rclone ------------------------------------------------------------------------------------------
$Rclone = (Get-Command rclone -ErrorAction SilentlyContinue).Source
if (-not $Rclone) {
    $Rclone = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter rclone.exe -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty FullName
}
if (-not $Rclone) { throw "rclone não encontrado. Instale com: winget install Rclone.Rclone" }

# rclone reads a remote named "r2" from these variables, for this process only (no config file).
$env:RCLONE_CONFIG_R2_TYPE = "s3"
$env:RCLONE_CONFIG_R2_PROVIDER = "Cloudflare"
$env:RCLONE_CONFIG_R2_ACCESS_KEY_ID = $creds["R2_ACCESS_KEY_ID"]
$env:RCLONE_CONFIG_R2_SECRET_ACCESS_KEY = $creds["R2_SECRET_ACCESS_KEY"]
$env:RCLONE_CONFIG_R2_ENDPOINT = "https://$($creds["R2_ACCOUNT_ID"]).r2.cloudflarestorage.com"
$env:RCLONE_CONFIG_R2_NO_CHECK_BUCKET = "true"  # the token only has access to objects, not to bucket settings

if (-not $File) {
    $File = @("dist\GlauxSetup-$Version.exe", "dist\Glaux-Guia-de-Instalacao-$Version.pdf")
}

$links = @()
foreach ($f in $File) {
    $name = Split-Path $f -Leaf
    if ($Delete) {
        Step "Removendo $name do bucket"
        & $Rclone deletefile "r2:$Bucket/$name"
        if ($LASTEXITCODE -ne 0) { throw "rclone deletefile falhou (código $LASTEXITCODE)." }
        continue
    }
    $item = Get-Item $f  # fails clearly if the file was not built
    Step ("Enviando {0} ({1:N0} MB)" -f $name, ($item.Length / 1MB))
    # Multipart upload in 64 MB chunks, retried by rclone if the connection drops.
    & $Rclone copyto $item.FullName "r2:$Bucket/$name" --s3-chunk-size 64M --s3-upload-concurrency 4 --retries 5 --progress --stats-one-line
    if ($LASTEXITCODE -ne 0) { throw "rclone copyto falhou (código $LASTEXITCODE)." }

    # Check what a buyer would get: the public link answers and serves the whole file.
    $url = "$($BaseUrl.TrimEnd('/'))/$name"
    $head = Invoke-WebRequest -Uri $url -Method Head -UseBasicParsing
    $remote = [int64]$head.Headers["Content-Length"]
    if ($remote -ne $item.Length) { throw "Tamanho no link público ($remote bytes) diferente do arquivo local ($($item.Length) bytes): $url" }
    Write-Host "  conferido pelo link público: $remote bytes"
    $links += $url
}

if ($links) {
    Step "Links para a área de membros da Hotmart"
    $links | ForEach-Object { Write-Host "  $_" }
}

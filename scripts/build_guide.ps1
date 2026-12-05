# Glaux - builds the customer installation guide: dist\Glaux-Guia-de-Instalacao-<version>.pdf
#   powershell -ExecutionPolicy Bypass -File scripts\build_guide.ps1 -Support "seu-contato@exemplo.com" [-Version 1.1.0]
# Run after scripts\build_windows.ps1: the guide shows the installer's SHA-256 (dist\GlauxSetup-<version>.exe.sha256.txt).
# Source: docs\guia\guia-de-instalacao.html, printed to PDF by Microsoft Edge (or Chrome) in headless mode.
param(
    [Parameter(Mandatory = $true)][string]$Support,
    [string]$Version = "1.1.0"
)
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

$HashFile = "dist\GlauxSetup-$Version.exe.sha256.txt"
if (-not (Test-Path $HashFile)) { throw "Não achei $HashFile. Rode scripts\build_windows.ps1 -Version $Version primeiro." }
$Hash = ((Get-Content $HashFile -Raw).Trim() -split "\s+")[0]

$Browser = @(
    "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Browser) { throw "Microsoft Edge ou Google Chrome não encontrado: um deles é usado para gerar o PDF." }

$html = [IO.File]::ReadAllText("$Root\docs\guia\guia-de-instalacao.html", [Text.Encoding]::UTF8)
$html = $html.Replace("{{VERSAO}}", $Version).Replace("{{SHA256}}", $Hash).Replace("{{SUPORTE}}", [Net.WebUtility]::HtmlEncode($Support))
if ($html.Contains("{{")) { throw "O guia ainda tem um campo {{...}} sem valor." }

$Tmp = Join-Path $env:TEMP "glaux-guia-$Version.html"
[IO.File]::WriteAllText($Tmp, $html, (New-Object Text.UTF8Encoding $true))
$Pdf = Join-Path $Root "dist\Glaux-Guia-de-Instalacao-$Version.pdf"
if (Test-Path $Pdf) { Remove-Item $Pdf }

# A separate profile folder keeps a running browser window from swallowing the headless call.
$Profile = Join-Path $env:TEMP "glaux-guia-browser"
$p = Start-Process -FilePath $Browser -Wait -PassThru -WindowStyle Hidden -ArgumentList @(
    "--headless", "--disable-gpu", "--no-pdf-header-footer", "--user-data-dir=`"$Profile`"",
    "--print-to-pdf=`"$Pdf`"", "`"file:///$($Tmp.Replace('\', '/'))`"")
Remove-Item $Tmp
if (-not (Test-Path $Pdf)) { throw "O navegador não gerou o PDF (código $($p.ExitCode))." }
$item = Get-Item $Pdf
Write-Host ("Pronto: {0} ({1:N1} MB)" -f $item.FullName, ($item.Length / 1MB))

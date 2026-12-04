# Creates "Glaux" shortcuts (with the owl icon) on the Desktop and in the Start menu.
# They run the app with pythonw.exe, so no console window shows up.
$Root = Split-Path $PSScriptRoot -Parent
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))) {
    $path = Join-Path $folder "Glaux.lnk"
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = Join-Path $Root ".venv\Scripts\pythonw.exe"
    $lnk.Arguments = "app.py"
    $lnk.WorkingDirectory = $Root
    $lnk.IconLocation = (Join-Path $Root "assets\glaux.ico") + ",0"
    $lnk.Description = "Glaux - live English/Spanish to Brazilian Portuguese captions"
    $lnk.Save()
    Write-Host "Shortcut created: $path"
}

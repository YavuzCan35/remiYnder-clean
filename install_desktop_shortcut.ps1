$desktopFolder = [Environment]::GetFolderPath("Desktop")
$shortcutPath = Join-Path $desktopFolder "Nebula Mission Console.lnk"
$legacyShortcut = Join-Path $desktopFolder "DailyReminderGuiLauncher.cmd - Kısayol.lnk"
$appFolder = $PSScriptRoot
$startVbs = Join-Path $appFolder "start_app.vbs"
$wscriptExe = Join-Path $env:WINDIR "System32\wscript.exe"

if (-not (Test-Path $startVbs)) {
    Write-Error "start_app.vbs not found in $appFolder"
    exit 1
}

if (-not (Test-Path $wscriptExe)) {
    Write-Error "wscript.exe not found in $env:WINDIR\System32"
    exit 1
}

foreach ($oldShortcut in @($legacyShortcut, $shortcutPath)) {
    if (Test-Path $oldShortcut) {
        Remove-Item -LiteralPath $oldShortcut -Force
    }
}

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $wscriptExe
$shortcut.Arguments = "`"$startVbs`""
$shortcut.WorkingDirectory = $appFolder
$shortcut.WindowStyle = 1
$shortcut.Description = "Launch Nebula Mission Console"
$shortcut.IconLocation = "$wscriptExe,0"
$shortcut.Save()

Write-Host "Desktop shortcut installed:"
Write-Host $shortcutPath

$startupFolder = [Environment]::GetFolderPath("Startup")
$launcherFile = Join-Path $startupFolder "DailyReminderGuiLauncher.vbs"
$legacyLauncher = Join-Path $startupFolder "DailyReminderGuiLauncher.cmd"
$appFolder = $PSScriptRoot
$startVbs = Join-Path $appFolder "start_app.vbs"

if (-not (Test-Path $startVbs)) {
    Write-Error "start_app.vbs not found in $appFolder"
    exit 1
}

if (Test-Path $legacyLauncher) {
    Remove-Item $legacyLauncher -Force
}

$content = @"
Set oShell = CreateObject("WScript.Shell")
oShell.CurrentDirectory = "$appFolder"
oShell.Run Chr(34) & "$startVbs" & Chr(34), 0, False
"@

Set-Content -Path $launcherFile -Value $content -Encoding Ascii
Write-Host "Startup launcher installed:"
Write-Host $launcherFile

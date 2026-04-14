$startupFolder = [Environment]::GetFolderPath("Startup")
$launcherFiles = @(
    (Join-Path $startupFolder "DailyReminderGuiLauncher.vbs"),
    (Join-Path $startupFolder "DailyReminderGuiLauncher.cmd")
)

$removed = $false
foreach ($launcherFile in $launcherFiles) {
    if (Test-Path $launcherFile) {
        Remove-Item $launcherFile -Force
        Write-Host "Startup launcher removed:"
        Write-Host $launcherFile
        $removed = $true
    }
}

if (-not $removed) {
    Write-Host "No startup launcher found at:"
    $launcherFiles | ForEach-Object { Write-Host $_ }
}

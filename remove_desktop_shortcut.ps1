$desktopFolder = [Environment]::GetFolderPath("Desktop")
$shortcutFiles = @(
    (Join-Path $desktopFolder "Nebula Mission Console.lnk"),
    (Join-Path $desktopFolder "DailyReminderGuiLauncher.cmd - Kısayol.lnk")
)

$removed = $false
foreach ($shortcutFile in $shortcutFiles) {
    if (Test-Path $shortcutFile) {
        Remove-Item -LiteralPath $shortcutFile -Force
        Write-Host "Desktop shortcut removed:"
        Write-Host $shortcutFile
        $removed = $true
    }
}

if (-not $removed) {
    Write-Host "No desktop shortcut found at:"
    $shortcutFiles | ForEach-Object { Write-Host $_ }
}

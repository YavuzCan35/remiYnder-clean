$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$appScript = Join-Path $scriptDir "daily_productivity_app.py"
$projectPythonw = Join-Path $scriptDir ".conda-env\pythonw.exe"
$projectPython = Join-Path $scriptDir ".conda-env\python.exe"
$projectQtPluginDir = Join-Path $scriptDir ".conda-env\Lib\site-packages\PySide6\plugins"
$projectVenvPythonw = Join-Path $scriptDir ".venv\Scripts\pythonw.exe"
$projectVenvPython = Join-Path $scriptDir ".venv\Scripts\python.exe"
$projectVenvQtPluginDir = Join-Path $scriptDir ".venv\Lib\site-packages\PySide6\plugins"

Set-Location $scriptDir
$env:PYTHONNOUSERSITE = "1"

$selfUpdateScript = Join-Path $scriptDir "self_update.ps1"
if (Test-Path $selfUpdateScript) {
    try {
        & powershell -NoProfile -ExecutionPolicy Bypass -File $selfUpdateScript -Quiet | Out-Null
    } catch {
    }
}

if (Test-Path (Join-Path $projectQtPluginDir "platforms")) {
    $env:QT_PLUGIN_PATH = $projectQtPluginDir
    $env:QT_QPA_PLATFORM_PLUGIN_PATH = Join-Path $projectQtPluginDir "platforms"
}

if (-not $env:QT_PLUGIN_PATH -and (Test-Path (Join-Path $projectVenvQtPluginDir "platforms"))) {
    $env:QT_PLUGIN_PATH = $projectVenvQtPluginDir
    $env:QT_QPA_PLATFORM_PLUGIN_PATH = Join-Path $projectVenvQtPluginDir "platforms"
}

$qtPluginDir = Join-Path $env:USERPROFILE "anaconda3\Lib\site-packages\PySide6\plugins"
if (-not $env:QT_PLUGIN_PATH -and (Test-Path (Join-Path $qtPluginDir "platforms"))) {
    $env:QT_PLUGIN_PATH = $qtPluginDir
    $env:QT_QPA_PLATFORM_PLUGIN_PATH = Join-Path $qtPluginDir "platforms"
}

if (Test-Path $projectPythonw) {
    Start-Process -FilePath $projectPythonw -ArgumentList "`"$appScript`"" -WindowStyle Hidden
    exit 0
}

if (Test-Path $projectPython) {
    Start-Process -FilePath $projectPython -ArgumentList "`"$appScript`"" -WindowStyle Hidden
    exit 0
}

if (Test-Path $projectVenvPythonw) {
    Start-Process -FilePath $projectVenvPythonw -ArgumentList "`"$appScript`"" -WindowStyle Hidden
    exit 0
}

if (Test-Path $projectVenvPython) {
    Start-Process -FilePath $projectVenvPython -ArgumentList "`"$appScript`"" -WindowStyle Hidden
    exit 0
}

$condaPythonw = Join-Path $env:USERPROFILE "anaconda3\pythonw.exe"
$condaPython = Join-Path $env:USERPROFILE "anaconda3\python.exe"
if (Test-Path $condaPythonw) {
    Start-Process -FilePath $condaPythonw -ArgumentList "`"$appScript`"" -WindowStyle Hidden
    exit 0
}

if (Test-Path $condaPython) {
    Start-Process -FilePath $condaPython -ArgumentList "`"$appScript`"" -WindowStyle Hidden
    exit 0
}

$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if ($pythonCmd) {
    Start-Process -FilePath $pythonCmd.Source -ArgumentList "`"$appScript`"" -WindowStyle Hidden
    exit 0
}

$pyCmd = Get-Command py -ErrorAction SilentlyContinue
if ($pyCmd) {
    $pywCmd = Get-Command pyw -ErrorAction SilentlyContinue
    if ($pywCmd) {
        Start-Process -FilePath $pywCmd.Source -ArgumentList "-3 `"$appScript`"" -WindowStyle Hidden
        exit 0
    }
    Start-Process -FilePath $pyCmd.Source -ArgumentList "-3 `"$appScript`"" -WindowStyle Hidden
    exit 0
}

Write-Error "Python executable not found. Install Python or update start_app.ps1 with your interpreter path."
exit 1

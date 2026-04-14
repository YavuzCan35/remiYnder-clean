@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"
set "APP_SCRIPT=%SCRIPT_DIR%daily_productivity_app.py"
set "PROJECT_PY=%SCRIPT_DIR%.conda-env\python.exe"
set "PROJECT_PYW=%SCRIPT_DIR%.conda-env\pythonw.exe"
set "PROJECT_QT_PLUGIN_DIR=%SCRIPT_DIR%.conda-env\Lib\site-packages\PySide6\plugins"
set "PROJECT_VENV_PY=%SCRIPT_DIR%.venv\Scripts\python.exe"
set "PROJECT_VENV_PYW=%SCRIPT_DIR%.venv\Scripts\pythonw.exe"
set "PROJECT_VENV_QT_PLUGIN_DIR=%SCRIPT_DIR%.venv\Lib\site-packages\PySide6\plugins"
set "CONDA_PY=%USERPROFILE%\anaconda3\python.exe"
set "CONDA_PYW=%USERPROFILE%\anaconda3\pythonw.exe"
set "QT_PLUGIN_DIR=%USERPROFILE%\anaconda3\Lib\site-packages\PySide6\plugins"
set "PYTHONNOUSERSITE=1"

if exist "%SCRIPT_DIR%self_update.ps1" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%self_update.ps1" -Quiet >nul 2>&1
)

if exist "%PROJECT_QT_PLUGIN_DIR%\platforms" (
    set "QT_PLUGIN_PATH=%PROJECT_QT_PLUGIN_DIR%"
    set "QT_QPA_PLATFORM_PLUGIN_PATH=%PROJECT_QT_PLUGIN_DIR%\platforms"
)

if not defined QT_PLUGIN_PATH if exist "%PROJECT_VENV_QT_PLUGIN_DIR%\platforms" (
    set "QT_PLUGIN_PATH=%PROJECT_VENV_QT_PLUGIN_DIR%"
    set "QT_QPA_PLATFORM_PLUGIN_PATH=%PROJECT_VENV_QT_PLUGIN_DIR%\platforms"
)

if not defined QT_PLUGIN_PATH if exist "%QT_PLUGIN_DIR%\platforms" (
    set "QT_PLUGIN_PATH=%QT_PLUGIN_DIR%"
    set "QT_QPA_PLATFORM_PLUGIN_PATH=%QT_PLUGIN_DIR%\platforms"
)

if exist "%PROJECT_PYW%" (
    start "" "%PROJECT_PYW%" "%APP_SCRIPT%"
    exit /b 0
)

if exist "%PROJECT_PY%" (
    start "" "%PROJECT_PY%" "%APP_SCRIPT%"
    exit /b 0
)

if exist "%PROJECT_VENV_PYW%" (
    start "" "%PROJECT_VENV_PYW%" "%APP_SCRIPT%"
    exit /b 0
)

if exist "%PROJECT_VENV_PY%" (
    start "" "%PROJECT_VENV_PY%" "%APP_SCRIPT%"
    exit /b 0
)

if exist "%CONDA_PYW%" (
    start "" "%CONDA_PYW%" "%APP_SCRIPT%"
    exit /b 0
)

if exist "%CONDA_PY%" (
    start "" "%CONDA_PY%" "%APP_SCRIPT%"
    exit /b 0
)

where py >nul 2>&1
if %errorlevel%==0 (
    start "" pyw -3 "%APP_SCRIPT%"
    exit /b 0
)

start "" pythonw "%APP_SCRIPT%"

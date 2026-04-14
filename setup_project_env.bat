@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%setup_project_env.ps1" %*
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
    echo Project environment setup failed.
    echo Read the log: "%SCRIPT_DIR%setup_project_env.log"
) else (
    echo Project environment setup finished.
)
echo.
pause
exit /b %EXIT_CODE%

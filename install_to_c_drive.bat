@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%install_to_c_drive.ps1" %*
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
    echo Installation failed.
    echo Read the log: "%SCRIPT_DIR%install_to_c_drive.log"
) else (
    echo Installation finished.
)
echo.
pause
exit /b %EXIT_CODE%

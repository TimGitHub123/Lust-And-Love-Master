@echo off
setlocal
cd /d "%~dp0"

if not exist "%~dp0.venv\Scripts\python.exe" (
    echo [ERROR] .venv not found. Run install.bat first.
    pause
    exit /b 1
)

set "TUNA_SUBDOMAIN=%~1"

start "Lust & Love Master - Server" powershell -NoExit -NoProfile -ExecutionPolicy Bypass -Command "$Host.UI.RawUI.WindowTitle = 'Lust & Love Master - Server'; & '.\.venv\Scripts\Activate.ps1'; python run.py"

timeout /t 3 /nobreak >nul

if not "%TUNA_SUBDOMAIN%"=="" (
    start "Lust & Love Master - Tuna Tunnel" powershell -NoExit -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\tuna_tunnel.ps1" -Subdomain "%TUNA_SUBDOMAIN%"
) else (
    start "Lust & Love Master - Tuna Tunnel" powershell -NoExit -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\tuna_tunnel.ps1"
)

endlocal
exit /b 0

@echo off
TITLE Indian Stock Market Quant Platform - Windows Installer
echo ============================================================
echo   INSTALLING NSE QUANT RESEARCH ^& PAPER-TRADING PLATFORM
echo ============================================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup_windows.ps1"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Installation encountered an issue. Review the message above.
    pause
    exit /b %ERRORLEVEL%
)
pause

@echo off
setlocal enabledelayedexpansion
TITLE QuantPulse India - Single Launcher

set "APP_DIR=%~dp0"
if "%APP_DIR:~-1%"=="\" set "APP_DIR=%APP_DIR:~0,-1%"
for %%I in ("%APP_DIR%\..") do set "PARENT_DIR=%%~fI"

:: Locate Python (.venv in parent folder, .venv in app folder, or global python)
set "PY_EXE="
if exist "%PARENT_DIR%\.venv\Scripts\python.exe" set "PY_EXE=%PARENT_DIR%\.venv\Scripts\python.exe"
if not defined PY_EXE if exist "%APP_DIR%\.venv\Scripts\python.exe" set "PY_EXE=%APP_DIR%\.venv\Scripts\python.exe"
if not defined PY_EXE set "PY_EXE=python"

cd /d "%APP_DIR%"

:: Check if port 8501 is already in use
netstat -ano | findstr ":8501 " | findstr "LISTENING" >nul 2>&1
if %ERRORLEVEL%==0 (
    echo.
    echo [QuantPulse] Server is ALREADY running on port 8501.
    choice /C ROQ /N /M "Press [R] to Restart server, [O] to Open browser, or [Q] to Quit: "
    if errorlevel 3 exit /b 0
    if errorlevel 2 (
        start "" "https://127.0.0.1:8501/"
        exit /b 0
    )
    if errorlevel 1 (
        echo Stopping existing server on port 8501...
        for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":8501 " ^| findstr "LISTENING"') do (
            taskkill /PID %%P /F >nul 2>&1
        )
        timeout /t 2 /nobreak >nul
    )
)

:: Check if cryptography/uvicorn are installed; install requirements if missing
"%PY_EXE%" -c "import cryptography, uvicorn, fastapi" >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo Installing/updating required packages...
    "%PY_EXE%" -m pip install -r "%APP_DIR%\requirements.txt"
    if %ERRORLEVEL% NEQ 0 (
        echo [ERROR] Dependency installation failed.
        pause
        exit /b 1
    )
)

echo.
echo Starting QuantPulse India (HTTPS: https://127.0.0.1:8501/)...
"%PY_EXE%" "%APP_DIR%\run.py"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Server exited with an error. Check storage\platform.log for details.
    pause
)

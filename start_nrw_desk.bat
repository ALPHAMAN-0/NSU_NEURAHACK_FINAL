@echo off
setlocal
cd /d "%~dp0"

set "PY=C:\Python314\python.exe"
if not exist "%PY%" set "PY=python"

set "NRW_HOST=127.0.0.1"
set "NRW_PORT=8000"

echo [1/2] Loading clean Data_Pack baseline and 27-day synthetic history...
"%PY%" -m app.ingest --reset
if errorlevel 1 (
    echo [ERROR] Baseline ingest failed.
    pause
    exit /b 1
)

echo [2/2] Starting Dhaka NRW Desk on http://%NRW_HOST%:%NRW_PORT%/ ...
echo Press Ctrl+C in this window to stop the server.
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start http://%NRW_HOST%:%NRW_PORT%/"
"%PY%" -m app

if errorlevel 1 (
    echo [ERROR] Server exited unexpectedly.
    pause
    exit /b 1
)

@echo off
REM NRW Command Platform -- native launcher for Windows (no Docker).
REM
REM   run.bat            load the baseline if needed, then serve
REM   run.bat ingest     load the baseline and exit
REM   run.bat reset      rebuild the database from the Data_Pack
REM   run.bat verify     run every verification gate
REM
REM The problem statement asks for "reproducible launch with one
REM documented command or short documented sequence". Docker Compose is
REM the primary answer; this script is the fallback for a Windows
REM machine with no Docker.

setlocal enabledelayedexpansion

set "REPO_ROOT=%~dp0"
cd /d "%REPO_ROOT%"

set "VENV=%REPO_ROOT%.venv"
if "%NRW_PORT%"=="" set "NRW_PORT=8000"

where python >nul 2>nul
if errorlevel 1 (
    echo error: no python interpreter found on PATH
    exit /b 1
)

REM -- 1. virtual environment ------------------------------------------------
if not exist "%VENV%" (
    echo.
    echo ==^> creating the virtual environment
    python -m venv "%VENV%"
    if errorlevel 1 exit /b 1
)

call "%VENV%\Scripts\activate.bat"

REM -- 2. the dependencies ---------------------------------------------------
echo.
echo ==^> installing the dependencies
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt

REM -- 3. the Data_Pack ------------------------------------------------------
echo.
echo ==^> locating the Data_Pack
python docker\stage_data_pack.py

REM -- 4. the command --------------------------------------------------------
set "CMD=%~1"
if "%CMD%"=="" set "CMD=serve"

if /i "%CMD%"=="serve" (
    echo.
    echo ==^> loading the baseline if the database is empty
    python -m app.ingest.loader
    echo.
    echo ==^> starting the platform on http://localhost:%NRW_PORT%
    echo     operator UI:  http://localhost:%NRW_PORT%
    echo     health check:  curl http://127.0.0.1:%NRW_PORT%/api/health
    echo.
    set "NRW_PORT=%NRW_PORT%"
    python -m app.api.main
    goto :eof
)

if /i "%CMD%"=="ingest" (
    echo.
    echo ==^> loading the baseline
    python -m app.ingest.loader
    goto :eof
)

if /i "%CMD%"=="reset" (
    echo.
    echo ==^> rebuilding the database from the Data_Pack
    del /q data\nrw.db data\nrw.db-wal data\nrw.db-shm 2>nul
    python -m app.ingest.loader
    goto :eof
)

if /i "%CMD%"=="verify" (
    echo.
    echo ==^> running the verification gates
    set "STATUS=0"
    for %%G in (app.ingest.verify_phase1 app.fusion.verify_fusion app.roles.verify_nlp app.api.verify_api app.web.verify_ui app.resilience.verify_resilience app.ingest.verify_incidents app.ingest.verify_containment) do (
        echo.
        echo --- %%G ---
        python -m %%G
        if errorlevel 1 set "STATUS=1"
    )
    exit /b %STATUS%
)

echo usage: run.bat [serve^|ingest^|reset^|verify]
exit /b 2

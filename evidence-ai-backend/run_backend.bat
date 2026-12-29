@echo off
title EvidenceAI Backend Server (FastAPI)
color 0A
echo ========================================================
echo  Starting EvidenceAI FastAPI Backend Server
echo  Intelligence You Can Verify
echo ========================================================
echo.

cd /d "%~dp0"
set "PYTHONPATH=%~dp0;%~dp0.venv\Lib\site-packages;%PYTHONPATH%"

echo Checking Python virtual environment...
if exist ".venv\Scripts\python.exe" (
    echo Using local .venv Python: .venv\Scripts\python.exe
    ".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
) else (
    echo Local .venv not found, trying system Python...
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
)

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Backend process terminated with error code %ERRORLEVEL%.
)
echo.
pause

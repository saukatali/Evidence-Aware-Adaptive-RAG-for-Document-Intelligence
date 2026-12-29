@echo off
title EvidenceAI Frontend UI (React + Vite)
color 0B
echo ========================================================
echo  Starting EvidenceAI React Frontend Dev Server
echo  Intelligence You Can Verify
echo ========================================================
echo.

cd /d "%~dp0"

echo Launching Vite development server...
call npm run dev

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Frontend process terminated with error code %ERRORLEVEL%.
)
echo.
pause

@echo off
title DStretch x ImageJ Studio Launcher
cd /d "%~dp0"
echo ============================================================
echo   DStretch v8.02 x ImageJ 1.51j Studio
echo   Starting unified web application...
echo ============================================================
python src\launcher.py
if errorlevel 1 (
    echo.
    echo [ERROR] Failed to launch DStretch x ImageJ Studio.
    pause
)

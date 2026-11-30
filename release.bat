@echo off
title Oculo - Otomatik Git Push ve Release
cd /d "%~dp0"

if exist "venv\Scripts\python.exe" (
    venv\Scripts\python.exe release.py %*
) else (
    python release.py %*
)

pause

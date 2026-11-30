@echo off
title Oculo - Tek Tikla EXE Olusturucu
echo ==================================================
echo         OCULO - Standalone EXE Paketi Olusturuluyor
echo ==================================================
cd /d "%~dp0"

if exist "venv\Scripts\python.exe" (
    venv\Scripts\python.exe build.py
) else (
    python build.py
)

pause

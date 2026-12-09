@echo off
setlocal
cd /d "%~dp0"
title Soul Link Manager V4.2
where py >nul 2>nul
if not errorlevel 1 (
    py -3 "%~dp0app\manager.py"
    if errorlevel 1 pause
    exit /b
)
where python >nul 2>nul
if not errorlevel 1 (
    python "%~dp0app\manager.py"
    if errorlevel 1 pause
    exit /b
)
echo Python 3.10 oder neuer wurde nicht gefunden.
echo Installiere Python von https://www.python.org/downloads/windows/
echo Aktiviere bei der Installation Add Python to PATH.
pause

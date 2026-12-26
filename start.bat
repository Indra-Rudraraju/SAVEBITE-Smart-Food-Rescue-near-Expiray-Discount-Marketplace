@echo off
rem Double-click to run SaveBite. No passwords or setup needed.
cd /d "%~dp0"
title SaveBite
if not exist ".venv\Scripts\python.exe" (
    echo Installing SaveBite. This happens once and needs the internet...
    py -3 -m venv .venv || python -m venv .venv || goto failed
)
if not exist ".venv\installed.txt" (
    ".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt || goto failed
    echo ok> ".venv\installed.txt"
)
".venv\Scripts\python.exe" start.py %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo SaveBite could not start. The message above says why.
pause
exit /b 1

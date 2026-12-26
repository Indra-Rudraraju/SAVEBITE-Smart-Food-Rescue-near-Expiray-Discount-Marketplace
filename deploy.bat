@echo off
rem Puts SaveBite online. See docs/hosting.md first.
cd /d "%~dp0"
title Put SaveBite online
if exist ".venv\Scripts\python.exe" (".venv\Scripts\python.exe" deploy.py %*) else (py -3 deploy.py %*)
pause

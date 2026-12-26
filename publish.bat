@echo off
title Update the online page
cd /d "%~dp0backend"
if not exist "..\.venv\Scripts\python.exe" (
  echo   Run start.bat once first.
  pause
  exit /b 1
)
..\.venv\Scripts\python -m pip install --quiet --disable-pip-version-check -r requirements.txt
..\.venv\Scripts\python -m app.publish_now
pause

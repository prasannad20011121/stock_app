@echo off
setlocal
title Stock Analyser
cd /d "%~dp0"
rem autostart.bat starts the app this way: without opening the browser
if /i "%~1"=="background" set "NO_BROWSER=1"

set "PY="
for %%P in ("py -3" "python") do if not defined PY (
  %%~P -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=%%~P"
)
if not defined PY if not exist ".venv\Scripts\python.exe" (
  echo.
  echo   Python 3.11 or newer is needed. It is free:
  echo   1. Open https://www.python.org/downloads/ and install Python.
  echo   2. In the installer, tick "Add python.exe to PATH".
  echo   3. Double-click start.bat again.
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo   Setting up for the first time. This takes a minute or two...
  %PY% -m venv .venv || goto failed
)
fc /b backend\requirements.txt .venv\installed.txt >nul 2>nul || (
  echo   Installing what the app needs...
  .venv\Scripts\python -m pip install --quiet --disable-pip-version-check -r backend\requirements.txt || goto failed
  copy /y backend\requirements.txt .venv\installed.txt >nul
)

cd backend
..\.venv\Scripts\python -m app
if errorlevel 1 pause
exit /b

:failed
echo.
echo   Setup did not finish. Check your internet connection and try again.
echo   If it keeps failing, delete the .venv folder and start again.
echo.
pause
exit /b 1

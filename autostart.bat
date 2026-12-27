@echo off
setlocal
title Start Stock Analyser with Windows
set "APP=%~dp0"
set "LINK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Stock Analyser.lnk"
set "ASKED="

if /i "%~1"=="on" goto on
if /i "%~1"=="off" goto off
set "ASKED=yes"
echo.
if exist "%LINK%" goto askoff
echo   At present you start Stock Analyser yourself, with start.bat.
choice /c YN /m "  Start it by itself when you sign in to Windows"
if errorlevel 2 exit /b 0
goto on

:askoff
echo   Stock Analyser starts by itself when you sign in to Windows.
choice /c YN /m "  Turn this off"
if errorlevel 2 exit /b 0
goto off

:on
rem conhost is the classic console window. Windows Terminal would ignore "minimised".
powershell -NoProfile -Command "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK); $q = [string][char]34; $s.TargetPath = $env:SystemRoot + '\System32\conhost.exe'; $s.Arguments = 'cmd.exe /c ' + $q + $q + $env:APP + 'start.bat' + $q + ' background' + $q; $s.WorkingDirectory = $env:APP; $s.WindowStyle = 7; $s.Description = 'Starts Stock Analyser in a minimised window'; $s.Save()"
if not exist "%LINK%" (
  echo.
  echo   This did not work. You can still start the app with start.bat.
  if defined ASKED pause
  exit /b 1
)
echo.
echo   ON. Stock Analyser starts in a minimised window when you sign in to Windows.
echo   To see it, double-click start.bat or open http://127.0.0.1:8000 in your browser.
echo   If you move this folder, run autostart.bat again.
echo.
if defined ASKED pause
exit /b 0

:off
if exist "%LINK%" del "%LINK%"
echo.
echo   OFF. Start the app yourself with start.bat.
echo.
if defined ASKED pause
exit /b 0

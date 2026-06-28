@echo off
REM CarbonCraft Office Print Bridge — install as a Windows Scheduled Task that
REM starts automatically every time you log in (no need to double-click).
REM
REM Run this file ONCE, as the user who will be logged in at the office PC.
REM It auto-detects python and this folder. To remove later:
REM     schtasks /Delete /TN "CarbonCraftPrintBridge" /F

setlocal
cd /d "%~dp0"

REM Find pythonw.exe (runs without a console window); fall back to python.exe.
for /f "delims=" %%P in ('where pythonw.exe 2^>nul') do set "PYW=%%P" & goto :found
for /f "delims=" %%P in ('where python.exe 2^>nul') do set "PYW=%%P" & goto :found
echo ERROR: Python not found on PATH. Install Python 3 first (python.org).
pause
exit /b 1

:found
set "SCRIPT=%~dp0print_bridge.py"
set "CONF=%~dp0config.ini"

echo Installing scheduled task "CarbonCraftPrintBridge"...
schtasks /Create /TN "CarbonCraftPrintBridge" /SC ONLOGON /RL LIMITED /F ^
  /TR "\"%PYW%\" \"%SCRIPT%\" \"%CONF%\""

if %ERRORLEVEL%==0 (
  echo.
  echo Installed. Starting it now...
  schtasks /Run /TN "CarbonCraftPrintBridge"
  echo Done. The bridge will start automatically at every login.
) else (
  echo Failed to install the scheduled task.
)
pause

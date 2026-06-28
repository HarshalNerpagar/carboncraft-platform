@echo off
REM CarbonCraft Office Print Bridge — manual start (double-click to run).
REM Keep this window open while you print. Close it to stop the bridge.
cd /d "%~dp0"
echo Starting CarbonCraft print bridge...  (press Ctrl+C to stop)
python print_bridge.py config.ini
echo.
echo Bridge stopped.
pause

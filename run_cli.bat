@echo off
python main.py %*
if errorlevel 1 echo.
if errorlevel 1 echo Dell Firmware Analyzer exited with an error. Review the message above.
pause

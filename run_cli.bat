@echo off
python main.py %*
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo Dell Firmware Analyzer exited with code %EXIT_CODE%. Review the message above.
    pause
)
exit /b %EXIT_CODE%

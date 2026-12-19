@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
    echo Python Launcher was not found. Install Python 3.12, 3.13, or 3.14 from python.org and enable the launcher.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    py -3.14 -m venv .venv 2>nul
    if errorlevel 1 py -3.13 -m venv .venv 2>nul
    if errorlevel 1 py -3.12 -m venv .venv
    if errorlevel 1 (
        echo Could not create the virtual environment. Install Python 3.12, 3.13, or 3.14 and try again.
        pause
        exit /b 1
    )
)

.venv\Scripts\python.exe -c "import sys; raise SystemExit(0 if (3, 12) <= sys.version_info[:2] <= (3, 14) else 1)"
if errorlevel 1 (
    echo The existing .venv must use Python 3.12, 3.13, or 3.14. Remove .venv and run this launcher again.
    pause
    exit /b 1
)

echo Checking application dependencies...
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
    echo Dependency installation failed. Check your internet connection and try again.
    pause
    exit /b 1
)

.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo Dell Firmware Analyzer exited with code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%

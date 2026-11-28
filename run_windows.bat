@echo off
rem TRACON 2026 launcher for Windows 10/11
cd /d "%~dp0"
set PY=python
where py >nul 2>nul
if %errorlevel%==0 set PY=py -3
if not exist ".venv\Scripts\python.exe" (
    echo Creating Python environment...
    %PY% -m venv .venv
    if errorlevel 1 goto nopy
)
if not exist ".venv\installed.txt" (
    echo Installing pygame-ce...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto fail
    echo ok> ".venv\installed.txt"
)
".venv\Scripts\python.exe" main.py %*
goto end
:nopy
echo.
echo Python 3.10 or newer was not found.
echo Install it from https://www.python.org/downloads/  (tick "Add python.exe to PATH"), then run this again.
pause
goto end
:fail
echo.
echo Package install failed - check your internet connection and try again.
pause
:end

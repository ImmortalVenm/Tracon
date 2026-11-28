@echo off
rem ==================================================================
rem  TRACON 2026 - build the Windows installer (setup.exe)
rem  Needs: Python 3.10+ and Inno Setup 6 or 7 (free, jrsoftware.org)
rem  Result: Output\TRACON2026-Setup-<version>.exe
rem ==================================================================
setlocal
cd /d "%~dp0"

set PY=python
where py >nul 2>nul
if %errorlevel%==0 set PY=py -3

echo.
echo [1/5] Build environment
if not exist ".venv-build\Scripts\python.exe" (
    %PY% -m venv .venv-build
    if errorlevel 1 goto nopy
)
set VPY=.venv-build\Scripts\python.exe

echo.
echo [2/5] Installing pygame-ce, PyInstaller and the optional extras (chart backdrop, voice)
"%VPY%" -m pip install --upgrade pip
"%VPY%" -m pip install -r requirements.txt pyinstaller rasterio pyttsx3
if errorlevel 1 goto fail

echo.
echo [3/5] Self-test (2 simulated minutes, no window)
"%VPY%" main.py --test 120 >nul
if errorlevel 1 goto testfail

echo.
echo [4/5] Packaging with PyInstaller (takes a few minutes)
"%VPY%" -m PyInstaller packaging\tracon.spec --noconfirm --clean
if errorlevel 1 goto fail
if not exist "dist\TRACON2026\TRACON2026.exe" goto fail

echo.
echo [5/5] Making the installer with Inno Setup
set "ISCC="
if exist "%ProgramFiles%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC goto noinno

for /f "delims=" %%v in ('%VPY% -c "import tracon; print(tracon.__version__)"') do set "VER=%%v"
"%ISCC%" /DAppVersion=%VER% packaging\installer.iss
if errorlevel 1 goto fail

echo.
echo ==================================================================
echo  DONE:  Output\TRACON2026-Setup-%VER%.exe
echo  (The game itself, without installer, is in dist\TRACON2026\)
echo ==================================================================
start "" "Output"
pause
goto end

:nopy
echo.
echo Python 3.10+ was not found. Install it from https://www.python.org/downloads/
echo (tick "Add python.exe to PATH"), then run this again.
pause
goto end

:noinno
echo.
echo PyInstaller finished - the game is in dist\TRACON2026\TRACON2026.exe
echo To make the setup.exe, install Inno Setup (free) from https://jrsoftware.org/isdl.php
echo then run this script again.
start "" "dist\TRACON2026"
pause
goto end

:testfail
echo.
echo The self-test failed - run   .venv-build\Scripts\python.exe main.py --test 120   to see why.
pause
goto end

:fail
echo.
echo Build failed - scroll up for the first error message.
pause

:end
endlocal

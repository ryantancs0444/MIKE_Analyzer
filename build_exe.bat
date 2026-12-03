@echo off
REM build_exe.bat - builds the standalone Windows .exe
REM Run this ON WINDOWS, from inside the mike_ctk folder.

setlocal enabledelayedexpansion

echo ============================================
echo  MIKE Analyzer - building standalone .exe
echo ============================================
echo.

REM --- Find a real Python, avoiding the Windows Store "python.exe" stub ---
REM That stub exists even when no Python is installed - it just prints
REM "Python was not found; run without arguments to install from the
REM Microsoft Store..." and does nothing useful. We check the ACTUAL
REM output of --version rather than trusting that the command "worked".

set "PYCMD="

where py >nul 2>&1
if %errorlevel%==0 (
    py -3 --version >"%TEMP%\pyver_check.txt" 2>&1
    findstr /B /R /C:"Python [0-9]" "%TEMP%\pyver_check.txt" >nul
    if !errorlevel!==0 set "PYCMD=py -3"
)

if "!PYCMD!"=="" (
    python --version >"%TEMP%\pyver_check.txt" 2>&1
    findstr /B /R /C:"Python [0-9]" "%TEMP%\pyver_check.txt" >nul
    if !errorlevel!==0 set "PYCMD=python"
)

del "%TEMP%\pyver_check.txt" >nul 2>&1

if "!PYCMD!"=="" (
    echo ============================================================
    echo  ERROR: No working Python installation was found.
    echo ============================================================
    echo.
    echo  Python is only needed on THIS machine to build the .exe -
    echo  your colleague will NOT need Python to run the finished exe.
    echo.
    echo  If you've never installed Python:
    echo    1. Go to https://www.python.org/downloads/
    echo    2. Run the installer.
    echo    3. On the first screen, TICK "Add python.exe to PATH"
    echo       before clicking Install.
    echo    4. Re-run this script in a NEW terminal window.
    echo.
    echo  If you HAVE already installed Python and still see this,
    echo  Windows' built-in Store stub is shadowing your real install:
    echo    1. Open Settings -^> Apps -^> Advanced app settings -^>
    echo       App execution aliases.
    echo    2. Turn OFF the switches next to "python.exe" and
    echo       "python3.exe".
    echo    3. Close this window, open a NEW terminal, and re-run
    echo       this script.
    echo ============================================================
    pause
    exit /b 1
)

echo Using Python command: !PYCMD!
for /f "delims=" %%v in ('!PYCMD! --version') do echo   %%v
echo.

!PYCMD! -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo pip install failed - scroll up for the error. Common cause:
    echo no internet access, or pip itself needs updating
    echo ^(try: !PYCMD! -m pip install --upgrade pip^).
    pause
    exit /b 1
)

!PYCMD! -m pip install pyinstaller==6.22.3
if errorlevel 1 (
    echo.
    echo Installing PyInstaller failed - scroll up for the error.
    pause
    exit /b 1
)

echo.
echo Building... this can take a few minutes.
!PYCMD! -m PyInstaller mike_analyzer.spec --clean --noconfirm

echo.
if exist "dist\MIKE_Analyzer\MIKE_Analyzer.exe" (
    echo SUCCESS. Your exe is at: dist\MIKE_Analyzer\MIKE_Analyzer.exe
    echo Zip the whole "dist\MIKE_Analyzer" folder and share it - your
    echo colleague runs MIKE_Analyzer.exe inside it, no Python needed.
) else (
    echo Something went wrong - scroll up for the error.
)
pause

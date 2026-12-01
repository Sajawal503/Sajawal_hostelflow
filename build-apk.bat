@echo off
REM ============================================================
REM  Sajawal HostelFlow - One-click APK builder (Windows)
REM  Double-click this file. It does everything automatically.
REM  Works even if "Add Python to PATH" was not ticked.
REM  First time it downloads Flutter + Android SDK (1-2 GB),
REM  so it takes a while. Do not close the window.
REM ============================================================
title Sajawal HostelFlow - Build APK
echo.
echo  ========================================
echo   Sajawal HostelFlow - APK Builder
echo  ========================================
echo.

REM --- Find Python (works even without "Add to PATH") ---
set PY=
python --version >nul 2>&1
if not errorlevel 1 set PY=python
if "%PY%"=="" (
    py --version >nul 2>&1
    if not errorlevel 1 set PY=py
)
if "%PY%"=="" (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
        if exist "%%D\python.exe" set "PY=%%D\python.exe"
    )
)
if "%PY%"=="" (
    for /d %%D in ("C:\Python*") do (
        if exist "%%D\python.exe" set "PY=%%D\python.exe"
    )
)
if "%PY%"=="" (
    echo  ERROR: Python is not installed.
    echo  Install Python from python.org, then run this file again.
    echo  (You do NOT need to tick "Add Python to PATH" - this file finds it anyway.)
    echo.
    pause
    exit /b 1
)
echo  [OK] Python found: %PY%

REM --- Check Java ---
java -version >nul 2>&1
if errorlevel 1 (
    echo  ERROR: Java (JDK 17) is not installed.
    echo  Install Temurin 17 from adoptium.net,
    echo  then run this file again.
    echo.
    pause
    exit /b 1
)
echo  [OK] Java found.
echo.

REM --- Create virtual environment ---
echo  [1/4] Setting up the app environment...
if not exist .venv %PY% -m venv .venv
call .venv\Scripts\activate.bat

REM --- Install requirements ---
echo  [2/4] Installing needed packages...
pip install --quiet -r requirements.txt
if errorlevel 1 (
    echo  ERROR: Could not install packages. Check your internet and try again.
    pause
    exit /b 1
)

REM --- Build the APK (auto-answer yes to Flutter/Android SDK downloads) ---
echo  [3/4] Building the APK...
echo  (First time this downloads Flutter and Android SDK. Please wait, do not close.)
echo.
(for /l %%i in (1,1,10) do @echo y) | flet build apk

echo.
echo  [4/4] Done!
echo.
if exist build\apk\*.apk (
    echo  Your APK is ready here:
    echo  %CD%\build\apk\
    echo.
    dir /b build\apk\*.apk
    echo.
    echo  Copy the .apk file to your phone and tap it to install.
) else (
    echo  The APK was not created. Read the error above, or send it to me.
)
echo.
pause

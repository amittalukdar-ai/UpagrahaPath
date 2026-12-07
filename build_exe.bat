@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Please run run.bat once first, so the app's packages are installed.
    pause
    exit /b 1
)

echo Building UpagrahaPath.exe - this takes a few minutes...
".venv\Scripts\python.exe" -m pip install pyinstaller
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed ^
    --name UpagrahaPath ^
    --icon assets\upagrahapath.ico ^
    --add-data "translations;translations" ^
    --add-data "learn;learn" ^
    --add-data "guide;guide" ^
    --add-data "data;data" ^
    --add-data "assets;assets" ^
    --collect-data skyfield ^
    main.py || goto :failed

echo.
echo Done! Your app is in:  dist\UpagrahaPath\UpagrahaPath.exe
echo To share it, zip the whole dist\UpagrahaPath folder.
pause
exit /b 0

:failed
echo Build failed - scroll up to see the error.
pause
exit /b 1

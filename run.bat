@echo off
setlocal
cd /d "%~dp0"

rem Use the Python launcher if it is installed, otherwise "python".
set "PY=python"
where py >nul 2>nul && set "PY=py -3"

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo First start: installing what the app needs.
    echo This needs internet and takes 2-5 minutes. Please wait...
    echo.
    %PY% -m venv .venv || goto :nopython
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :failed
)

rem "run.bat debug" keeps a console window open to show any error messages.
if /i "%~1"=="debug" (
    ".venv\Scripts\python.exe" main.py
    pause
) else (
    start "" ".venv\Scripts\pythonw.exe" main.py
)
exit /b 0

:nopython
echo.
echo Python was not found.
echo Install Python 3.12 from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH" during installation. Then run this file again.
pause
exit /b 1

:failed
echo.
echo Installation failed. Check your internet connection and run this file again.
rmdir /s /q .venv
pause
exit /b 1

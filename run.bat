@echo off
rem ============================================================
rem  mtkkit - one-click launcher for Windows
rem  Requires Python 3.10+ from https://python.org (add to PATH)
rem  TIP: extract this folder to D:\ to keep the C: drive clean.
rem ============================================================
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)

rem Default data folder: D:\mtkkit (backups, downloads), C: stays clean.
rem The folder can be changed later in the GUI ("Выбрать папку...").
if not exist mtkkit.json (
    if exist D:\ (
        echo {"workdir": "D:\\mtkkit"}> mtkkit.json
        echo [i] Backup and download folder: D:\mtkkit ^(changeable in the GUI^)
    )
)

%PY% -m venv .venv
if errorlevel 1 (
    echo [!] Python not found. Install Python 3.10+ from https://python.org
    pause
    exit /b 1
)

call .venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul
pip install -r requirements.txt
python -m mtkkit setup --yes
python -m mtkkit gui
pause

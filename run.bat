@echo off
rem ============================================================
rem  mtkkit - one-click launcher for Windows
rem  TIP: extract this folder to D:\ to keep the C: drive clean.
rem ============================================================
cd /d "%~dp0"
setlocal EnableDelayedExpansion

rem ------------------------------------------------------------
rem 1. Find a working Python (handles the Microsoft Store stub
rem    and Python installed without "Add to PATH").
rem ------------------------------------------------------------
set "PY="

rem 1a) official py launcher (works even if PATH is broken)
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)" >nul 2>nul && set "PY=py -3"

rem 1b) python on PATH (skip the Store stub - it fails this check)
if not defined PY (
    python -c "import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)" >nul 2>nul && set "PY=python"
)

rem 1c) python3 on PATH
if not defined PY (
    python3 -c "import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)" >nul 2>nul && set "PY=python3"
)

rem 1d) python.org per-user install without PATH
if not defined PY (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
        if exist "%%D\python.exe" set "PY=%%D\python.exe"
    )
)

if not defined PY (
    echo.
    echo  [!] Рабочий Python 3.9+ не найден.
    echo.
    echo      Если Python уже установлен, значит он не виден из командной строки.
    echo      Самые частые причины и что сделать:
    echo.
    echo      1. Заглушка Microsoft Store. Нажмите Win, введите
    echo         "Управление псевдонимами приложений" и ВЫКЛЮЧИТЕ там
    echo         python.exe и python3.exe, затем запустите run.bat снова.
    echo.
    echo      2. Python установлен без галочки "Add python.exe to PATH".
    echo         Скачайте с https://python.org и переустановите, отметив
    echo         эту галочку, затем запустите run.bat снова.
    echo.
    echo      3. Совсем нет Python - установите его с https://python.org
    echo.
    pause
    exit /b 1
)

for /f "delims=" %%V in ('%PY% --version 2^>^&1') do set "PYVER=%%V"
echo [i] Найден Python: %PYVER%  (команда: %PY%)

rem ------------------------------------------------------------
rem 2. Data folder: D:\mtkkit by default (C: stays clean)
rem ------------------------------------------------------------
if not exist mtkkit.json (
    if exist D:\ (
        echo {"workdir": "D:\\mtkkit"}> mtkkit.json
        echo [i] Backup and download folder: D:\mtkkit ^(changeable in the GUI^)
    )
)

rem ------------------------------------------------------------
rem 3. Virtual environment
rem ------------------------------------------------------------
if not exist .venv\Scripts\python.exe (
    echo [i] Создаю окружение...
    %PY% -m venv .venv
    if not exist .venv\Scripts\python.exe (
        echo [!] Не удалось создать окружение Python.
        echo     Попробуйте удалить папку .venv (если есть) и запустить run.bat снова.
        pause
        exit /b 1
    )
)

call .venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul
echo [i] Устанавливаю зависимости (первый раз - несколько минут)...
pip install -r requirements.txt
echo [i] Устанавливаю движок и Magisk...
python -m mtkkit setup --yes
echo [i] Проверяю обновления программы...
python -m mtkkit update --auto
echo [i] Запускаю программу...
python -m mtkkit gui
pause

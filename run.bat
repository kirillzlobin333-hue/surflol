@echo off
chcp 65001 >nul 2>&1
rem ============================================================
rem  mtkkit - one-click launcher for Windows
rem  TIP: extract this folder to D:\ to keep the C: drive clean.
rem ============================================================
setlocal EnableExtensions
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "LOG=%~dp0mtkkit-launch.log"
>>"%LOG%" echo ============================================
>>"%LOG%" echo [%date% %time%] run.bat start

rem --- 0) launched straight from the ZIP archive? warn the user ---
echo "%~dp0%" | findstr /i /c:"\AppData\Local\Temp\" >nul
if not errorlevel 1 goto from_archive

rem --- 1) find a working Python (handles the Microsoft Store stub
rem        and Python installed without "Add to PATH") ---
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto have_python

python -c "import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto have_python

python3 -c "import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=python3"
if defined PY goto have_python

for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%D\python.exe" set "PY=%%D\python.exe"
if defined PY goto have_python
goto no_python

:have_python
for /f "delims=" %%V in ('%PY% --version 2^>^&1') do set "PYVER=%%V"
echo [i] Найден Python: %PYVER%  (команда: %PY%)
>>"%LOG%" echo [i] Python found: %PY% = %PYVER%

rem --- 2) data folder: D:\mtkkit by default (C: stays clean) ---
if exist mtkkit.json goto venv_check
if not exist D:\ goto venv_check
echo {"workdir": "D:\\mtkkit"}> mtkkit.json
echo [i] Папка данных: D:\mtkkit - можно поменять в окне программы

:venv_check
if exist ".venv\Scripts\python.exe" goto run_setup
echo [i] Создаю окружение Python - первый запуск, это нормально...
>>"%LOG%" echo [i] creating venv
%PY% -m venv .venv
if not exist ".venv\Scripts\python.exe" goto venv_error

:run_setup
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip >nul 2>&1
echo [i] Проверяю зависимости - первый раз это несколько минут...
pip install -r requirements.txt
echo [i] Устанавливаю движок и Magisk...
python -m mtkkit setup --yes
echo [i] Проверяю обновления программы...
python -m mtkkit update --auto
echo [i] Запускаю программу...
>>"%LOG%" echo [i] starting GUI
python -m mtkkit gui
>>"%LOG%" echo [i] GUI finished with code %errorlevel%
goto end

:from_archive
echo.
echo  [!] Похоже, вы запустили программу ПРЯМО ИЗ АРХИВА.
echo.
echo      Сначала полностью РАСПАКУЙТЕ архив: правой кнопкой по
echo      архиву - "Извлечь всё" - в любую папку, например D:\mtkkit-prog.
echo      И запускайте run.bat или ЗАПУСТИТЬ.bat уже оттуда.
echo.
>>"%LOG%" echo [!] started from inside the ZIP archive
goto end

:no_python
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
>>"%LOG%" echo [!] python not found
goto end

:venv_error
echo.
echo  [!] Не удалось создать окружение Python.
echo      Попробуйте удалить папку .venv (если есть) и запустить run.bat снова.
echo.
>>"%LOG%" echo [!] venv creation failed
goto end

:end
>>"%LOG%" echo [%date% %time%] run.bat end
echo.
pause
